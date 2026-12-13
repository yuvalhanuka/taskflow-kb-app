"""Single entry point for reading and writing KB articles."""

import json
import logging
import threading
from collections.abc import Callable
from datetime import date
from pathlib import Path

from services.kb.bm25_index import Bm25Index
from services.kb.chunker import chunk_article
from services.kb.kb_repository import KbRepository
from services.kb.search_service import SearchService
from services.kb.vector_index import VectorIndex
from services.shared.sqlite import SqliteDb
from src.general_utils.llm import build_embeddings
from src.schemas import Article, ArticleChange, ArticleVersion, ChangeType, Chunk, KbVersion
from src.schemas.config import config

logger = logging.getLogger(__name__)

SEED_SOURCE = "seed"
MANUAL_EDIT_SOURCE = "manual edit"
FRESH_START_MESSAGE = (
    "No knowledge base found - starting fresh: building KB version 1 from the seed articles "
    "(chunking and embedding). This takes about a minute."
)

ArticleListener = Callable[[list[str], str | None], None]


class KbApplyError(Exception):
    """Raised when applying article changes failed and was rolled back."""


class KbService:
    """Versioned KB with atomic multi-article writes.

    SQLite holds the truth; the vector and BM25 indexes only mirror the live articles.
    """

    def __init__(
        self,
        repository: KbRepository,
        vector: VectorIndex,
        bm25: Bm25Index,
        chunk_size: int,
        chunk_overlap: int,
    ) -> None:
        """Create the service; chunk sizes are in characters."""
        self._repository = repository
        self._vector = vector
        self._bm25 = bm25
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap
        self._lock = threading.Lock()
        self._listeners: list[ArticleListener] = []

    def bootstrap(self, seed_articles: Path) -> None:
        """Load the seed articles on the first start, then make both indexes match the live KB."""
        with self._lock:
            if self._repository.latest_kb() is None:
                logger.warning(FRESH_START_MESSAGE)
                self._load_seed(seed_articles)
            self._sync_vector()
            self._rebuild_bm25()

    @property
    def vector(self) -> VectorIndex:
        """Return the semantic index."""
        return self._vector

    @property
    def bm25(self) -> Bm25Index:
        """Return the keyword index."""
        return self._bm25

    def subscribe(self, listener: ArticleListener) -> None:
        """Call `listener(changed article ids, source change id)` after each successful apply."""
        self._listeners.append(listener)

    def latest_kb(self) -> KbVersion:
        """Return the live KB version.

        Raises:
            RuntimeError: If the KB has not been bootstrapped.
        """
        latest = self._repository.latest_kb()
        if latest is None:
            raise RuntimeError("KB has no versions; call bootstrap first")
        return latest

    def list_articles(self) -> list[Article]:
        """List the live version of every article."""
        live = self.latest_kb().articles.items()
        found = (self._repository.get_article(key, version) for key, version in live)
        return [article for article in found if article is not None]

    def get_article(self, article_id: str, version: int | None = None) -> Article | None:
        """Load one version of an article (the live one by default), or None if missing."""
        target = self.latest_version(article_id) if version is None else version
        return None if target is None else self._repository.get_article(article_id, target)

    def latest_version(self, article_id: str) -> int | None:
        """Return the live version number of an article, or None if it is not live."""
        return self.latest_kb().articles.get(article_id)

    def article_history(self, article_id: str) -> list[ArticleVersion]:
        """List every version of an article, oldest first, with what caused it."""
        return self._repository.article_history(article_id)

    def article_versions(self, article_id: str) -> list[int]:
        """List the version numbers of an article, oldest first."""
        return [item.version for item in self.article_history(article_id)]

    def apply(self, changes: list[ArticleChange], source_change_id: str | None = None) -> KbVersion:
        """Apply article changes atomically and create a new KB version.

        Args:
            source_change_id: Product change that caused the edits, or None for a manual edit.

        Raises:
            KbApplyError: If anything failed; the live KB is unchanged.
        """
        with self._lock:
            kb_version = self._apply_locked(changes, source_change_id or MANUAL_EDIT_SOURCE)
        self._notify([change.article_id for change in changes], source_change_id)
        return kb_version

    def _apply_locked(self, changes: list[ArticleChange], source: str) -> KbVersion:
        """Index the changes first and commit them last, so the commit decides if they happened."""
        try:
            self._validate(changes)
            articles = [
                self._next_version(change.article_id, change.new_article)
                for change in changes
                if change.new_article is not None and change.change_type is not ChangeType.DELETE
            ]
            deleted = [c.article_id for c in changes if c.change_type is ChangeType.DELETE]
            self._replace_in_vector([*deleted, *(a.id for a in articles)], articles)
            kb_version = self._repository.commit(articles, deleted, source)
        except Exception as error:
            logger.error("KB apply failed, rolling back: %s", error)
            self._restore_vector([change.article_id for change in changes])
            raise KbApplyError(str(error)) from error
        self._rebuild_bm25_safely()
        return kb_version

    def _validate(self, changes: list[ArticleChange]) -> None:
        """Check the changes against the live KB.

        Raises:
            ValueError: If a change does not fit the live KB, or an article is changed twice.
        """
        live = self.latest_kb().articles
        if len({change.article_id for change in changes}) < len(changes):
            raise ValueError("An article can be changed only once per KB version")
        for change in changes:
            is_live = change.article_id in live
            if change.change_type is ChangeType.CREATE and is_live:
                raise ValueError(f"Cannot create {change.article_id}: already live")
            if change.change_type is not ChangeType.CREATE and not is_live:
                raise ValueError(f"Cannot {change.change_type} {change.article_id}: not live")
            if change.change_type is not ChangeType.DELETE and change.new_article is None:
                raise ValueError(f"Missing new_article for {change.article_id}")

    def _next_version(self, article_id: str, article: Article) -> Article:
        """Return the article with its id, today's date and the next version number."""
        versions = self.article_versions(article_id)
        return article.model_copy(
            update={
                "id": article_id,
                "updated_at": date.today().isoformat(),
                "version": versions[-1] + 1 if versions else 1,
            }
        )

    def _replace_in_vector(self, article_ids: list[str], articles: list[Article]) -> None:
        """Delete the chunks of `article_ids`, then index `articles`."""
        for article_id in article_ids:
            self._vector.delete_article(article_id)
        self._vector.add_chunks([chunk for item in articles for chunk in self._chunks(item)])

    def _restore_vector(self, article_ids: list[str]) -> None:
        """Index the live version of the given articles again after a failed apply."""
        try:
            ids = dict.fromkeys(article_ids)
            live = [article for key in ids if (article := self.get_article(key))]
            self._replace_in_vector(article_ids, live)
        except Exception:
            logger.exception("Could not restore the vector index; the next start repairs it")

    def _sync_vector(self) -> None:
        """Re-index only the articles whose stored chunks differ from the live KB.

        This indexes the seed on the first start, and after a crash removes text that was
        indexed but never committed.
        """
        live = {article.id: article for article in self.list_articles()}
        stale = self._vector.stale_articles({key: self._chunks(a) for key, a in live.items()})
        if stale:
            logger.info("Indexing %d articles", len(stale))
            self._replace_in_vector(stale, [live[key] for key in stale if key in live])

    def _notify(self, article_ids: list[str], source_change_id: str | None) -> None:
        """Call every listener, logging (never raising) their errors."""
        for listener in self._listeners:
            try:
                listener(article_ids, source_change_id)
            except Exception:
                logger.exception("Article listener failed")

    def _chunks(self, article: Article) -> list[Chunk]:
        """Chunk an article with the configured sizes."""
        return chunk_article(article, self._chunk_size, self._chunk_overlap)

    def _rebuild_bm25(self) -> None:
        """Rebuild BM25 from the live articles."""
        chunks = [chunk for article in self.list_articles() for chunk in self._chunks(article)]
        self._bm25.rebuild(chunks)

    def _rebuild_bm25_safely(self) -> None:
        """Rebuild BM25 after a commit, logging instead of raising."""
        try:
            self._rebuild_bm25()
        except Exception:
            logger.exception("BM25 rebuild failed after the KB version was committed")

    def _load_seed(self, seed_articles: Path) -> None:
        """Save the seed articles as KB version 1."""
        raw = json.loads(seed_articles.read_text(encoding="utf-8"))
        articles = [Article.model_validate({**item, "version": 1}) for item in raw]
        self._repository.commit(articles, [], SEED_SOURCE)


def build_kb_service(db: SqliteDb, chroma_dir: Path = config.paths.chroma_dir) -> KbService:
    """Wire the KB service with the configured embeddings and chunking."""
    return KbService(
        repository=KbRepository(db),
        vector=VectorIndex(chroma_dir, build_embeddings()),
        bm25=Bm25Index(),
        chunk_size=config.retrieval.chunk_size,
        chunk_overlap=config.retrieval.chunk_overlap,
    )


def build_search_service(kb: KbService, k: int = config.retrieval.k) -> SearchService:
    """Wire hybrid search over the KB's indexes; each index returns `k` chunks."""
    return SearchService(kb.vector, kb.bm25, k)

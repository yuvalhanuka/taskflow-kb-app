"""Tests for KbService: bootstrap, apply, rollback, search freshness."""

import sys
from pathlib import Path

import pytest

from services.kb.chunker import chunk_article
from services.kb.kb_repository import KbRepository
from services.kb.kb_service import KbApplyError, KbService
from services.kb.search_service import SearchService
from services.kb.vector_index import VectorIndex
from src.schemas import Article, ArticleChange, ChangeType, Chunk
from tests.kb.conftest import SEED_PATH, open_kb


def _article(article_id: str, body: str) -> Article:
    return Article(
        id=article_id, title=f"Title {article_id}", category="c", url="u", updated_at="x", body=body
    )


def _change(kind: ChangeType, article_id: str, body: str = "") -> ArticleChange:
    new = None if kind is ChangeType.DELETE else _article(article_id, body)
    return ArticleChange(
        article_id=article_id, article_title="t", root_version=0, change_type=kind, new_article=new
    )


def test_bootstrap_seed(kb: KbService, tmp_path: Path) -> None:
    assert kb.latest_kb().kb_version == 1
    assert len(kb.list_articles()) == 30
    assert kb.vector.count() >= 30
    assert kb.get_article("kb-001").version == 1  # type: ignore[union-attr]
    assert kb.article_versions("kb-001") == [1]


def test_restart_keeps_version_and_embeds_nothing(
    kb: KbService, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    indexed: list[Chunk] = []
    monkeypatch.setattr(kb.vector, "add_chunks", indexed.extend)
    fresh = open_kb(tmp_path, kb.vector)
    fresh.bootstrap(tmp_path / "unused.json")
    assert fresh.latest_kb().kb_version == 1
    assert indexed == []
    word = kb.list_articles()[0].title.split()[0]
    assert fresh.bm25.search(word, 3)


def test_restart_repairs_the_vector_index(kb: KbService, tmp_path: Path) -> None:
    """Text indexed but never committed disappears, and missing chunks come back."""
    changed, missing = kb.list_articles()[:2]
    count = kb.vector.count()
    kb.vector.delete_article(changed.id)
    kb.vector.delete_article(missing.id)
    kb.vector.add_chunks(
        [
            *chunk_article(changed.model_copy(update={"body": "never approved"}), 800, 100),
            *chunk_article(_article("kb-ghost", "never created"), 800, 100),
        ]
    )
    open_kb(tmp_path, kb.vector).bootstrap(tmp_path / "unused.json")
    texts = [result.text for result in kb.vector.search("x", 500)]
    assert kb.vector.count() == count
    assert not any("never approved" in t or "never created" in t for t in texts)
    assert any(missing.body[:40] in text for text in texts)


def test_apply_create_update_delete(kb: KbService) -> None:
    seen: list[tuple[list[str], str | None]] = []
    kb.subscribe(lambda ids, source: seen.append((ids, source)))
    existing = kb.list_articles()[0].id
    victim = kb.list_articles()[1].id
    version = kb.apply(
        [
            _change(ChangeType.CREATE, "kb-new", "brand new"),
            _change(ChangeType.UPDATE, existing, "updated body"),
            _change(ChangeType.DELETE, victim),
        ],
        source_change_id="CHG-1",
    )
    assert version.kb_version == 2
    assert version.articles["kb-new"] == 1
    assert version.articles[existing] == 2
    assert victim not in version.articles
    assert kb.latest_version(victim) is None
    assert kb.get_article(victim) is None
    assert kb.get_article(victim, 1) is not None
    assert kb.article_versions(existing) == [1, 2]
    assert seen == [([("kb-new"), existing, victim], "CHG-1")]


def test_apply_rejects_inconsistent_changes(kb: KbService) -> None:
    with pytest.raises(KbApplyError):
        kb.apply([_change(ChangeType.UPDATE, "kb-missing", "x")])
    with pytest.raises(KbApplyError):
        kb.apply([_change(ChangeType.CREATE, kb.list_articles()[0].id, "x")])
    assert kb.latest_kb().kb_version == 1


def test_listener_error_is_swallowed(kb: KbService) -> None:
    def boom(ids: list[str], source: str | None) -> None:
        raise RuntimeError("listener")

    kb.subscribe(boom)
    assert kb.apply([_change(ChangeType.CREATE, "kb-new", "x")]).kb_version == 2


class _FailingVector(VectorIndex):
    def add_chunks(self, chunks):  # type: ignore[no-untyped-def]
        if any(chunk.article_id == "kb-bad" for chunk in chunks):
            raise RuntimeError("vector down")
        super().add_chunks(chunks)


def test_rollback_on_vector_failure(tmp_path: Path, embeddings) -> None:  # type: ignore[no-untyped-def]
    vector = _FailingVector(tmp_path / "chroma", embeddings)
    kb = open_kb(tmp_path, vector)
    kb.bootstrap(SEED_PATH)
    existing = kb.list_articles()[0]
    count_before = vector.count()
    changes = [
        _change(ChangeType.UPDATE, existing.id, "changed body"),
        _change(ChangeType.CREATE, "kb-bad", "boom"),
    ]
    calls: list[object] = []
    kb.subscribe(lambda ids, source: calls.append(ids))
    with pytest.raises(KbApplyError):
        kb.apply(changes)
    assert kb.latest_kb().kb_version == 1
    assert kb.article_versions(existing.id) == [1]
    assert kb.article_versions("kb-bad") == []
    assert vector.count() == count_before
    texts = [result.text for result in vector.search(existing.title, 50)]
    assert not any("changed body" in text for text in texts)
    assert any(existing.body[:40] in text for text in texts)
    assert calls == []


def test_search_returns_only_latest_content(kb: KbService, search: SearchService) -> None:
    target = kb.list_articles()[0]
    kb.apply([_change(ChangeType.UPDATE, target.id, "zebrafish unique marker")])
    results = search.query("zebrafish")
    texts = [result.text for result in results if result.article_id == target.id]
    assert texts
    assert all("zebrafish" in text for text in texts)
    assert target.id in search.search_articles("zebrafish")
    ids = search.search_articles(target.title)
    assert len(ids) == len(set(ids))


def test_bm25_failure_after_commit_still_notifies_listeners(kb: KbService) -> None:
    seen: list[list[str]] = []
    kb.subscribe(lambda ids, source: seen.append(ids))

    def broken(chunks: list[Chunk]) -> None:
        raise RuntimeError("bm25 down")

    kb.bm25.rebuild = broken  # type: ignore[method-assign]
    version = kb.apply([_change(ChangeType.CREATE, "kb-new", "brand new")])
    assert kb.latest_kb().kb_version == version.kb_version
    assert seen == [["kb-new"]]


def test_failed_commit_restores_the_vector_index(
    kb: KbService, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object) -> None:
        raise RuntimeError("disk full")

    existing = kb.list_articles()[0]
    monkeypatch.setattr(KbRepository, "commit", broken)
    with pytest.raises(KbApplyError, match="disk full"):
        kb.apply([_change(ChangeType.UPDATE, existing.id, "changed body")])
    texts = [result.text for result in kb.vector.search(existing.title, 500)]
    assert kb.get_article(existing.id) == existing
    assert not any("changed body" in text for text in texts)
    assert any(existing.body[:40] in text for text in texts)


def test_every_version_knows_its_source(kb: KbService) -> None:
    article_id = kb.list_articles()[0].id
    kb.apply([_change(ChangeType.UPDATE, article_id, "one")], "CHG-1")
    kb.apply([_change(ChangeType.UPDATE, article_id, "two")])
    sources = [item.source for item in kb.article_history(article_id)]
    assert sources == ["seed", "CHG-1", "manual edit"]


def test_changing_an_article_twice_is_refused(kb: KbService) -> None:
    article_id = kb.list_articles()[0].id
    changes = [_change(ChangeType.UPDATE, article_id, body) for body in ("one", "two")]
    with pytest.raises(KbApplyError, match="only once"):
        kb.apply(changes)
    assert kb.latest_kb().kb_version == 1


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

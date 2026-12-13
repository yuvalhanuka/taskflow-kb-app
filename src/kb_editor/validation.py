"""Validation and construction of proposal items against the live KB."""

import re
from datetime import date
from uuid import uuid4

from services.kb.kb_service import KbService
from src.kb_editor.schemas import ArticleChangeInput
from src.schemas.article import Article
from src.schemas.proposal import ArticleChange, ChangeType

ARTICLE_URL_BASE = "https://help.taskflow.example/articles"
NEW_ARTICLE_ID_PREFIX = "kb-"
NEW_ARTICLE_ID_HEX_LENGTH = 8
ID_ATTEMPTS = 10


class ProposalValidationError(ValueError):
    """An item violates the proposal rules; the message is returned to the agent."""


def _slug(text: str) -> str:
    """Return a URL slug of the text."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _require(item: ArticleChangeInput, *fields: str) -> None:
    """Raise unless the item has non-empty values for all given fields.

    Raises:
        ProposalValidationError: If any field is empty.
    """
    missing = [name for name in fields if not getattr(item, name)]
    if missing:
        label = item.article_id or "new article"
        raise ProposalValidationError(f"{label}: {item.change_type} needs {missing}")


def _article_from(item: ArticleChangeInput, article_id: str, base: Article | None) -> Article:
    """Build the new article, falling back to the base article's metadata.

    Args:
        base: The live article being edited, or None for a create.
    """
    title = item.title or (base.title if base else "")
    url = base.url if base else f"{ARTICLE_URL_BASE}/{article_id}-{_slug(title)}"
    return Article(
        id=article_id,
        title=title,
        category=item.category or (base.category if base else ""),
        tags=item.tags if item.tags is not None else (base.tags if base else []),
        url=url,
        updated_at=date.today().isoformat(),
        body=item.body or "",
    )


def _id_is_used(article_id: str, kb: KbService) -> bool:
    """Tell whether an article id is live or was ever stored."""
    return kb.latest_version(article_id) is not None or bool(kb.article_versions(article_id))


def generate_article_id(kb: KbService) -> str:
    """Generate an unused ``kb-`` plus 8 hex characters article id.

    Raises:
        ProposalValidationError: If no unused id was found after several attempts.
    """
    for _ in range(ID_ATTEMPTS):
        candidate = f"{NEW_ARTICLE_ID_PREFIX}{uuid4().hex[:NEW_ARTICLE_ID_HEX_LENGTH]}"
        if not _id_is_used(candidate, kb):
            return candidate
    raise ProposalValidationError("could not generate a unique article id - retry")


def _existing_id(item: ArticleChangeInput) -> str:
    """Return the article id of an update or delete item.

    Raises:
        ProposalValidationError: If the item has no article id.
    """
    if not item.article_id:
        raise ProposalValidationError(f"{item.change_type} needs article_id of a live article")
    return item.article_id


def _build_create(
    item: ArticleChangeInput, kb: KbService, kept_ids: frozenset[str]
) -> ArticleChange:
    """Validate and build a create item, keeping its id on a revision or generating a new one.

    Raises:
        ProposalValidationError: If fields are missing or no unused id could be generated.
    """
    _require(item, "title", "category", "body")
    kept = item.article_id if item.article_id in kept_ids else None
    article = _article_from(item, kept or generate_article_id(kb), None)
    return ArticleChange(
        article_id=article.id,
        article_title=article.title,
        root_version=0,
        change_type=ChangeType.CREATE,
        new_article=article,
    )


def _checked_root(item: ArticleChangeInput, article_id: str, kb: KbService) -> int:
    """Return the agent's root_version after checking it is the article's live version.

    Raises:
        ProposalValidationError: If the article is not live or root_version is missing or stale.
    """
    latest = kb.latest_version(article_id)
    if latest is None:
        raise ProposalValidationError(f"{article_id} is not a live article")
    if item.root_version != latest:
        raise ProposalValidationError(
            f"{article_id}: root_version {item.root_version} is not the live version "
            f"- read_article it and use the returned version"
        )
    return latest


def _build_existing(item: ArticleChangeInput, kb: KbService) -> ArticleChange:
    """Validate and build an update or delete item against the article's live version.

    Raises:
        ProposalValidationError: If a field is missing, the article is not live or it is stale.
    """
    article_id = _existing_id(item)
    is_update = item.change_type is ChangeType.UPDATE
    if is_update:
        _require(item, "body")
    root_version = _checked_root(item, article_id, kb)
    live = kb.get_article(article_id)
    new_article = _article_from(item, article_id, live) if is_update else None
    shown = new_article or live
    return ArticleChange(
        article_id=article_id,
        article_title=shown.title if shown else article_id,
        root_version=root_version,
        change_type=item.change_type,
        new_article=new_article,
    )


def _build_item(item: ArticleChangeInput, kb: KbService, kept_ids: frozenset[str]) -> ArticleChange:
    """Validate and build one item."""
    if item.change_type is ChangeType.CREATE:
        return _build_create(item, kb, kept_ids)
    return _build_existing(item, kb)


def _counted_id(item: ArticleChangeInput, kept_ids: frozenset[str]) -> str | None:
    """Return the item's id when it names a fixed article, else None."""
    if item.change_type is ChangeType.CREATE and item.article_id not in kept_ids:
        return None
    return item.article_id


def build_items(
    inputs: list[ArticleChangeInput],
    kb: KbService,
    kept_ids: frozenset[str] = frozenset(),
) -> list[ArticleChange]:
    """Validate every input item and convert it to an ArticleChange.

    Args:
        kept_ids: Ids already assigned to create items of the stored proposal (kept on revise).

    Raises:
        ProposalValidationError: On a duplicate article id or a violated rule.
    """
    ids = [found for item in inputs if (found := _counted_id(item, kept_ids))]
    if len(set(ids)) != len(ids):
        raise ProposalValidationError("each article id may appear only once in the items")
    return [_build_item(item, kb, kept_ids) for item in inputs]

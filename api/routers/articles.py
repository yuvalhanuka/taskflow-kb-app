"""Article endpoints."""

from typing import Annotated

from fastapi import APIRouter, Query

from api.dependencies import ContainerDep, apply_or_500, get_or_404
from api.schemas import ArticleEdit
from src.schemas import (
    Article,
    ArticleChange,
    ArticleVersion,
    ChangeType,
    Gap,
    KbVersion,
    Proposal,
)

router = APIRouter(prefix="/articles", tags=["articles"])


@router.get("")
def list_articles(container: ContainerDep, q: str | None = None) -> list[Article]:
    """List live articles, ordered by search relevance when `q` is given."""
    if not q:
        return container.kb.list_articles()
    found = (container.kb.get_article(i) for i in container.search.search_articles(q))
    return [article for article in found if article is not None]


@router.get("/{article_id}")
def get_article(
    article_id: str, container: ContainerDep, version: Annotated[int | None, Query()] = None
) -> Article:
    """Return one article (live version unless `version` is given).

    Raises:
        HTTPException: 404 when the article or version does not exist.
    """
    article = container.kb.get_article(article_id, version)
    return get_or_404(article, f"Article {article_id} not found")


@router.get("/{article_id}/versions")
def get_versions(article_id: str, container: ContainerDep) -> list[ArticleVersion]:
    """List every version of an article, oldest first, with what caused it."""
    return container.kb.article_history(article_id)


@router.get("/{article_id}/gaps")
def get_active_gaps(article_id: str, container: ContainerDep) -> list[Gap]:
    """List the active gaps that affect the article."""
    return container.gaps.active_for([article_id])


@router.get("/{article_id}/proposals")
def get_open_proposals(article_id: str, container: ContainerDep) -> list[Proposal]:
    """Return open proposals that touch the article."""
    return container.proposals.open_touching(article_id)


@router.put("/{article_id}")
def save_article(article_id: str, edit: ArticleEdit, container: ContainerDep) -> KbVersion:
    """Save a manual edit as a new article version; an unchanged edit is a no-op.

    Raises:
        HTTPException: 404 when the article is not live; 500 when applying fails.
    """
    live = get_or_404(container.kb.get_article(article_id), f"Article {article_id} not found")
    edited = edit.apply_to(live)
    if edited == live:
        return container.kb.latest_kb()
    change = ArticleChange(
        article_id=article_id,
        article_title=edit.title,
        root_version=live.version,
        change_type=ChangeType.UPDATE,
        new_article=edited,
    )
    return apply_or_500(container, [change])

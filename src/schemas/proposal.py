"""Product-change proposal models."""

from enum import StrEnum

from pydantic import BaseModel, Field

from src.schemas.article import Article


class ChangeType(StrEnum):
    """Kind of edit applied to one article."""

    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"


class Trigger(StrEnum):
    """What caused the current revision of a proposal."""

    MANUAL = "manual"
    AUTO = "auto"
    ARTICLE_UPDATE = "article_update"
    GAP = "gap"


class ProposalStatus(StrEnum):
    """Review status of a proposal."""

    OPEN = "open"
    APPROVED = "approved"
    REJECTED = "rejected"


class ArticleChange(BaseModel):
    """One article edit inside a proposal.

    `root_version` is the article version the edit was based on (0 for create).
    `new_article` is None for delete.
    """

    article_id: str = Field(min_length=1)
    article_title: str
    root_version: int = Field(ge=0)
    change_type: ChangeType
    new_article: Article | None = None


class Proposal(BaseModel):
    """The single proposal produced for one product change."""

    change_id: str
    status: ProposalStatus = ProposalStatus.OPEN
    conflict: bool = False
    trigger: Trigger
    rationale: str
    items: list[ArticleChange]
    updated_at: str = ""

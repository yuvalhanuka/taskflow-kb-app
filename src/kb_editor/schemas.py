"""Schemas for the KB editor: runtime context, dependencies and tool inputs."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from services.changes.change_repository import ChangeRepository
from services.chat.thread_repository import ThreadRepository
from services.feedback.feedback_memory import FeedbackMemory
from services.gaps.gap_service import GapService
from services.kb.kb_service import KbService
from services.kb.search_service import SearchService
from services.proposals.proposal_repository import ProposalRepository
from src.schemas.proposal import ChangeType, Trigger


@dataclass
class EditorContext:
    """Per-invocation context injected into tools (never visible to the model)."""

    change_id: str
    trigger: Trigger


@dataclass
class EditorDeps:
    """Services the KB editor tools call."""

    kb: KbService
    search: SearchService
    proposals: ProposalRepository
    memory: FeedbackMemory
    changes: ChangeRepository
    threads: ThreadRepository
    gaps: GapService


class ArticleChangeInput(BaseModel):
    """One article edit the agent wants in the proposal."""

    article_id: str | None = Field(
        default=None,
        description="Existing article id, e.g. kb-012; required for update and delete. "
        "For create: omit it for a new article; when revising, resend the id the system "
        "assigned to that new article so it is kept.",
    )
    change_type: ChangeType = Field(description="create, update or delete.")
    root_version: int | None = Field(
        default=None,
        ge=1,
        description="For update and delete: the exact `version` number read_article returned. "
        "Omit for create.",
    )
    title: str | None = Field(default=None, description="Full title; required for create.")
    category: str | None = Field(default=None, description="Category; required for create.")
    tags: list[str] | None = Field(default=None, description="Tags; omit on update to keep them.")
    body: str | None = Field(
        default=None, description="FULL new article body; required for create and update."
    )


class ChangeDetailsInput(BaseModel):
    """Input of the update_change_details tool (the change id comes from the context)."""

    title: str = Field(min_length=1, description="Short title of the product change.")
    change_type: Literal["update", "new_feature", "deprecation"] = Field(
        description="update, new_feature or deprecation."
    )
    plans_affected: list[str] = Field(description="Plan names affected, e.g. ['Pro', 'Business'].")
    description: str = Field(min_length=1, description="What changed, in the user's own facts.")


class ProposalInput(BaseModel):
    """Input of propose_change and update_proposal."""

    rationale: str = Field(
        min_length=1,
        description="Why these edits, which product change triggered them, and what changed.",
    )
    items: list[ArticleChangeInput] = Field(min_length=1, description="All article edits.")


class ReadArticleInput(BaseModel):
    """Input of the read_article tool."""

    article_id: str = Field(min_length=1, description="Article id, e.g. kb-012.")
    version: int | None = Field(default=None, ge=1, description="Omit for the live version.")
    offset: int = Field(
        default=0, ge=0, description="Where to start in the body. Use the value a cut result gave."
    )

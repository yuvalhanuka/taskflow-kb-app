"""Request and response models of the HTTP API."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from services.chat.thread_repository import ThreadKind
from src.schemas import Article, Gap, Proposal, ProposalStatus
from src.schemas.product_change import ProductChange

MAX_TEXT_CHARS = 4000


class ArticleEdit(BaseModel):
    """Editable fields of an article."""

    title: str = Field(min_length=1)
    category: str
    tags: list[str] = Field(default_factory=list)
    body: str

    def apply_to(self, article: Article) -> Article:
        """Return a copy of the article carrying these edits."""
        return article.model_copy(update=self.model_dump())


class RejectRequest(BaseModel):
    """Body of a proposal rejection."""

    reason: str | None = Field(default=None, max_length=MAX_TEXT_CHARS)


class ManualChangeResponse(BaseModel):
    """Identifier of a newly created manual change."""

    change_id: str


class ProposalView(BaseModel):
    """A proposal together with the product change that caused it."""

    proposal: Proposal
    change: ProductChange | None = None


class GapView(BaseModel):
    """A gap together with the status of its proposal."""

    gap: Gap
    proposal_status: ProposalStatus | None = None


class PostMessageRequest(BaseModel):
    """A user message posted to a chat thread."""

    content: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    kind: ThreadKind


class PreferenceRequest(BaseModel):
    """The text of a preference."""

    preference: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TEXT_CHARS)
    ]


class ReplyResponse(BaseModel):
    """The agent reply to a posted message."""

    reply: str


class MessageFeedbackRequest(BaseModel):
    """A thumbs up or down on an agent reply."""

    kind: ThreadKind
    rating: Literal["up", "down"]

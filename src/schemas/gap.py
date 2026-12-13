"""Knowledge-gap model."""

from enum import StrEnum

from pydantic import BaseModel


class GapStatus(StrEnum):
    """Whether a gap still needs attention."""

    ACTIVE = "active"
    RESOLVED = "resolved"


class Gap(BaseModel):
    """Information the KB is missing or contradicts itself about."""

    gap_id: str
    created_at: str
    description: str
    article_ids: list[str]
    status: GapStatus = GapStatus.ACTIVE

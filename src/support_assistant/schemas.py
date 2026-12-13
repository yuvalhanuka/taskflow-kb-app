"""Schemas for the support assistant: dependencies and tool inputs."""

from dataclasses import dataclass

from pydantic import BaseModel, Field

from services.feedback.feedback_memory import FeedbackMemory
from services.gaps.gap_service import GapService
from services.kb.search_service import SearchService


@dataclass
class AssistantDeps:
    """Services the support assistant tools call."""

    search: SearchService
    gaps: GapService
    memory: FeedbackMemory


class FlagGapInput(BaseModel):
    """Input of the flag_gap tool."""

    description: str = Field(
        min_length=1,
        description="The user's question, and what is missing or which values contradict each "
        "other (with article ids).",
    )
    article_ids: list[str] = Field(
        description="Ids of the affected articles, taken from kb_query results: the articles that "
        "contradict each other, or that should hold the missing information. Empty if none fits.",
    )

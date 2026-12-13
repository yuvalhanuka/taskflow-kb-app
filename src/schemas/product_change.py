"""Product change (release note) model."""

from enum import StrEnum

from pydantic import BaseModel, Field


class ChangeSource(StrEnum):
    """Where a product change came from."""

    AUTO = "auto"
    MANUAL = "manual"
    GAP = "gap"


class ProductChange(BaseModel):
    """A product change from the changelog feed, typed manually, or started by a knowledge gap."""

    change_id: str = Field(min_length=1)
    source: ChangeSource
    published_at: str = ""
    title: str = ""
    change_type: str = ""
    plans_affected: list[str] = []
    description: str

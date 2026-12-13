"""Learned-preference model."""

from typing import Literal

from pydantic import BaseModel

AgentName = Literal["support_assistant", "kb_editor"]


class Preference(BaseModel):
    """One preference an agent learned or a person wrote for it."""

    id: int
    preference: str
    created_at: str

"""Self-learning from feedback, shared by both agents: the save tool and the prompt."""

from collections.abc import Callable
from functools import partial

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field

from services.feedback.feedback_memory import FeedbackMemory
from src.general_utils.guard import guard_tool


class UserFeedbackInput(BaseModel):
    """Input of the write_user_feedback tool."""

    preferences: str = Field(
        min_length=1,
        description="One or more reusable preferences, phrased as instructions.",
    )


def write_feedback(memory: FeedbackMemory, preferences: str) -> str:
    """Append the preferences to a feedback memory."""
    memory.add(preferences)
    return "Preferences saved."


def build_feedback_tool(memory: FeedbackMemory, description: str) -> BaseTool:
    """Create the write_user_feedback tool bound to one agent's memory."""

    @tool(args_schema=UserFeedbackInput, description=description)
    def write_user_feedback(preferences: str) -> str:
        """Save reusable preferences; the model sees `description` instead."""
        return guard_tool("write_user_feedback", partial(write_feedback, memory, preferences))

    return write_user_feedback


def feedback_prompt_provider(memory: FeedbackMemory, template: str) -> Callable[[], str]:
    """Create a provider returning the current feedback memory as a system prompt."""

    def provide() -> str:
        """Return the feedback system prompt, or "" when no preferences exist."""
        preferences = memory.read().strip()
        return template.format(memory=preferences) if preferences else ""

    return provide

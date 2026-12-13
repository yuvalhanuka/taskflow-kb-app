"""Agent middleware shared by the support assistant and the KB editor."""

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import (
    AgentMiddleware,
    ModelRequest,
    ModelResponse,
    SummarizationMiddleware,
    after_model,
)
from langchain_core.messages import AIMessage, AnyMessage, SystemMessage, ToolMessage

from services.feedback.feedback_memory import FeedbackMemory
from src.general_utils.agent_types import AnyMiddleware
from src.general_utils.feedback import feedback_prompt_provider
from src.general_utils.llm import build_chat_model
from src.schemas.config import config

logger = logging.getLogger(__name__)

ModelHandler = Callable[[ModelRequest], ModelResponse]
AsyncModelHandler = Callable[[ModelRequest], Awaitable[ModelResponse]]

INTERRUPTED_RESULT = (
    "This tool call was interrupted and its result is unknown. Call the tool again if needed."
)
SUMMARY_FAILED = "Could not summarize the history; continuing with the full history"


class SafeSummarizationMiddleware(SummarizationMiddleware):
    """Summarizes a long history; if that fails, the run continues with the full history."""

    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        """Summarize before a sync model call."""
        try:
            return super().before_model(state, runtime)
        except Exception:
            logger.exception(SUMMARY_FAILED)
            return None

    async def abefore_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        """Summarize before an async model call."""
        try:
            return await super().abefore_model(state, runtime)
        except Exception:
            logger.exception(SUMMARY_FAILED)
            return None


def build_summarization_middleware() -> SummarizationMiddleware:
    """Create the summarization middleware from config."""
    return SafeSummarizationMiddleware(
        model=build_chat_model(config.models.utility),
        trigger=("tokens", config.agents.summarization_trigger_tokens),
    )


@after_model
def log_token_usage(state: Any, runtime: Any) -> None:
    """Log token usage of the latest model response."""
    messages = state.get("messages") if isinstance(state, dict) else None
    usage = getattr(messages[-1], "usage_metadata", None) if messages else None
    if usage:
        reasoning = (usage.get("output_token_details") or {}).get("reasoning")
        logger.info(
            "Token usage: input=%d output=%d total=%d%s",
            usage.get("input_tokens", 0),
            usage.get("output_tokens", 0),
            usage.get("total_tokens", 0),
            f" reasoning={reasoning}" if reasoning is not None else "",
        )


class ExtraSystemPromptMiddleware(AgentMiddleware):
    """Adds a second system message, read fresh on every model call.

    The provider is invoked per call so changes (e.g. new reviewer preferences) apply
    immediately. The message is request-only and never stored in the checkpoint. If the
    provider fails, the model is called without the extra message.
    """

    def __init__(self, provider: Callable[[], str]) -> None:
        """Store the text provider.

        Args:
            provider: Returns the extra system prompt text; empty text adds nothing.
        """
        super().__init__()
        self._provider = provider

    def _with_extra_prompt(self, request: ModelRequest) -> ModelRequest:
        """Return the request with the extra system message first, when there is text."""
        try:
            text = self._provider().strip()
        except Exception:
            logger.exception("Could not load the extra system prompt; continuing without it")
            return request
        if not text:
            return request
        return request.override(messages=[SystemMessage(content=text), *request.messages])

    def wrap_model_call(
        self, request: ModelRequest, handler: ModelHandler
    ) -> ModelResponse | AIMessage:
        """Inject the extra system message for a sync model call."""
        return handler(self._with_extra_prompt(request))

    async def awrap_model_call(
        self, request: ModelRequest, handler: AsyncModelHandler
    ) -> ModelResponse | AIMessage:
        """Inject the extra system message for an async model call."""
        return await handler(self._with_extra_prompt(request))


def repair_tool_history(messages: list[AnyMessage]) -> list[AnyMessage]:
    """Make every tool call be followed by exactly one result.

    Model providers reject a history that breaks this rule, which an interrupted run can do.

    Returns:
        The history with missing results filled in, and orphaned, duplicated or misplaced
        results removed or moved next to their call.
    """
    results: dict[str | None, ToolMessage] = {}
    for message in messages:
        if isinstance(message, ToolMessage):
            results.setdefault(message.tool_call_id, message)
    repaired: list[AnyMessage] = []
    for message in messages:
        if isinstance(message, ToolMessage):
            continue
        repaired.append(message)
        for call in message.tool_calls if isinstance(message, AIMessage) else []:
            missing = ToolMessage(INTERRUPTED_RESULT, tool_call_id=call["id"], status="error")
            repaired.append(results.get(call["id"], missing))
    return repaired


class RepairToolHistoryMiddleware(AgentMiddleware):
    """Repairs the tool history sent to the model; the stored history is not changed."""

    def wrap_model_call(
        self, request: ModelRequest, handler: ModelHandler
    ) -> ModelResponse | AIMessage:
        """Repair the history of a sync model call."""
        return handler(request.override(messages=repair_tool_history(request.messages)))

    async def awrap_model_call(
        self, request: ModelRequest, handler: AsyncModelHandler
    ) -> ModelResponse | AIMessage:
        """Repair the history of an async model call."""
        return await handler(request.override(messages=repair_tool_history(request.messages)))


def default_middleware(memory: FeedbackMemory, feedback_prompt: str) -> list[AnyMiddleware]:
    """Build the production middleware of an agent; history repair is last, closest to the model."""
    return [
        build_summarization_middleware(),
        ExtraSystemPromptMiddleware(feedback_prompt_provider(memory, feedback_prompt)),
        log_token_usage,
        RepairToolHistoryMiddleware(),
    ]

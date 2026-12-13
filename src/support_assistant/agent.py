"""Support assistant: answers support questions from the KB with citations."""

from collections.abc import Sequence

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver

from src.general_utils.agent_types import AgentGraph, AnyMiddleware
from src.general_utils.llm import build_chat_model
from src.general_utils.middleware import default_middleware
from src.schemas.config import config
from src.support_assistant.prompts import ASSISTANT_SYSTEM_PROMPT, FEEDBACK_PROMPT
from src.support_assistant.schemas import AssistantDeps
from src.support_assistant.tools import build_assistant_tools


def build_support_assistant(
    deps: AssistantDeps,
    checkpointer: BaseCheckpointSaver[str],
    model: BaseChatModel | None = None,
    middleware: Sequence[AnyMiddleware] | None = None,
) -> AgentGraph:
    """Create the support assistant; model and middleware default to the production ones."""
    if middleware is None:
        middleware = default_middleware(deps.memory, FEEDBACK_PROMPT)
    return create_agent(
        model=model or build_chat_model(config.models.support_assistant),
        tools=build_assistant_tools(deps),
        system_prompt=ASSISTANT_SYSTEM_PROMPT,
        middleware=middleware,
        checkpointer=checkpointer,
        name="support-assistant",
    )

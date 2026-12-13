"""KB editor: turns product changes into one reviewable KB proposal."""

from collections.abc import Sequence

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver

from src.general_utils.agent_types import AgentGraph, AnyMiddleware
from src.general_utils.llm import build_chat_model
from src.general_utils.middleware import default_middleware
from src.kb_editor.prompts import EDITOR_SYSTEM_PROMPT, FEEDBACK_PROMPT
from src.kb_editor.schemas import EditorContext, EditorDeps
from src.kb_editor.tools import build_editor_tools
from src.schemas.config import config


def build_kb_editor(
    deps: EditorDeps,
    checkpointer: BaseCheckpointSaver[str],
    model: BaseChatModel | None = None,
    middleware: Sequence[AnyMiddleware] | None = None,
) -> AgentGraph:
    """Create the KB editor; model and middleware default to the production ones."""
    if middleware is None:
        middleware = default_middleware(deps.memory, FEEDBACK_PROMPT)
    return create_agent(
        model=model or build_chat_model(config.models.kb_editor),
        tools=build_editor_tools(deps),
        system_prompt=EDITOR_SYSTEM_PROMPT,
        middleware=middleware,
        checkpointer=checkpointer,
        context_schema=EditorContext,
        name="kb-editor",
    )

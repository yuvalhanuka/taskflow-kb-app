"""Tools of the support assistant."""

from functools import partial

from langchain_core.tools import BaseTool, tool

from services.gaps.gap_service import UnknownArticleError
from src.general_utils.feedback import build_feedback_tool
from src.general_utils.guard import guard_tool
from src.general_utils.kb_tools import build_kb_query_tool
from src.support_assistant.schemas import AssistantDeps, FlagGapInput

FEEDBACK_TOOL_DESCRIPTION = """Save reusable answer preferences to the shared memory.

Use when the user's feedback shows how they want answers written (length, tone, structure,
terminology). Write general rules, never TaskFlow facts or details of one question."""


def report_gap(deps: AssistantDeps, description: str, article_ids: list[str]) -> str:
    """Record a KB gap and confirm it to the model."""
    gap = deps.gaps.flag(description, article_ids)
    return f"Gap {gap.gap_id} reported to the knowledge team."


def build_flag_gap_tool(deps: AssistantDeps) -> BaseTool:
    """Create the flag_gap tool."""

    @tool(args_schema=FlagGapInput)
    def flag_gap(description: str, article_ids: list[str]) -> str:
        """Report that the KB cannot answer a question or its sources contradict each other.

        Use this whenever you decline to answer for missing or conflicting information, in
        addition to telling the user. Not for questions the KB answers fully, and not for a gap
        that kb_query already lists under KNOWN ACTIVE GAPS.
        """
        action = partial(report_gap, deps, description, article_ids)
        return guard_tool("flag_gap", action, (UnknownArticleError,))

    return flag_gap


def build_assistant_tools(deps: AssistantDeps) -> list[BaseTool]:
    """Create all support assistant tools."""
    return [
        build_kb_query_tool(deps.search, deps.gaps),
        build_flag_gap_tool(deps),
        build_feedback_tool(deps.memory, FEEDBACK_TOOL_DESCRIPTION),
    ]

"""Run both agents end to end with scripted fake models and an in-memory checkpointer."""

import sys
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, SystemMessage
from langgraph.checkpoint.memory import InMemorySaver

from services.changes.change_repository import ChangeRepository
from services.chat.thread_repository import ThreadRepository
from services.proposals.proposal_repository import ProposalRepository
from services.shared.sqlite import SqliteDb
from src.general_utils.feedback import feedback_prompt_provider
from src.general_utils.kb_tools import run_kb_query
from src.general_utils.middleware import ExtraSystemPromptMiddleware, log_token_usage
from src.kb_editor.agent import build_kb_editor
from src.kb_editor.prompts import FEEDBACK_PROMPT
from src.kb_editor.schemas import EditorContext, EditorDeps
from src.schemas import Trigger
from src.support_assistant.agent import build_support_assistant
from src.support_assistant.schemas import AssistantDeps
from tests.agents.agent_fakes import (
    FakeGaps,
    FakeKb,
    FakeMemory,
    FakeSearch,
    make_article,
    make_gap,
    scripted_model,
    tool_call,
)

THREAD = {"configurable": {"thread_id": "t1"}, "recursion_limit": 50}
USER = {"messages": [{"role": "user", "content": "go"}]}


async def test_support_assistant_queries_kb_and_flags_gap() -> None:
    search, gaps = FakeSearch(), FakeGaps()
    model = scripted_model(
        [
            tool_call("kb_query", {"query": "pro limit"}, "c1"),
            tool_call("flag_gap", {"description": "q", "article_ids": ["kb-001"]}, "c2"),
            AIMessage(content="Not in the KB."),
        ]
    )
    agent = build_support_assistant(
        AssistantDeps(search, gaps, FakeMemory()), InMemorySaver(), model, [log_token_usage]
    )  # type: ignore[arg-type]
    result = await agent.ainvoke(USER, config=THREAD)
    assert search.queries == ["pro limit"]
    assert gaps.flagged == [("q", ["kb-001"])]
    assert result["messages"][-1].content == "Not in the KB."
    tool_texts = [m.content for m in result["messages"] if m.type == "tool"]
    assert "[kb-001]" in tool_texts[0] and "https://help.example/kb-001" in tool_texts[0]


def test_kb_query_lists_only_the_gaps_of_the_found_articles() -> None:
    gaps = FakeGaps([make_gap(["kb-001"]), make_gap(["kb-777"])])
    text = run_kb_query(FakeSearch(), gaps, "limit")  # type: ignore[arg-type]
    assert "KNOWN ACTIVE GAPS" in text and "- GAP-001 (kb-001): 10 or 20?" in text
    assert "kb-777" not in text
    assert "KNOWN" not in run_kb_query(FakeSearch(), FakeGaps(), "limit")  # type: ignore[arg-type]


def editor_deps(tmp_path: Path, memory: FakeMemory) -> EditorDeps:
    kb = FakeKb({"kb-001": make_article("kb-001", version=2)})
    connection = SqliteDb(tmp_path / "t.db")
    proposals = ProposalRepository(connection)
    changes, threads = ChangeRepository(connection), ThreadRepository(connection)
    return EditorDeps(  # type: ignore[arg-type]
        kb, FakeSearch(), proposals, memory, changes, threads, FakeGaps()
    )


def item_args(root: int) -> dict[str, Any]:
    items = [{"article_id": "kb-001", "change_type": "update", "root_version": root, "body": "n"}]
    return {"rationale": "CHG-1 raised limits", "items": items}


async def test_kb_editor_retries_after_refusal_and_injects_feedback(tmp_path: Path) -> None:
    memory = FakeMemory("- Keep it short")
    deps = editor_deps(tmp_path, memory)
    model = scripted_model(
        [
            tool_call("propose_change", item_args(root=1), "c1"),
            tool_call("propose_change", item_args(root=2), "c2"),
            AIMessage(content="Done."),
        ]
    )
    stack = [
        ExtraSystemPromptMiddleware(feedback_prompt_provider(deps.memory, FEEDBACK_PROMPT)),
        log_token_usage,
    ]
    agent = build_kb_editor(deps, InMemorySaver(), model, stack)
    context = EditorContext("CHG-1", Trigger.AUTO)
    result = await agent.ainvoke(USER, config=THREAD, context=context)
    tool_texts = [m.content for m in result["messages"] if m.type == "tool"]
    assert "propose_change rejected" in tool_texts[0] and "not the live version" in tool_texts[0]
    assert "saved" in tool_texts[1]
    assert deps.proposals.get("CHG-1").trigger == Trigger.AUTO  # type: ignore[union-attr]
    system_texts = [str(m.content) for m in model.seen[0] if isinstance(m, SystemMessage)]
    assert len(system_texts) == 2 and "Keep it short" in system_texts[1]


async def test_new_preferences_apply_on_next_model_call(tmp_path: Path) -> None:
    memory = FakeMemory()
    deps = editor_deps(tmp_path, memory)
    model = scripted_model(
        [
            tool_call("write_user_feedback", {"preferences": "Use bullet lists"}, "c1"),
            AIMessage(content="Saved."),
        ]
    )
    stack = [ExtraSystemPromptMiddleware(feedback_prompt_provider(deps.memory, FEEDBACK_PROMPT))]
    agent = build_kb_editor(deps, InMemorySaver(), model, stack)
    await agent.ainvoke(USER, config=THREAD, context=EditorContext("CHG-1", Trigger.MANUAL))
    first, second = model.seen
    assert sum(isinstance(m, SystemMessage) for m in first) == 1
    assert sum(isinstance(m, SystemMessage) for m in second) == 2
    assert memory.added == ["Use bullet lists"]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

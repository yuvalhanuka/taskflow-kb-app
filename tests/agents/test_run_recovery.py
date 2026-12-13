"""Recovery of failed and interrupted runs, with real agents and a real checkpointer."""

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from services.agents.agent_runner import AgentRunner
from services.changes.change_repository import ChangeRepository
from services.chat.thread_repository import RunStatus, ThreadKind, ThreadRepository
from services.shared.sqlite import SqliteDb
from src.general_utils.feedback import feedback_prompt_provider
from src.general_utils.middleware import (
    INTERRUPTED_RESULT,
    ExtraSystemPromptMiddleware,
    RepairToolHistoryMiddleware,
    repair_tool_history,
)
from src.schemas import Trigger
from src.support_assistant.agent import build_support_assistant
from src.support_assistant.prompts import FEEDBACK_PROMPT
from src.support_assistant.schemas import AssistantDeps
from tests.agents.agent_fakes import (
    FakeGaps,
    FakeMemory,
    FakeSearch,
    ScriptedModel,
    scripted_model,
    tool_call,
)

OUTAGE = AIMessage(content="OUTAGE")


class FlakyModel(ScriptedModel):
    """Raises whenever the scripted reply is OUTAGE."""

    def _generate(self, *args: Any, **kwargs: Any) -> ChatResult:
        result = super()._generate(*args, **kwargs)
        if result.generations[0].message.content == OUTAGE.content:
            raise RuntimeError("model unavailable")
        return result


def make_runner(tmp_path: Path, replies: list[AIMessage]) -> tuple[AgentRunner, Any, FlakyModel]:
    database = SqliteDb(tmp_path / "t.db")
    threads = ThreadRepository(database)
    model = FlakyModel(messages=iter(replies), seen=[])
    deps = AssistantDeps(FakeSearch(), FakeGaps(), FakeMemory())  # type: ignore[arg-type]
    agent = build_support_assistant(deps, InMemorySaver(), model, [RepairToolHistoryMiddleware()])
    return AgentRunner(agent, agent, threads, ChangeRepository(database)), threads, model


async def chat(runner: AgentRunner, thread_id: str = "s1") -> list[tuple[str, str]]:
    return [(m.role, m.content) for m in await runner.messages(thread_id, ThreadKind.ASSISTANT)]


async def wait_until_done(threads: ThreadRepository, thread_id: str) -> None:
    async with asyncio.timeout(2):
        while threads.get(thread_id).run_status is RunStatus.RUNNING:  # type: ignore[union-attr]
            await asyncio.sleep(0.01)


async def test_retry_continues_without_repeating_the_message(tmp_path: Path) -> None:
    runner, threads, _ = make_runner(tmp_path, [OUTAGE, AIMessage(content="answer")])
    runner.bind_loop(asyncio.get_running_loop())
    with pytest.raises(RuntimeError):
        await runner.ask("s1", "question")
    assert threads.get("s1").run_status is RunStatus.FAILED
    runner.retry(threads.get("s1"))
    assert threads.get("s1").run_status is RunStatus.RUNNING
    await wait_until_done(threads, "s1")
    assert threads.get("s1").run_status is RunStatus.IDLE
    assert await chat(runner) == [("user", "question"), ("assistant", "answer")]


async def test_retry_reuses_the_trigger_of_the_failed_run(tmp_path: Path) -> None:
    runner, threads, _ = make_runner(tmp_path, [OUTAGE, AIMessage(content="done")])
    runner.bind_loop(asyncio.get_running_loop())
    with pytest.raises(RuntimeError):
        await runner.message_editor("CHG-1", "[event] changed", Trigger.ARTICLE_UPDATE)
    runner.retry(threads.get("CHG-1"))
    await wait_until_done(threads, "CHG-1")
    assert threads.get("CHG-1").run_trigger is Trigger.ARTICLE_UPDATE


async def test_new_message_finishes_the_failed_run_first(tmp_path: Path) -> None:
    replies = [OUTAGE, AIMessage(content="first answer"), AIMessage(content="second answer")]
    runner, _, _ = make_runner(tmp_path, replies)
    with pytest.raises(RuntimeError):
        await runner.ask("s1", "first")
    assert await runner.ask("s1", "second") == "second answer"
    assert await chat(runner) == [
        ("user", "first"),
        ("assistant", "first answer"),
        ("user", "second"),
        ("assistant", "second answer"),
    ]


async def test_new_message_survives_a_run_that_cannot_be_finished(tmp_path: Path) -> None:
    replies = [OUTAGE, OUTAGE, AIMessage(content="answer")]
    runner, threads, _ = make_runner(tmp_path, replies)
    with pytest.raises(RuntimeError):
        await runner.ask("s1", "first")
    assert await runner.ask("s1", "second") == "answer"
    assert threads.get("s1").run_status is RunStatus.IDLE


async def test_failed_thread_without_a_checkpoint_accepts_a_new_message(tmp_path: Path) -> None:
    runner, threads, _ = make_runner(tmp_path, [AIMessage(content="answer")])
    threads.ensure("s1", ThreadKind.ASSISTANT, "s1")
    threads.finish_run("s1", RunStatus.FAILED)
    assert await runner.ask("s1", "question") == "answer"


async def test_run_cut_off_before_its_tool_result_recovers(tmp_path: Path) -> None:
    runner, threads, model = make_runner(tmp_path, [OUTAGE, AIMessage(content="answer")])
    agent = runner._agents[ThreadKind.ASSISTANT]
    config = runner._run_config("s1")
    threads.ensure("s1", ThreadKind.ASSISTANT, "s1")
    history = [HumanMessage("first"), tool_call("kb_query", {"query": "x"}, "c1")]
    await agent.aupdate_state(config, {"messages": history}, as_node="tools")
    threads.finish_run("s1", RunStatus.FAILED)
    assert await runner.ask("s1", "second") == "answer"
    sent = [message for message in model.seen[-1] if message.type != "system"]
    assert [message.type for message in sent] == ["human", "ai", "tool", "human"]
    assert sent[2].content == INTERRUPTED_RESULT


def test_repair_removes_orphans_and_duplicates_and_moves_results() -> None:
    call = tool_call("kb_query", {"query": "x"}, "c1")
    result = ToolMessage("found", tool_call_id="c1")
    question = HumanMessage("next")
    broken = [
        ToolMessage("orphan", tool_call_id="gone"),
        call,
        question,
        result,
        ToolMessage("duplicate", tool_call_id="c1"),
    ]
    assert repair_tool_history(broken) == [call, result, question]


def test_repair_keeps_a_healthy_history_unchanged() -> None:
    call = AIMessage(
        content="",
        tool_calls=[{"name": "kb_query", "args": {}, "id": name} for name in ("c1", "c2")],
    )
    results = [ToolMessage(name, tool_call_id=name) for name in ("c1", "c2")]
    healthy = [HumanMessage("q"), call, *results, AIMessage("a")]
    assert repair_tool_history(healthy) == healthy


async def test_ask_agent_saves_and_applies_learned_preferences() -> None:
    memory = FakeMemory()
    replies = [
        tool_call("write_user_feedback", {"preferences": "Use bullets"}),
        AIMessage(content="Noted."),
    ]
    model = scripted_model(replies)
    stack = [ExtraSystemPromptMiddleware(feedback_prompt_provider(memory, FEEDBACK_PROMPT))]  # type: ignore[arg-type]
    deps = AssistantDeps(FakeSearch(), FakeGaps(), memory)  # type: ignore[arg-type]
    agent = build_support_assistant(deps, InMemorySaver(), model, stack)
    config = {"configurable": {"thread_id": "t"}}
    await agent.ainvoke({"messages": [{"role": "user", "content": "use bullets"}]}, config)
    assert memory.added == ["Use bullets"]
    assert any(m.type == "system" and "Use bullets" in str(m.content) for m in model.seen[1])


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

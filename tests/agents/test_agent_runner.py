"""Tests of AgentRunner: message mapping, per-thread serialization and loop scheduling."""

import asyncio
import sys
import threading
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from services.agents.agent_runner import AgentRunner
from services.agents.chat_messages import to_chat_message
from services.agents.factory import open_checkpointer
from services.changes.change_repository import ChangeRepository
from services.chat.thread_repository import ThreadKind, ThreadRepository
from services.shared.sqlite import SqliteDb
from src.schemas import ChangeSource, ProductChange, Trigger
from src.schemas.config import config
from src.support_assistant.agent import build_support_assistant
from src.support_assistant.schemas import AssistantDeps
from tests.agents.agent_fakes import (
    FakeGaps,
    FakeMemory,
    FakeSearch,
    make_article,
    scripted_model,
    tool_call,
)


class RecordingAgent:
    """Fake compiled agent recording invocations and tracking concurrency."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.running = 0
        self.max_running = 0
        self.thread_names: list[str] = []
        self.done = threading.Event()

    async def ainvoke(self, payload: dict[str, Any], config: Any, context: Any) -> dict[str, Any]:
        self.running += 1
        self.max_running = max(self.max_running, self.running)
        self.thread_names.append(threading.current_thread().name)
        await asyncio.sleep(0.01)
        self.calls.append({"payload": payload, "config": config, "context": context})
        self.running -= 1
        self.done.set()
        return {"messages": [AIMessage(content="ok")]}


@pytest.fixture
def repos(tmp_path: Path) -> tuple[ThreadRepository, ChangeRepository]:
    connection = SqliteDb(tmp_path / "t.db")
    return ThreadRepository(connection), ChangeRepository(connection)


def make_runner(repos: Any, agent: Any) -> AgentRunner:
    return AgentRunner(agent, agent, repos[0], repos[1], recursion_limit=77)


def auto_change() -> ProductChange:
    return ProductChange(
        change_id="CHG-1", source=ChangeSource.AUTO, title="Limits", description="Raised limits"
    )


async def test_messages_map_roles_and_hide_tool_messages(tmp_path: Path) -> None:
    saver, connection = await open_checkpointer(tmp_path / "cp.db")
    model = scripted_model(
        [
            tool_call("kb_query", {"query": "x"}),
            AIMessage(content="The answer."),
            AIMessage(content="Second."),
        ]
    )
    agent = build_support_assistant(
        AssistantDeps(FakeSearch(), FakeGaps(), FakeMemory()), saver, model, []
    )  # type: ignore[arg-type]
    runner = AgentRunner(agent, agent, None, None)  # type: ignore[arg-type]
    config = {"configurable": {"thread_id": "t1"}}
    await agent.ainvoke({"messages": [{"role": "user", "content": "[event] New change"}]}, config)
    await agent.ainvoke({"messages": [{"role": "user", "content": "hello"}]}, config)
    messages = await runner.messages("t1", ThreadKind.ASSISTANT)
    await connection.close()
    assert (messages[0].role, messages[0].content) == ("event", "New change")
    assert [m.role for m in messages][:2] == ["event", "assistant"]
    assert ("user", "hello") in [(m.role, m.content) for m in messages]
    assert all(m.id for m in messages)
    assert all(m.content and m.role in ("user", "assistant", "event") for m in messages)
    assert not any("Pro plan" in m.content for m in messages)


async def test_messages_of_unknown_thread_is_empty(tmp_path: Path) -> None:
    saver, connection = await open_checkpointer(tmp_path / "cp.db")
    agent = build_support_assistant(
        AssistantDeps(FakeSearch(), FakeGaps(), FakeMemory()), saver, scripted_model([]), []
    )  # type: ignore[arg-type]
    runner = AgentRunner(agent, agent, None, None)  # type: ignore[arg-type]
    assert await runner.messages("nope", ThreadKind.EDITOR) == []
    await connection.close()


async def test_ask_passes_context_limit_and_touches_thread(repos: Any) -> None:
    agent = RecordingAgent()
    runner = make_runner(repos, agent)
    reply = await runner.ask("s-1", "How many actions?")
    call = agent.calls[0]
    assert reply == "ok" and call["context"] is None
    assert call["config"]["recursion_limit"] == 77
    assert call["config"]["configurable"]["thread_id"] == "s-1"
    assert repos[0].get("s-1").kind == ThreadKind.ASSISTANT  # type: ignore[union-attr]


async def test_same_thread_never_runs_concurrently(repos: Any) -> None:
    agent = RecordingAgent()
    runner = make_runner(repos, agent)
    await asyncio.gather(
        *(runner.message_editor("CHG-1", f"m{i}", Trigger.MANUAL) for i in range(3))
    )
    assert agent.max_running == 1 and len(agent.calls) == 3


async def test_notify_schedules_on_bound_loop_from_other_thread(repos: Any) -> None:
    agent = RecordingAgent()
    runner = make_runner(repos, agent)
    runner.bind_loop(asyncio.get_running_loop())
    worker = threading.Thread(
        target=runner.notify_article_changed, args=("CHG-1", ["kb-1", "kb-2"])
    )
    worker.start()
    await asyncio.to_thread(agent.done.wait, 2)
    worker.join()
    call = agent.calls[0]
    assert call["payload"]["messages"][0]["content"].startswith("[event]")
    assert "kb-1, kb-2" in call["payload"]["messages"][0]["content"]
    assert (
        call["context"].trigger == Trigger.ARTICLE_UPDATE and call["context"].change_id == "CHG-1"
    )
    assert agent.thread_names == [threading.current_thread().name]
    assert repos[0].get("CHG-1").kind == ThreadKind.EDITOR  # type: ignore[union-attr]


async def test_start_change_manual_sends_manual_event_with_manual_trigger(repos: Any) -> None:
    agent = RecordingAgent()
    runner = make_runner(repos, agent)
    runner.bind_loop(asyncio.get_running_loop())
    runner.start_change(
        ProductChange(change_id="MAN-001", source=ChangeSource.MANUAL, description="")
    )
    await asyncio.to_thread(agent.done.wait, 2)
    call = agent.calls[0]
    text = call["payload"]["messages"][0]["content"]
    assert call["context"].trigger == Trigger.MANUAL and call["context"].change_id == "MAN-001"
    assert text.startswith("[event] New manual product change MAN-001")
    assert "update_change_details" in text
    assert repos[0].get("MAN-001").title == "MAN-001"


async def test_start_change_runs_auto_trigger_event(repos: Any) -> None:
    agent = RecordingAgent()
    runner = make_runner(repos, agent)
    runner.bind_loop(asyncio.get_running_loop())
    runner.start_change(auto_change())
    await asyncio.to_thread(agent.done.wait, 2)
    call = agent.calls[0]
    assert call["context"].trigger == Trigger.AUTO
    assert "Create the proposal" in str(call["payload"])


async def test_start_change_runs_gap_event(repos: Any) -> None:
    agent = RecordingAgent()
    runner = make_runner(repos, agent)
    runner.bind_loop(asyncio.get_running_loop())
    runner.start_change(
        ProductChange(change_id="GAP-001", source=ChangeSource.GAP, description="30 or 60?")
    )
    await asyncio.to_thread(agent.done.wait, 2)
    call = agent.calls[0]
    assert call["context"].trigger == Trigger.GAP
    assert "New knowledge gap" in str(call["payload"]) and "30 or 60?" in str(call["payload"])


async def test_approval_asks_the_agent_to_learn(repos: Any) -> None:
    agent = RecordingAgent()
    runner = make_runner(repos, agent)
    runner.bind_loop(asyncio.get_running_loop())
    runner.notify_accepted("CHG-1")
    await asyncio.to_thread(agent.done.wait, 2)
    text = str(agent.calls[0]["payload"])
    assert "approved" in text and "write_user_feedback" in text


async def test_notify_rejected_and_manual_edit_texts(repos: Any) -> None:
    agent = RecordingAgent()
    runner = make_runner(repos, agent)
    runner.bind_loop(asyncio.get_running_loop())
    runner.notify_rejected("CHG-1", "too long")
    await asyncio.to_thread(agent.done.wait, 2)
    agent.done.clear()
    before = make_article("kb-1")
    after = before.model_copy(update={"title": "Better title", "tags": ["fresh"]})
    runner.notify_manual_edit("CHG-1", before, after)
    await asyncio.to_thread(agent.done.wait, 2)
    rejected, edited = (str(c["payload"]) for c in agent.calls)
    assert "too long" in rejected and "write_user_feedback" in rejected
    assert f"title: {before.title}" in edited and "title: Better title" in edited
    assert "tags: ['fresh']" in edited
    assert "body: " not in edited


def test_an_edit_that_changes_nothing_starts_no_run(
    repos: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = make_runner(repos, RecordingAgent())
    monkeypatch.setattr(runner, "_schedule_event", lambda *_: pytest.fail("started a run"))
    runner.notify_manual_edit("CHG-1", make_article("kb-1"), make_article("kb-1"))


def test_chat_memory_and_app_tables_use_separate_files() -> None:
    assert config.paths.checkpoints != config.paths.sqlite


async def test_notify_without_bound_loop_does_not_raise(repos: Any) -> None:
    agent = RecordingAgent()
    make_runner(repos, agent).notify_rejected("CHG-1", None)
    assert agent.calls == []


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))


def test_a_silent_reply_is_not_shown() -> None:
    assert to_chat_message(AIMessage(content="")) is None

"""Builds both agents and the runner that invokes them."""

import asyncio
from pathlib import Path

import aiosqlite
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from services.agents.agent_runner import AgentRunner
from src.kb_editor.agent import build_kb_editor
from src.kb_editor.schemas import EditorDeps
from src.schemas.config import config
from src.support_assistant.agent import build_support_assistant
from src.support_assistant.schemas import AssistantDeps


async def open_checkpointer(path: Path) -> tuple[AsyncSqliteSaver, aiosqlite.Connection]:
    """Open an async SQLite checkpointer.

    Returns:
        The saver (tables created) and its connection, to be closed by the caller.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = await aiosqlite.connect(path, timeout=30)
    saver = AsyncSqliteSaver(connection)
    await saver.setup()
    return saver, connection


async def build_agent_runner(assistant_deps: AssistantDeps, editor_deps: EditorDeps) -> AgentRunner:
    """Build both agents on one checkpointer, and a runner bound to the running event loop."""
    saver, connection = await open_checkpointer(config.paths.checkpoints)
    runner = AgentRunner(
        build_support_assistant(assistant_deps, saver),
        build_kb_editor(editor_deps, saver),
        editor_deps.threads,
        editor_deps.changes,
        recursion_limit=config.agents.recursion_limit,
        on_close=connection.close,
    )
    runner.bind_loop(asyncio.get_running_loop())
    return runner

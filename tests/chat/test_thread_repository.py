"""Tests for ThreadRepository unread logic."""

import sys

import pytest

from services.chat.thread_repository import RunStatus, ThreadKind, ThreadRepository
from services.shared.sqlite import SqliteDb
from src.schemas import Trigger


def _repo(connection: SqliteDb) -> ThreadRepository:
    return ThreadRepository(connection)


def _set_times(connection: SqliteDb, thread_id: str, message: str, read: str) -> None:
    connection.write(
        "UPDATE chat_threads SET last_message_at = ?, last_read_at = ? WHERE thread_id = ?",
        (message, read, thread_id),
    )


def test_ensure_is_idempotent_and_starts_read(connection: SqliteDb) -> None:
    repo = _repo(connection)
    repo.ensure("t1", ThreadKind.EDITOR, "First")
    repo.ensure("t1", ThreadKind.EDITOR, "Other title")
    thread = repo.get("t1")
    assert thread is not None
    assert thread.title == "First"
    assert thread.unread is False
    assert repo.get("missing") is None


def test_finished_run_marks_unread_and_mark_read_clears(connection: SqliteDb) -> None:
    repo = _repo(connection)
    repo.ensure("t1", ThreadKind.ASSISTANT, "A")
    _set_times(connection, "t1", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00")
    repo.finish_run("t1", RunStatus.IDLE)
    thread = repo.get("t1")
    assert thread is not None
    assert thread.unread is True
    repo.mark_read("t1")
    thread = repo.get("t1")
    assert thread is not None
    assert thread.unread is False


def test_list_filters_kind_and_orders_by_activity(connection: SqliteDb) -> None:
    repo = _repo(connection)
    repo.ensure("old", ThreadKind.EDITOR, "Old")
    repo.ensure("new", ThreadKind.EDITOR, "New")
    repo.ensure("ask", ThreadKind.ASSISTANT, "Ask")
    _set_times(connection, "old", "2026-01-01T00:00:00+00:00", "")
    _set_times(connection, "new", "2026-02-01T00:00:00+00:00", "")
    assert [t.thread_id for t in repo.list(ThreadKind.EDITOR)] == ["new", "old"]
    assert [t.thread_id for t in repo.list(ThreadKind.ASSISTANT)] == ["ask"]
    assert repo.list(ThreadKind.EDITOR)[0].unread is True


def test_only_running_threads_fail_at_startup_and_keep_their_trigger(connection: SqliteDb) -> None:
    repo = _repo(connection)
    for thread_id in ("cut-off", "done"):
        repo.ensure(thread_id, ThreadKind.EDITOR, thread_id)
        repo.start_run(thread_id, Trigger.ARTICLE_UPDATE)
    repo.finish_run("done", RunStatus.IDLE)
    repo.fail_interrupted_runs()
    cut_off, done = repo.get("cut-off"), repo.get("done")
    assert cut_off is not None and done is not None
    assert (cut_off.run_status, cut_off.run_trigger) == (RunStatus.FAILED, Trigger.ARTICLE_UPDATE)
    assert done.run_status is RunStatus.IDLE


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

"""SQLite persistence for chat threads and their unread state."""

from __future__ import annotations

import logging
import sqlite3
from enum import StrEnum

from pydantic import BaseModel

from services.shared.sqlite import SqliteDb
from services.shared.time_utils import utc_now_iso
from src.schemas.proposal import Trigger

logger = logging.getLogger(__name__)

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS chat_threads (
    thread_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    last_message_at TEXT NOT NULL,
    last_read_at TEXT NOT NULL,
    run_status TEXT NOT NULL DEFAULT 'idle',
    run_trigger TEXT
)
"""


class ThreadKind(StrEnum):
    """Which chat a thread belongs to."""

    EDITOR = "editor"
    ASSISTANT = "assistant"


class RunStatus(StrEnum):
    """State of a thread's latest agent run."""

    IDLE = "idle"
    RUNNING = "running"
    FAILED = "failed"


class Thread(BaseModel):
    """A chat thread with unread state."""

    thread_id: str
    kind: ThreadKind
    title: str
    last_message_at: str
    last_read_at: str
    unread: bool
    run_status: RunStatus = RunStatus.IDLE
    run_trigger: Trigger | None = None


def _to_thread(row: sqlite3.Row) -> Thread:
    """Convert a table row into a thread."""
    return Thread(
        thread_id=row["thread_id"],
        kind=row["kind"],
        title=row["title"],
        last_message_at=row["last_message_at"],
        last_read_at=row["last_read_at"],
        unread=row["last_message_at"] > row["last_read_at"],
        run_status=row["run_status"],
        run_trigger=row["run_trigger"],
    )


class ThreadRepository:
    """Stores chat threads in the ``chat_threads`` table."""

    def __init__(self, db: SqliteDb) -> None:
        """Create the table if missing."""
        self._db = db
        self._db.write(_CREATE_TABLE)

    def ensure(self, thread_id: str, kind: ThreadKind, title: str) -> None:
        """Create a thread (already read) if it does not exist."""
        now = utc_now_iso()
        self._db.write(
            "INSERT OR IGNORE INTO chat_threads "
            "(thread_id, kind, title, last_message_at, last_read_at) VALUES (?, ?, ?, ?, ?)",
            (thread_id, kind.value, title, now, now),
        )

    def rename(self, thread_id: str, title: str) -> None:
        """Change a thread's display title."""
        self._db.write("UPDATE chat_threads SET title = ? WHERE thread_id = ?", (title, thread_id))

    def start_run(self, thread_id: str, trigger: Trigger | None) -> None:
        """Record that an agent run started.

        Args:
            trigger: What caused the run, kept so a retry can reuse it; None for support chats.
        """
        self._db.write(
            "UPDATE chat_threads SET run_status = ?, run_trigger = ? WHERE thread_id = ?",
            (RunStatus.RUNNING.value, trigger, thread_id),
        )

    def finish_run(self, thread_id: str, status: RunStatus) -> None:
        """Record how an agent run ended and mark the thread as updated."""
        self._db.write(
            "UPDATE chat_threads SET run_status = ?, last_message_at = ? WHERE thread_id = ?",
            (status.value, utc_now_iso(), thread_id),
        )

    def fail_interrupted_runs(self) -> None:
        """Mark runs that were cut off by a shutdown as failed; call once at startup."""
        self._db.write(
            "UPDATE chat_threads SET run_status = ?, last_message_at = ? WHERE run_status = ?",
            (RunStatus.FAILED.value, utc_now_iso(), RunStatus.RUNNING.value),
        )

    def mark_read(self, thread_id: str) -> None:
        """Record that the user read the thread."""
        self._db.write(
            "UPDATE chat_threads SET last_read_at = ? WHERE thread_id = ?",
            (utc_now_iso(), thread_id),
        )

    def list(self, kind: ThreadKind) -> list[Thread]:
        """List threads of one kind, newest activity first."""
        rows = self._db.query_all(
            "SELECT * FROM chat_threads WHERE kind = ? ORDER BY last_message_at DESC",
            (kind.value,),
        )
        return [_to_thread(row) for row in rows]

    def get(self, thread_id: str) -> Thread | None:
        """Fetch one thread."""
        row = self._db.query_one("SELECT * FROM chat_threads WHERE thread_id = ?", (thread_id,))
        return _to_thread(row) if row else None

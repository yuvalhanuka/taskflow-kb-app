"""Thread-safe SQLite wrapper shared by the repositories."""

import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

BUSY_TIMEOUT_MS = 30000

Params = Sequence[Any]


class SqliteDb:
    """One shared SQLite connection guarded by a single lock for reads and writes."""

    def __init__(self, path: Path) -> None:
        """Open the database in WAL mode with row access by column name."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run several statements as one commit; an error rolls all of them back.

        Keep it short: every other access waits until it ends.
        """
        with self._lock, self._connection:
            yield self._connection

    def write(self, sql: str, params: Params = ()) -> None:
        """Execute one statement and commit, serialized with every other access."""
        with self.transaction() as connection:
            connection.execute(sql, params)

    def query_all(self, sql: str, params: Params = ()) -> list[sqlite3.Row]:
        """Run a query and fetch every row."""
        with self._lock:
            return self._connection.execute(sql, params).fetchall()

    def query_one(self, sql: str, params: Params = ()) -> sqlite3.Row | None:
        """Run a query and fetch the first row."""
        with self._lock:
            row: sqlite3.Row | None = self._connection.execute(sql, params).fetchone()
        return row

"""SQLite persistence for knowledge gaps."""

from __future__ import annotations

import json
from collections.abc import Iterable
from sqlite3 import Row

from services.shared.sqlite import SqliteDb
from services.shared.time_utils import utc_now_iso
from src.schemas import Gap, GapStatus

_TABLE = """CREATE TABLE IF NOT EXISTS gaps (
    gap_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    description TEXT NOT NULL,
    article_ids TEXT NOT NULL,
    status TEXT NOT NULL
)"""


class GapRepository:
    """Stores gaps in the `gaps` table; gaps are never deleted."""

    def __init__(self, db: SqliteDb) -> None:
        """Create the table if missing."""
        self._db = db
        db.write(_TABLE)

    def add(self, description: str, article_ids: list[str]) -> Gap:
        """Store a new active gap with the next id: GAP-001, GAP-002, ..."""
        with self._db.transaction() as connection:
            count = connection.execute("SELECT COUNT(*) FROM gaps").fetchone()[0]
            gap = Gap(
                gap_id=f"GAP-{count + 1:03d}",
                created_at=utc_now_iso(),
                description=description,
                article_ids=article_ids,
            )
            values = gap.model_dump() | {"article_ids": json.dumps(article_ids)}
            connection.execute("INSERT INTO gaps VALUES (?, ?, ?, ?, ?)", tuple(values.values()))
        return gap

    def get(self, gap_id: str) -> Gap | None:
        """Return one gap, or None if unknown."""
        row = self._db.query_one("SELECT * FROM gaps WHERE gap_id = ?", (gap_id,))
        return _to_gap(row) if row else None

    def active_touching(self, article_ids: Iterable[str]) -> list[Gap]:
        """List the active gaps that affect any of the given articles, newest first."""
        wanted = set(article_ids)
        return [
            gap
            for gap in self.list()
            if gap.status is GapStatus.ACTIVE and wanted.intersection(gap.article_ids)
        ]

    def resolve(self, gap_id: str) -> None:
        """Mark a gap as resolved."""
        self._db.write(
            "UPDATE gaps SET status = ? WHERE gap_id = ?", (GapStatus.RESOLVED.value, gap_id)
        )

    def list(self) -> list[Gap]:
        """List every gap, newest first."""
        rows = self._db.query_all("SELECT * FROM gaps ORDER BY rowid DESC")
        return [_to_gap(row) for row in rows]


def _to_gap(row: Row) -> Gap:
    """Convert a table row to a gap."""
    return Gap(**{**dict(row), "article_ids": json.loads(row["article_ids"])})

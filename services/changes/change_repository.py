"""SQLite persistence for product changes."""

from __future__ import annotations

import json
import logging
import sqlite3

from services.shared.sqlite import SqliteDb
from src.schemas import ProductChange

logger = logging.getLogger(__name__)

MANUAL_PREFIX = "MAN-"

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS product_changes (
    change_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    published_at TEXT NOT NULL,
    title TEXT NOT NULL,
    change_type TEXT NOT NULL,
    plans_affected TEXT NOT NULL,
    description TEXT NOT NULL
)
"""

_UPSERT = """
INSERT INTO product_changes
    (change_id, source, published_at, title, change_type, plans_affected, description)
VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(change_id) DO UPDATE SET
    source=excluded.source,
    published_at=excluded.published_at,
    title=excluded.title,
    change_type=excluded.change_type,
    plans_affected=excluded.plans_affected,
    description=excluded.description
"""


def _to_change(row: sqlite3.Row) -> ProductChange:
    """Convert a table row into a product change."""
    return ProductChange(
        change_id=row["change_id"],
        source=row["source"],
        published_at=row["published_at"],
        title=row["title"],
        change_type=row["change_type"],
        plans_affected=json.loads(row["plans_affected"]),
        description=row["description"],
    )


class ChangeRepository:
    """Stores product changes in the ``product_changes`` table."""

    def __init__(self, db: SqliteDb) -> None:
        """Create the table if missing."""
        self._db = db
        self._db.write(_CREATE_TABLE)

    def upsert(self, change: ProductChange) -> None:
        """Insert or update a product change."""
        values = (
            change.change_id,
            change.source.value,
            change.published_at,
            change.title,
            change.change_type,
            json.dumps(change.plans_affected),
            change.description,
        )
        self._db.write(_UPSERT, values)
        logger.info("Stored product change %s", change.change_id)

    def get(self, change_id: str) -> ProductChange | None:
        """Fetch one change."""
        row = self._db.query_one("SELECT * FROM product_changes WHERE change_id = ?", (change_id,))
        return _to_change(row) if row else None

    def list(self) -> list[ProductChange]:
        """List all changes, newest first."""
        rows = self._db.query_all(
            "SELECT * FROM product_changes ORDER BY published_at DESC, rowid DESC"
        )
        return [_to_change(row) for row in rows]

    def next_manual_id(self) -> str:
        """Return the next manual change id: MAN-001, MAN-002, ..."""
        rows = self._db.query_all(
            "SELECT change_id FROM product_changes WHERE change_id LIKE ?",
            (f"{MANUAL_PREFIX}%",),
        )
        numbers = [_manual_number(row["change_id"]) for row in rows]
        return f"{MANUAL_PREFIX}{max(numbers, default=0) + 1:03d}"


def _manual_number(change_id: str) -> int:
    """Extract the number of a manual change id such as MAN-007, or 0 when it has none."""
    suffix = change_id.removeprefix(MANUAL_PREFIX)
    return int(suffix) if suffix.isdigit() else 0

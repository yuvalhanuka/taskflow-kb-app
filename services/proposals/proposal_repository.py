"""SQLite persistence for proposals."""

from __future__ import annotations

import builtins
import logging
import sqlite3

from pydantic import TypeAdapter

from services.shared.sqlite import SqliteDb
from services.shared.time_utils import utc_now_iso
from src.schemas import Article, ArticleChange, Proposal, ProposalStatus

logger = logging.getLogger(__name__)

_ITEMS_ADAPTER = TypeAdapter(list[ArticleChange])

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS proposals (
    change_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    conflict INTEGER NOT NULL,
    trigger TEXT NOT NULL,
    rationale TEXT NOT NULL,
    items TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""

_REPLACE = """
INSERT OR REPLACE INTO proposals
    (change_id, status, conflict, trigger, rationale, items, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?)
"""


def _to_proposal(row: sqlite3.Row) -> Proposal:
    """Convert a table row into a proposal."""
    return Proposal(
        change_id=row["change_id"],
        status=row["status"],
        conflict=bool(row["conflict"]),
        trigger=row["trigger"],
        rationale=row["rationale"],
        items=_ITEMS_ADAPTER.validate_json(row["items"]),
        updated_at=row["updated_at"],
    )


class ProposalRepository:
    """Stores proposals (items as JSON) in the ``proposals`` table."""

    def __init__(self, db: SqliteDb) -> None:
        """Create the table if missing."""
        self._db = db
        self._db.write(_CREATE_TABLE)

    def exists(self, change_id: str) -> bool:
        """Check whether a proposal exists for a change."""
        row = self._db.query_one("SELECT 1 FROM proposals WHERE change_id = ?", (change_id,))
        return row is not None

    def get(self, change_id: str) -> Proposal | None:
        """Fetch a proposal."""
        row = self._db.query_one("SELECT * FROM proposals WHERE change_id = ?", (change_id,))
        return _to_proposal(row) if row else None

    def list(self, status: ProposalStatus | None = None) -> builtins.list[Proposal]:
        """List proposals, newest update first."""
        query = "SELECT * FROM proposals"
        params: tuple[str, ...] = ()
        if status is not None:
            query += " WHERE status = ?"
            params = (status.value,)
        rows = self._db.query_all(query + " ORDER BY updated_at DESC", params)
        return [_to_proposal(row) for row in rows]

    def save(self, proposal: Proposal) -> None:
        """Insert or replace a proposal, reopening it and clearing any conflict."""
        values = (
            proposal.change_id,
            ProposalStatus.OPEN.value,
            0,
            proposal.trigger.value,
            proposal.rationale,
            _ITEMS_ADAPTER.dump_json(proposal.items).decode(),
            utc_now_iso(),
        )
        self._db.write(_REPLACE, values)
        logger.info("Saved proposal %s", proposal.change_id)

    def set_status(self, change_id: str, status: ProposalStatus) -> None:
        """Update the review status."""
        self._db.write(
            "UPDATE proposals SET status = ? WHERE change_id = ?", (status.value, change_id)
        )

    def set_conflict(self, change_id: str, conflict: bool) -> None:
        """Update the conflict flag."""
        self._db.write(
            "UPDATE proposals SET conflict = ? WHERE change_id = ?", (int(conflict), change_id)
        )

    def open_touching(self, article_id: str) -> builtins.list[Proposal]:
        """List open proposals with an item for an article."""
        return [
            proposal
            for proposal in self.list(ProposalStatus.OPEN)
            if any(item.article_id == article_id for item in proposal.items)
        ]

    def update_item_article(
        self, change_id: str, article_id: str, new_article: Article
    ) -> Proposal:
        """Replace the "after" article of one proposal item (manual edit).

        Raises:
            KeyError: If the proposal or the item does not exist.
        """
        proposal = self.get(change_id)
        if proposal is None:
            raise KeyError(change_id)
        item = self._find_item(proposal, article_id)
        item.new_article = new_article
        item.article_title = new_article.title
        self._store_items(proposal)
        return proposal

    def _find_item(self, proposal: Proposal, article_id: str) -> ArticleChange:
        """Find the item of a proposal for an article.

        Raises:
            KeyError: If the proposal has no item for the article.
        """
        for item in proposal.items:
            if item.article_id == article_id:
                return item
        raise KeyError(f"{proposal.change_id}/{article_id}")

    def _store_items(self, proposal: Proposal) -> None:
        """Persist the items of a proposal and refresh its update time."""
        proposal.updated_at = utc_now_iso()
        self._db.write(
            "UPDATE proposals SET items = ?, updated_at = ? WHERE change_id = ?",
            (
                _ITEMS_ADAPTER.dump_json(proposal.items).decode(),
                proposal.updated_at,
                proposal.change_id,
            ),
        )

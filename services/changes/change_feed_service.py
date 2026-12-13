"""Polls the product changelog and dispatches unseen changes."""

import csv
import logging
import threading
from pathlib import Path

import httpx

from services.changes.change_repository import ChangeRepository
from services.changes.dispatcher import EditorDispatcher
from src.schemas import ChangeSource, ProductChange

logger = logging.getLogger(__name__)

PLANS_SEPARATOR = ";"
REQUEST_TIMEOUT_SECONDS = 30.0


def load_changelog_csv(path: Path) -> list[dict[str, str]]:
    """Read the changelog CSV into row dictionaries."""
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _row_to_change(row: dict[str, str]) -> ProductChange:
    """Convert a changelog row into an auto-sourced product change."""
    plans = row.get("plans_affected", "")
    return ProductChange(
        change_id=row["change_id"],
        source=ChangeSource.AUTO,
        published_at=row.get("published_at", ""),
        title=row.get("title", ""),
        change_type=row.get("change_type", ""),
        plans_affected=[plan.strip() for plan in plans.split(PLANS_SEPARATOR) if plan.strip()],
        description=row["description"],
    )


class ChangeFeedService:
    """Fetches the changelog and starts the agent once for every new change."""

    def __init__(
        self,
        changelog_url: str,
        changes: ChangeRepository,
        runner: EditorDispatcher,
        client: httpx.Client | None = None,
    ) -> None:
        """Store dependencies.

        Args:
            changes: Product change repository; a stored change counts as processed.
        """
        self._url = changelog_url
        self._changes = changes
        self._runner = runner
        self._client = client
        self._lock = threading.Lock()

    def poll(self) -> list[str]:
        """Start the KB editor once for every change not stored yet, and return their ids."""
        rows = self._fetch_rows()
        with self._lock:
            handled = [self._dispatch_safely(row) for row in rows]
        dispatched = [change_id for change_id in handled if change_id]
        logger.info("Feed poll dispatched %d change(s)", len(dispatched))
        return dispatched

    def _dispatch_safely(self, row: dict[str, str]) -> str | None:
        """Handle one row, so that a row that fails does not block the others."""
        try:
            return self._dispatch_if_new(row)
        except Exception:
            logger.exception("Skipped a changelog row that failed: %r", row)
            return None

    def _dispatch_if_new(self, row: dict[str, str]) -> str | None:
        """Store and dispatch a new change, and return its id; skip a known one."""
        change = _row_to_change(row)
        if self._changes.get(change.change_id) is not None:
            return None
        self._changes.upsert(change)
        self._runner.start_change(change)
        return change.change_id

    def _fetch_rows(self) -> list[dict[str, str]]:
        """Fetch the changelog rows, using the injected client when present."""
        if self._client is not None:
            return self._get_json(self._client)
        with httpx.Client(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            return self._get_json(client)

    def _get_json(self, client: httpx.Client) -> list[dict[str, str]]:
        """GET the changelog URL and parse the JSON body.

        Raises:
            httpx.HTTPStatusError: When the endpoint returns an error status.
        """
        response = client.get(self._url)
        response.raise_for_status()
        return list(response.json())

"""Turns knowledge gaps into product changes for the KB editor."""

from services.changes.change_repository import ChangeRepository
from services.changes.dispatcher import EditorDispatcher
from src.schemas import ChangeSource, Gap, ProductChange


class GapChangeService:
    """Starts the KB editor once for every new gap."""

    def __init__(self, changes: ChangeRepository, runner: EditorDispatcher) -> None:
        """Create the service."""
        self._changes = changes
        self._runner = runner

    def on_gap_flagged(self, gap: Gap) -> None:
        """Store the gap as a product change with the same id, and start the KB editor."""
        articles = ", ".join(gap.article_ids) or "none"
        change = ProductChange(
            change_id=gap.gap_id,
            source=ChangeSource.GAP,
            published_at=gap.created_at[:10],
            description=f"{gap.description}\nRelated articles: {articles}",
        )
        self._changes.upsert(change)
        self._runner.start_change(change)

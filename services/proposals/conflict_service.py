"""Flags open proposals whose articles changed in the KB."""

import logging

from services.changes.dispatcher import EditorDispatcher
from services.proposals.proposal_repository import ProposalRepository

logger = logging.getLogger(__name__)


class ConflictService:
    """KbService listener that marks affected open proposals as conflicting."""

    def __init__(self, proposals: ProposalRepository, runner: EditorDispatcher) -> None:
        """Store dependencies."""
        self._proposals = proposals
        self._runner = runner

    def on_articles_changed(self, article_ids: list[str], source_change_id: str | None) -> None:
        """Flag and notify every open proposal touching the changed articles.

        Args:
            source_change_id: Change that caused the update; its proposal is skipped.
        """
        for change_id in self._affected_change_ids(article_ids, source_change_id):
            try:
                self._flag(change_id, article_ids)
            except Exception:
                logger.exception("Could not flag the conflict on proposal %s", change_id)

    def _flag(self, change_id: str, article_ids: list[str]) -> None:
        """Block one proposal from approval and ask the KB editor to adjust it."""
        self._proposals.set_conflict(change_id, True)
        logger.info("Conflict on proposal %s for %s", change_id, article_ids)
        self._runner.notify_article_changed(change_id, article_ids)

    def _affected_change_ids(
        self, article_ids: list[str], source_change_id: str | None
    ) -> list[str]:
        """Find open proposals touching the changed articles, excluding the source change."""
        affected: dict[str, None] = {}
        for article_id in article_ids:
            for proposal in self._proposals.open_touching(article_id):
                if proposal.change_id != source_change_id:
                    affected[proposal.change_id] = None
        return list(affected)

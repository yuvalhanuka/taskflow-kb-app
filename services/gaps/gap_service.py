"""Records knowledge gaps and tells listeners about new ones."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable

from services.gaps.gap_repository import GapRepository
from services.kb.kb_service import KbService
from src.schemas import Gap

logger = logging.getLogger(__name__)

GapListener = Callable[[Gap], None]


class UnknownArticleError(Exception):
    """Raised when a gap names an article that is not live."""


class GapService:
    """Entry point for reporting, finding and resolving gaps."""

    def __init__(self, repository: GapRepository, kb: KbService) -> None:
        """Create the service; `kb` is used to check the affected articles."""
        self._repository = repository
        self._kb = kb
        self._listeners: list[GapListener] = []

    def subscribe(self, listener: GapListener) -> None:
        """Call `listener(gap)` after each new gap is saved."""
        self._listeners.append(listener)

    def flag(self, description: str, article_ids: list[str]) -> Gap:
        """Save a new active gap and notify the listeners.

        Raises:
            UnknownArticleError: If an affected article is not live.
        """
        live = self._kb.latest_kb().articles
        unknown = [article_id for article_id in article_ids if article_id not in live]
        if unknown:
            raise UnknownArticleError(f"unknown article ids: {', '.join(unknown)}")
        gap = self._repository.add(description, list(dict.fromkeys(article_ids)))
        logger.warning("Knowledge gap %s flagged: %s", gap.gap_id, description)
        self._notify(gap)
        return gap

    def active_for(self, article_ids: Iterable[str]) -> list[Gap]:
        """List the active gaps that affect any of the given articles."""
        return self._repository.active_touching(article_ids)

    def list(self) -> list[Gap]:
        """List every gap, newest first."""
        return self._repository.list()

    def resolve(self, gap_id: str) -> Gap | None:
        """Mark a gap as resolved and return it, or None if it is unknown."""
        self._repository.resolve(gap_id)
        return self._repository.get(gap_id)

    def _notify(self, gap: Gap) -> None:
        """Call every listener, logging (never raising) their errors."""
        for listener in self._listeners:
            try:
                listener(gap)
            except Exception:
                logger.exception("Gap listener failed")

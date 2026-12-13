"""Tests for gaps: storing, finding, resolving, and starting the KB editor."""

import sys
from types import SimpleNamespace
from typing import Any

import pytest

from services.changes.change_repository import ChangeRepository
from services.changes.gap_change_service import GapChangeService
from services.gaps.gap_repository import GapRepository
from services.gaps.gap_service import GapService, UnknownArticleError
from services.shared.sqlite import SqliteDb
from src.schemas import ChangeSource, Gap, GapStatus
from tests.factories import FakeDispatcher

LIVE = {"kb-001": 1, "kb-002": 1}


@pytest.fixture
def gaps(connection: SqliteDb) -> GapService:
    kb: Any = SimpleNamespace(latest_kb=lambda: SimpleNamespace(articles=LIVE))
    return GapService(GapRepository(connection), kb)


def test_flagged_gaps_are_found_by_article_until_resolved(gaps: GapService) -> None:
    first = gaps.flag("30 or 60 days?", ["kb-001", "kb-002", "kb-001"])
    second = gaps.flag("Is there an API?", [])
    assert (first.gap_id, second.gap_id) == ("GAP-001", "GAP-002")
    assert first.article_ids == ["kb-001", "kb-002"]
    assert gaps.active_for(["kb-002", "kb-009"]) == [first]
    resolved = gaps.resolve("GAP-001")
    assert resolved is not None and resolved.status is GapStatus.RESOLVED
    assert gaps.active_for(["kb-002"]) == []
    assert [gap.gap_id for gap in gaps.list()] == ["GAP-002", "GAP-001"]
    assert gaps.resolve("GAP-404") is None


def test_unknown_article_is_refused_and_nothing_is_saved(gaps: GapService) -> None:
    with pytest.raises(UnknownArticleError, match="kb-404"):
        gaps.flag("q", ["kb-001", "kb-404"])
    assert gaps.list() == []


def test_a_gap_starts_one_editor_run(
    gaps: GapService, changes: ChangeRepository, dispatcher: FakeDispatcher
) -> None:
    gaps.subscribe(GapChangeService(changes, dispatcher).on_gap_flagged)
    gap = gaps.flag("30 or 60 days?", ["kb-001"])
    [change] = dispatcher.started
    assert (change.change_id, change.source) == (gap.gap_id, ChangeSource.GAP)
    assert "30 or 60 days?" in change.description and "kb-001" in change.description
    assert changes.get("GAP-001") == change


def test_listener_error_does_not_lose_the_gap(gaps: GapService) -> None:
    def broken(gap: Gap) -> None:
        raise RuntimeError("listener")

    gaps.subscribe(broken)
    assert gaps.flag("q", []).gap_id == "GAP-001"
    assert len(gaps.list()) == 1


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

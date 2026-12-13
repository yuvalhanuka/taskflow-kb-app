"""Tests for ConflictService."""

import sys

import pytest

from services.proposals.conflict_service import ConflictService
from services.proposals.proposal_repository import ProposalRepository
from src.schemas import ProposalStatus
from tests.factories import FakeDispatcher, make_proposal


def _conflict_of(proposals: ProposalRepository, change_id: str) -> bool:
    proposal = proposals.get(change_id)
    assert proposal is not None
    return proposal.conflict


def test_flags_only_open_touching_and_skips_source(
    proposals: ProposalRepository, dispatcher: FakeDispatcher
) -> None:
    proposals.save(make_proposal("CHG-1", "kb-001"))
    proposals.save(make_proposal("CHG-2", "kb-001", "kb-002"))
    proposals.save(make_proposal("CHG-3", "kb-001"))
    proposals.save(make_proposal("CHG-4", "kb-009"))
    proposals.set_status("CHG-3", ProposalStatus.APPROVED)
    service = ConflictService(proposals, dispatcher)

    service.on_articles_changed(["kb-001", "kb-002"], "CHG-1")

    assert _conflict_of(proposals, "CHG-1") is False
    assert _conflict_of(proposals, "CHG-2") is True
    assert _conflict_of(proposals, "CHG-3") is False
    assert _conflict_of(proposals, "CHG-4") is False
    assert dispatcher.notified == [("CHG-2", ["kb-001", "kb-002"])]


def test_no_source_change_flags_all_open(
    proposals: ProposalRepository, dispatcher: FakeDispatcher
) -> None:
    proposals.save(make_proposal("CHG-1", "kb-001"))
    ConflictService(proposals, dispatcher).on_articles_changed(["kb-001"], None)
    assert _conflict_of(proposals, "CHG-1") is True
    assert dispatcher.notified == [("CHG-1", ["kb-001"])]


def test_one_failing_proposal_does_not_block_the_others(
    proposals: ProposalRepository, dispatcher: FakeDispatcher, monkeypatch: pytest.MonkeyPatch
) -> None:
    proposals.save(make_proposal("CHG-1", "kb-001"))
    proposals.save(make_proposal("CHG-2", "kb-001"))
    notify = dispatcher.notify_article_changed

    def fail_for_second(change_id: str, article_ids: list[str]) -> None:
        if change_id == "CHG-2":
            raise RuntimeError("boom")
        notify(change_id, article_ids)

    monkeypatch.setattr(dispatcher, "notify_article_changed", fail_for_second)
    ConflictService(proposals, dispatcher).on_articles_changed(["kb-001"], None)
    assert _conflict_of(proposals, "CHG-1") is True
    assert _conflict_of(proposals, "CHG-2") is True
    assert dispatcher.notified == [("CHG-1", ["kb-001"])]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

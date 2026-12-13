"""Tests for ProposalRepository."""

import sys
import threading

import pytest

from services.changes.change_repository import ChangeRepository
from services.proposals.proposal_repository import ProposalRepository
from src.schemas import ProposalStatus
from tests.factories import make_article, make_change, make_proposal


def test_save_get_round_trip_with_nested_article(proposals: ProposalRepository) -> None:
    proposals.save(make_proposal("CHG-1", "kb-001", "kb-002"))
    loaded = proposals.get("CHG-1")
    assert loaded is not None
    assert loaded.items == make_proposal("CHG-1", "kb-001", "kb-002").items
    assert loaded.updated_at
    assert proposals.exists("CHG-1")
    assert not proposals.exists("CHG-2")
    assert proposals.get("CHG-2") is None


def test_save_resets_status_and_conflict(proposals: ProposalRepository) -> None:
    proposals.save(make_proposal("CHG-1", "kb-001"))
    proposals.set_status("CHG-1", ProposalStatus.REJECTED)
    proposals.set_conflict("CHG-1", True)
    saved = proposals.get("CHG-1")
    assert saved is not None
    assert saved.status == ProposalStatus.REJECTED
    assert saved.conflict is True
    proposals.save(make_proposal("CHG-1", "kb-001"))
    resaved = proposals.get("CHG-1")
    assert resaved is not None
    assert resaved.status == ProposalStatus.OPEN
    assert resaved.conflict is False


def test_list_filters_by_status(proposals: ProposalRepository) -> None:
    proposals.save(make_proposal("CHG-1", "kb-001"))
    proposals.save(make_proposal("CHG-2", "kb-002"))
    proposals.set_status("CHG-2", ProposalStatus.APPROVED)
    assert len(proposals.list()) == 2
    assert [p.change_id for p in proposals.list(ProposalStatus.OPEN)] == ["CHG-1"]


def test_open_touching(proposals: ProposalRepository) -> None:
    proposals.save(make_proposal("CHG-1", "kb-001", "kb-002"))
    proposals.save(make_proposal("CHG-2", "kb-003"))
    proposals.save(make_proposal("CHG-3", "kb-001"))
    proposals.set_status("CHG-3", ProposalStatus.REJECTED)
    touching = proposals.open_touching("kb-001")
    assert [p.change_id for p in touching] == ["CHG-1"]
    assert proposals.open_touching("kb-999") == []


def test_update_item_article(proposals: ProposalRepository) -> None:
    proposals.save(make_proposal("CHG-1", "kb-001", "kb-002"))
    edited = make_article("kb-002", body="edited").model_copy(update={"title": "New title"})
    result = proposals.update_item_article("CHG-1", "kb-002", edited)
    assert result.items[1].new_article == edited
    stored = proposals.get("CHG-1")
    assert stored is not None
    assert stored.items[1].new_article == edited
    assert stored.items[1].article_title == "New title"
    assert stored.items[0].new_article == make_article("kb-001")


def test_update_item_article_unknown_raises(proposals: ProposalRepository) -> None:
    proposals.save(make_proposal("CHG-1", "kb-001"))
    with pytest.raises(KeyError):
        proposals.update_item_article("CHG-1", "kb-009", make_article("kb-009"))
    with pytest.raises(KeyError):
        proposals.update_item_article("nope", "kb-001", make_article("kb-001"))


def test_concurrent_writes_through_shared_db_do_not_corrupt(
    proposals: ProposalRepository, changes: ChangeRepository
) -> None:
    errors: list[Exception] = []

    def write(prefix: str) -> None:
        try:
            for index in range(40):
                proposals.save(make_proposal(f"{prefix}-{index}", "kb-001"))
                changes.upsert(make_change(f"{prefix}-{index}"))
                proposals.list()
        except Exception as error:
            errors.append(error)

    workers = [threading.Thread(target=write, args=(name,)) for name in ("A", "B")]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    assert errors == []
    assert len(proposals.list()) == 80
    assert len(changes.list()) == 80
    assert proposals.get("A-39") is not None


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

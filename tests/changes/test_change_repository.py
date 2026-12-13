"""Tests for ChangeRepository."""

import sys

import pytest

from services.changes.change_repository import ChangeRepository
from src.schemas import ChangeSource
from tests.factories import make_change


def test_upsert_get_round_trip(changes: ChangeRepository) -> None:
    changes.upsert(make_change("CHG-001"))
    assert changes.get("CHG-001") == make_change("CHG-001")
    assert changes.get("missing") is None


def test_upsert_updates_existing(changes: ChangeRepository) -> None:
    changes.upsert(make_change("CHG-001"))
    updated = make_change("CHG-001").model_copy(update={"title": "new"})
    changes.upsert(updated)
    assert len(changes.list()) == 1
    assert changes.get("CHG-001") == updated


def test_list_newest_first(changes: ChangeRepository) -> None:
    changes.upsert(make_change("CHG-001", "2026-11-01"))
    changes.upsert(make_change("CHG-002", "2026-11-20"))
    assert [c.change_id for c in changes.list()] == ["CHG-002", "CHG-001"]


def test_next_manual_id_sequence(changes: ChangeRepository) -> None:
    assert changes.next_manual_id() == "MAN-001"
    manual = make_change("MAN-001").model_copy(update={"source": ChangeSource.MANUAL})
    changes.upsert(manual)
    changes.upsert(make_change("CHG-009"))
    assert changes.next_manual_id() == "MAN-002"
    changes.upsert(make_change("MAN-010"))
    assert changes.next_manual_id() == "MAN-011"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

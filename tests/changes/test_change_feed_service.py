"""Tests for ChangeFeedService and load_changelog_csv."""

import sys
from pathlib import Path

import httpx
import pytest

from services.changes.change_feed_service import ChangeFeedService, load_changelog_csv
from services.changes.change_repository import ChangeRepository
from src.schemas import ChangeSource
from tests.factories import FakeDispatcher

SEED_CSV = Path(__file__).resolve().parents[2] / "data/seed/taskflow-product-changes.csv"


def _client(rows: list[dict[str, str]]) -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=rows))
    )


def _service(
    rows: list[dict[str, str]],
    changes: ChangeRepository,
    dispatcher: FakeDispatcher,
) -> ChangeFeedService:
    return ChangeFeedService("http://feed/mock/changelog", changes, dispatcher, _client(rows))


def test_load_changelog_csv_seed_shape() -> None:
    rows = load_changelog_csv(SEED_CSV)
    assert rows
    assert set(rows[0]) == {
        "change_id",
        "published_at",
        "title",
        "change_type",
        "plans_affected",
        "description",
    }


def test_poll_dispatches_seed_rows_and_splits_plans(
    changes: ChangeRepository, dispatcher: FakeDispatcher
) -> None:
    rows = load_changelog_csv(SEED_CSV)
    ids = _service(rows, changes, dispatcher).poll()
    assert ids == [row["change_id"] for row in rows]
    first = dispatcher.started[0]
    assert first.source == ChangeSource.AUTO
    assert first.plans_affected == ["Standard", "Pro"]
    assert changes.get(first.change_id) == first


def test_poll_skips_already_stored_changes(
    changes: ChangeRepository, dispatcher: FakeDispatcher
) -> None:
    rows = load_changelog_csv(SEED_CSV)
    service = _service(rows, changes, dispatcher)
    service.poll()
    assert service.poll() == []
    assert len(dispatcher.started) == len(rows)


def test_poll_ignores_duplicate_rows_in_one_response(
    changes: ChangeRepository, dispatcher: FakeDispatcher
) -> None:
    row = {"change_id": "CHG-X", "description": "d", "plans_affected": ""}
    ids = _service([row, row], changes, dispatcher).poll()
    assert ids == ["CHG-X"]
    assert dispatcher.started[0].plans_affected == []


def test_poll_skips_broken_rows(
    changes: ChangeRepository, dispatcher: FakeDispatcher, caplog: pytest.LogCaptureFixture
) -> None:
    good = {"change_id": "CHG-X", "description": "d", "plans_affected": ""}
    broken = [{"title": "no id"}, good | {"change_id": ""}, good | {"plans_affected": None}]
    assert _service([*broken, good], changes, dispatcher).poll() == ["CHG-X"]
    assert caplog.text.count("Skipped a changelog row that failed") == 3


def test_poll_raises_on_http_error(changes: ChangeRepository, dispatcher: FakeDispatcher) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(500))
    service = ChangeFeedService(
        "http://feed", changes, dispatcher, httpx.Client(transport=transport)
    )
    with pytest.raises(httpx.HTTPStatusError):
        service.poll()
    assert dispatcher.started == []


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

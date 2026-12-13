"""Tests for proposal review endpoints."""

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.dependencies import Container
from src.schemas import KbVersion, ProposalStatus

EDIT = {"title": "T", "category": "C", "tags": [], "body": "edited"}


def test_list_and_get_include_change(client: TestClient) -> None:
    listed = client.get("/proposals", params={"status": "open"}).json()
    assert listed[0]["change"]["change_id"] == "CHG-001"
    assert client.get("/proposals/CHG-001").json()["proposal"]["status"] == "open"
    assert client.get("/proposals", params={"status": "approved"}).json() == []


def test_list_excludes_changes_without_proposal(client: TestClient, container: Container) -> None:
    client.post("/changes")
    assert "MAN-001" in container.changes.saved
    listed = client.get("/proposals").json()
    assert [view["proposal"]["change_id"] for view in listed] == ["CHG-001"]
    assert client.get("/proposals/MAN-001").status_code == 404


def test_get_unknown_404(client: TestClient) -> None:
    assert client.get("/proposals/X").status_code == 404


def test_approve_happy_path(client: TestClient, container: Container) -> None:
    response = client.post("/proposals/CHG-001/approve")
    assert response.status_code == 200
    assert response.json()["kb_version"] == 5
    assert container.kb.applied[0][1] == "CHG-001"
    assert container.proposals.get("CHG-001").status == ProposalStatus.APPROVED
    assert container.runner.calls == [("accepted", "CHG-001")]


def test_approve_conflict_is_409(client: TestClient, container: Container) -> None:
    container.proposals.items["CHG-001"].conflict = True
    assert client.post("/proposals/CHG-001/approve").status_code == 409
    assert container.kb.applied == []


def test_approve_not_open_is_409(client: TestClient, container: Container) -> None:
    container.proposals.set_status("CHG-001", ProposalStatus.REJECTED)
    assert client.post("/proposals/CHG-001/approve").status_code == 409


def test_approve_apply_error_is_500_and_stays_open(
    client: TestClient, container: Container
) -> None:
    container.kb.error = sys.modules["services.kb.kb_service"].KbApplyError("disk full")
    response = client.post("/proposals/CHG-001/approve")
    assert response.status_code == 500
    assert "disk full" in response.json()["detail"]
    assert container.proposals.get("CHG-001").status == ProposalStatus.OPEN


def test_reject_notifies_runner(client: TestClient, container: Container) -> None:
    response = client.post("/proposals/CHG-001/reject", json={"reason": "too long"})
    assert response.json()["status"] == "rejected"
    assert container.runner.calls == [("rejected", "CHG-001", "too long")]


def test_reject_without_reason_and_conflict_blocked(
    client: TestClient, container: Container
) -> None:
    container.proposals.items["CHG-001"].conflict = True
    assert client.post("/proposals/CHG-001/reject", json={}).status_code == 409


def test_item_edit_notifies_runner(client: TestClient, container: Container) -> None:
    response = client.put("/proposals/CHG-001/items/kb-001", json=EDIT)
    assert response.json()["items"][0]["new_article"]["body"] == "edited"
    (event, change_id, before, after), *others = container.runner.calls
    assert (event, change_id, others) == ("manual_edit", "CHG-001", [])
    assert (before.body, after.body) == ("new body", "edited")
    assert after.title == EDIT["title"]


def test_item_edit_unknown_item_404(client: TestClient) -> None:
    assert client.put("/proposals/CHG-001/items/kb-999", json=EDIT).status_code == 404


def test_two_approvals_at_once_publish_once(
    client: TestClient, container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    apply = container.kb.apply

    def slow_apply(*args: Any) -> KbVersion:
        time.sleep(0.2)
        return apply(*args)

    monkeypatch.setattr(container.kb, "apply", slow_apply)
    with ThreadPoolExecutor() as pool:
        requests = [pool.submit(client.post, "/proposals/CHG-001/approve") for _ in range(2)]
    assert sorted(request.result().status_code for request in requests) == [200, 409]
    assert len(container.kb.applied) == 1


if __name__ == "__main__":
    sys.exit(pytest.main([str(Path(__file__)), "-q"]))

"""Tests for the gap endpoints."""

import sys

import pytest
from fastapi.testclient import TestClient


def test_gaps_show_their_proposal_and_can_be_resolved(client: TestClient) -> None:
    [view] = client.get("/gaps").json()
    assert view["gap"]["gap_id"] == "CHG-001" and view["proposal_status"] == "open"
    assert [g["gap_id"] for g in client.get("/articles/kb-001/gaps").json()] == ["CHG-001"]
    resolved = client.post("/gaps/CHG-001/resolve").json()
    assert resolved["gap"]["status"] == "resolved" and resolved["proposal_status"] == "open"
    assert client.get("/articles/kb-001/gaps").json() == []
    assert client.post("/gaps/GAP-404/resolve").status_code == 404


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

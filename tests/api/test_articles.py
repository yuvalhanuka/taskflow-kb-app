"""Tests for article and KB endpoints."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.dependencies import Container

EDIT = {"title": "New", "category": "C2", "tags": ["x"], "body": "fresh"}


def test_list_all(client: TestClient) -> None:
    assert [a["id"] for a in client.get("/articles").json()] == ["kb-001", "kb-002"]


def test_search_keeps_result_order_and_skips_missing(client: TestClient) -> None:
    response = client.get("/articles", params={"q": "reset"})
    assert [a["id"] for a in response.json()] == ["kb-002", "kb-001"]


def test_get_article_and_404(client: TestClient) -> None:
    assert client.get("/articles/kb-001").json()["id"] == "kb-001"
    assert client.get("/articles/nope").status_code == 404


def test_versions_and_kb_version(client: TestClient) -> None:
    assert client.get("/articles/kb-001/versions").json()[0]["source"] == "seed"
    assert client.get("/kb/version").json()["kb_version"] == 4


def test_open_proposals_for_article(client: TestClient) -> None:
    body = client.get("/articles/kb-001/proposals").json()
    assert [p["change_id"] for p in body] == ["CHG-001"]


def test_save_applies_update_with_latest_root(client: TestClient, container: Container) -> None:
    response = client.put("/articles/kb-001", json=EDIT)
    assert response.status_code == 200
    ((changes, source),) = container.kb.applied
    assert source is None
    assert changes[0].root_version == 3
    assert changes[0].change_type == "update"
    assert changes[0].new_article.body == "fresh"
    assert changes[0].new_article.url == "https://help/kb-001"


def test_save_unknown_article_404(client: TestClient) -> None:
    assert client.put("/articles/nope", json=EDIT).status_code == 404


def test_save_failure_is_500(client: TestClient, container: Container) -> None:
    container.kb.error = sys.modules["services.kb.kb_service"].KbApplyError("boom")
    assert client.put("/articles/kb-001", json=EDIT).status_code == 500


def test_save_unchanged_edit_is_noop(client: TestClient, container: Container) -> None:
    same = {"title": "Title", "category": "Cat", "tags": ["a"], "body": "old body"}
    response = client.put("/articles/kb-001", json=same)
    assert response.status_code == 200
    assert response.json()["kb_version"] == 4
    assert container.kb.applied == []


if __name__ == "__main__":
    sys.exit(pytest.main([str(Path(__file__)), "-q"]))

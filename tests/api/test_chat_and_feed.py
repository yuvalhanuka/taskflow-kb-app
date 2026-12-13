"""Tests for manual changes, threads, feed and mock endpoints."""

import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from api.app import UNEXPECTED_ERROR
from api.dependencies import Container
from api.schemas import MAX_TEXT_CHARS
from services.chat.thread_repository import RunStatus, ThreadKind
from src.schemas import ChangeSource, Trigger


def test_manual_change_is_stored_empty_and_started_without_waiting(
    client: TestClient, container: Container
) -> None:
    response = client.post("/changes")
    assert response.json() == {"change_id": "MAN-001"}
    saved = container.changes.saved["MAN-001"]
    assert saved.source == ChangeSource.MANUAL
    assert (saved.title, saved.change_type, saved.description) == ("", "", "")
    assert saved.plans_affected == []
    assert saved.published_at == datetime.now(UTC).date().isoformat()
    assert container.threads.ensured == [("MAN-001", ThreadKind.EDITOR, "MAN-001")]
    assert container.runner.calls == [("start_change", saved)]


def test_list_threads_by_kind(client: TestClient, container: Container) -> None:
    body = client.get("/threads", params={"kind": "editor"}).json()
    assert body[0]["thread_id"] == "CHG-001"
    assert container.threads.listed_kinds == ["editor"]
    assert client.get("/threads", params={"kind": "bogus"}).status_code == 422


def test_thread_messages(client: TestClient) -> None:
    response = client.get("/threads/CHG-001/messages", params={"kind": "editor"})
    assert response.json()[0] == {"id": "m1", "role": "user", "content": "hi"}


def test_mark_read_returns_204(client: TestClient, container: Container) -> None:
    response = client.post("/threads/CHG-001/read")
    assert response.status_code == 204
    assert container.threads.read == ["CHG-001"]


def test_post_change_message_uses_manual_trigger(client: TestClient, container: Container) -> None:
    response = client.post("/threads/CHG-001/messages", json={"content": "hi", "kind": "editor"})
    assert response.json() == {"reply": "how can I help?"}
    assert container.runner.calls == [("message_editor", "CHG-001", "hi", Trigger.MANUAL)]


def test_post_ask_message(client: TestClient, container: Container) -> None:
    response = client.post("/threads/s1/messages", json={"content": "q?", "kind": "assistant"})
    assert response.json() == {"reply": "answer"}
    assert container.runner.calls == [("ask", "s1", "q?")]


def test_too_long_texts_are_refused(client: TestClient, container: Container) -> None:
    message = {"content": "x" * (MAX_TEXT_CHARS + 1), "kind": "assistant"}
    assert client.post("/threads/s1/messages", json=message).status_code == 422
    reason = {"reason": "x" * (MAX_TEXT_CHARS + 1)}
    assert client.post("/proposals/CHG-001/reject", json=reason).status_code == 422
    assert container.runner.calls == []


def test_feed_poll(client: TestClient) -> None:
    assert client.post("/feed/poll").json() == ["CHG-009"]


def test_mock_changelog(client: TestClient) -> None:
    response = client.get("/mock/changelog")
    assert response.status_code == 200
    assert response.json()[0]["change_id"] == "CHG-001"


def test_retry_only_runs_for_a_failed_thread(client: TestClient, container: Container) -> None:
    assert client.post("/threads/unknown/retry").status_code == 404
    assert client.post("/threads/CHG-001/retry").status_code == 409
    assert container.runner.calls == []
    container.threads.run_status = RunStatus.FAILED
    assert client.post("/threads/CHG-001/retry").status_code == 202
    assert container.runner.calls == [("retry", "CHG-001")]


def test_rating_a_reply_is_logged_on_one_line(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO")
    body = {"kind": "assistant", "rating": "down"}
    assert client.post("/threads/s1/messages/m2/feedback", json=body).status_code == 204
    line = next(m for m in caplog.messages if m.startswith("Message feedback"))
    assert "rating=down kind=assistant thread=s1 message=m2" in line and "\n" not in line


def test_only_agent_replies_can_be_rated(client: TestClient) -> None:
    body = {"kind": "assistant", "rating": "up"}
    assert client.post("/threads/s1/messages/m1/feedback", json=body).status_code == 404
    bogus = body | {"rating": "meh"}
    assert client.post("/threads/s1/messages/m2/feedback", json=bogus).status_code == 422


def test_feed_poll_reports_an_unreachable_changelog(
    client: TestClient, container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> list[str]:
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(container.feed, "poll", fail)
    response = client.post("/feed/poll")
    assert response.status_code == 502
    assert response.json() == {"detail": "Couldn’t read the changelog."}


def test_unexpected_errors_return_a_readable_message(
    client: TestClient, container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(session_id: str, message: str) -> str:
        raise RuntimeError("secret details")

    monkeypatch.setattr(container.runner, "ask", fail)
    quiet = TestClient(client.app, raise_server_exceptions=False)
    response = quiet.post("/threads/s1/messages", json={"content": "q?", "kind": "assistant"})
    assert response.status_code == 500
    assert response.json() == {"detail": UNEXPECTED_ERROR}


if __name__ == "__main__":
    sys.exit(pytest.main([str(Path(__file__)), "-q"]))

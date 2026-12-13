"""Tests for the preference endpoints."""

import sys

import pytest
from fastapi.testclient import TestClient

EDITOR = "/preferences/kb_editor"
ASSISTANT = "/preferences/support_assistant"


def test_preferences_can_be_added_edited_and_deleted(client: TestClient) -> None:
    assert client.get(EDITOR).json() == []
    assert client.post(EDITOR, json={"preference": " use short titles "}).status_code == 204
    [saved] = client.get(EDITOR).json()
    assert saved["preference"] == "use short titles" and saved["created_at"]
    path = f"{EDITOR}/{saved['id']}"
    assert client.put(path, json={"preference": "use long titles"}).status_code == 204
    assert client.get(EDITOR).json() == [saved | {"preference": "use long titles"}]
    assert client.delete(path).status_code == 204
    assert client.get(EDITOR).json() == []


def test_one_agent_cannot_change_the_preferences_of_another(client: TestClient) -> None:
    client.post(EDITOR, json={"preference": "use short titles"})
    [saved] = client.get(EDITOR).json()
    assert client.get(ASSISTANT).json() == []
    path = f"{ASSISTANT}/{saved['id']}"
    assert client.put(path, json={"preference": "x"}).status_code == 404
    assert client.delete(path).status_code == 404
    assert client.get(EDITOR).json() == [saved]


@pytest.mark.parametrize("text", ["", "   ", "x" * 4001])
def test_empty_and_too_long_preferences_are_refused(client: TestClient, text: str) -> None:
    assert client.post(EDITOR, json={"preference": text}).status_code == 422


def test_unknown_agent_is_refused(client: TestClient) -> None:
    assert client.get("/preferences/other").status_code == 422


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

"""Tests of the error guard around every agent tool."""

import sqlite3
import sys

import httpx
import openai
import pytest

from src.general_utils.guard import (
    PERMANENT_HINT,
    REFUSED_HINT,
    TEMPORARY_HINT,
    guard_tool,
)

REQUEST = httpx.Request("POST", "https://model")


def _run(error: Exception) -> str:
    def action() -> str:
        raise error

    return guard_tool("kb_query", action, (KeyError,))


def _model_timeout() -> Exception:
    """Return the error the real OpenAI client raises when the network times out."""

    def time_out(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    http = httpx.Client(transport=httpx.MockTransport(time_out))
    client = openai.OpenAI(api_key="test", max_retries=0, http_client=http)
    with pytest.raises(openai.APITimeoutError) as raised:
        client.embeddings.create(model="m", input="text")
    return raised.value


def test_a_successful_result_is_returned_as_is() -> None:
    assert guard_tool("kb_query", lambda: "found") == "found"


@pytest.mark.parametrize(
    "error",
    [
        TimeoutError("slow"),
        sqlite3.OperationalError("database is locked"),
        _model_timeout(),
        openai.RateLimitError("busy", response=httpx.Response(429, request=REQUEST), body=None),
    ],
)
def test_temporary_failures_suggest_a_retry(error: Exception) -> None:
    result = _run(error)
    assert result.startswith("kb_query failed: ")
    assert result.endswith(TEMPORARY_HINT)


@pytest.mark.parametrize(
    "error",
    [
        ValueError("bug"),
        openai.AuthenticationError("key", response=httpx.Response(401, request=REQUEST), body=None),
    ],
)
def test_permanent_failures_advise_against_a_retry(error: Exception) -> None:
    assert _run(error).endswith(PERMANENT_HINT)


def test_refusals_ask_for_a_changed_request() -> None:
    assert _run(KeyError("unknown id")).endswith(REFUSED_HINT)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

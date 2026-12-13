"""Tests of the shared middleware and the checkpointer factory."""

import asyncio
import logging
import sys
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage

from src.general_utils.middleware import (
    ExtraSystemPromptMiddleware,
    SafeSummarizationMiddleware,
    build_summarization_middleware,
    log_token_usage,
)


def test_token_usage_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    usage = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
    state = {"messages": [AIMessage(content="hi", usage_metadata=usage)]}
    with caplog.at_level(logging.INFO, logger="src.general_utils.middleware"):
        log_token_usage.after_model(state, None)  # type: ignore[arg-type]
    assert "input=10 output=5 total=15" in caplog.text


def test_token_usage_without_metadata_logs_nothing(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="src.general_utils.middleware"):
        log_token_usage.after_model({"messages": [AIMessage(content="hi")]}, None)  # type: ignore[arg-type]
    assert caplog.text == ""


def test_empty_extra_prompt_leaves_request_untouched() -> None:
    middleware = ExtraSystemPromptMiddleware(lambda: "  ")
    request = type("Request", (), {"messages": [HumanMessage(content="x")]})()
    assert middleware._with_extra_prompt(request) is request  # type: ignore[arg-type]


def test_summarization_uses_configured_trigger_and_utility_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.general_utils import middleware
    from src.schemas.config import config

    requested: list[str] = []

    def fake_builder(name: str) -> FakeListChatModel:
        requested.append(name)
        return FakeListChatModel(responses=[])

    monkeypatch.setattr(middleware, "build_chat_model", fake_builder)
    built = build_summarization_middleware()
    assert requested == [config.models.utility]
    assert built.trigger == ("tokens", config.agents.summarization_trigger_tokens)


def test_reasoning_tokens_are_logged(caplog: pytest.LogCaptureFixture) -> None:
    usage = {
        "input_tokens": 10,
        "output_tokens": 5,
        "total_tokens": 15,
        "output_token_details": {"reasoning": 3},
    }
    state = {"messages": [AIMessage(content="hi", usage_metadata=usage)]}  # type: ignore[arg-type]
    with caplog.at_level(logging.INFO, logger="src.general_utils.middleware"):
        log_token_usage.after_model(state, None)  # type: ignore[arg-type]
    assert "reasoning=3" in caplog.text


def test_a_failing_extra_prompt_is_skipped() -> None:
    def fail() -> str:
        raise RuntimeError("database is locked")

    request = type("Request", (), {"messages": [HumanMessage(content="x")]})()
    assert ExtraSystemPromptMiddleware(fail)._with_extra_prompt(request) is request  # type: ignore[arg-type]


def test_a_failing_summary_keeps_the_full_history() -> None:
    class BrokenModel(FakeListChatModel):
        def _call(self, *args: Any, **kwargs: Any) -> str:
            raise RuntimeError("model is down")

    middleware = SafeSummarizationMiddleware(
        BrokenModel(responses=[]), trigger=("messages", 2), keep=("messages", 1)
    )
    state = {"messages": [HumanMessage("a"), AIMessage("b"), HumanMessage("c")]}
    assert middleware.before_model(state, None) is None
    assert asyncio.run(middleware.abefore_model(state, None)) is None


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

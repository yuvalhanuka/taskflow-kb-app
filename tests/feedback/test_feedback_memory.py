"""Tests for FeedbackMemory."""

import sys

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from services.feedback.feedback_memory import FeedbackMemory
from services.shared.sqlite import SqliteDb


class RecordingModel(FakeListChatModel):
    """Fake model that counts invocations."""

    calls: int = 0

    def _call(self, *args: object, **kwargs: object) -> str:
        self.calls += 1
        return super()._call(*args, **kwargs)  # type: ignore[arg-type]


class BrokenModel(FakeListChatModel):
    """Fake model that always fails."""

    def _call(self, *args: object, **kwargs: object) -> str:
        raise RuntimeError("model down")


def test_each_agent_reads_only_its_own_preferences(connection: SqliteDb) -> None:
    model = RecordingModel(responses=["- summary"])
    editor = FeedbackMemory(connection, "kb_editor", model, 1000)
    assistant = FeedbackMemory(connection, "support_assistant", model, 1000)
    assert editor.read() == ""
    editor.add("keep it short")
    editor.add(" use bullet lists ")
    assistant.add("be formal")
    assert editor.read() == "- keep it short\n- use bullet lists\n"
    assert assistant.read() == "- be formal\n"
    assert model.calls == 0


def test_summary_replaces_the_rows_of_one_agent(connection: SqliteDb) -> None:
    other = FeedbackMemory(connection, "support_assistant", FakeListChatModel(responses=["x"]), 999)
    other.add("be formal")
    model = RecordingModel(responses=["- concise\n\n- use lists"])
    memory = FeedbackMemory(connection, "kb_editor", model, 5)
    memory.add("a fairly long preference sentence that exceeds the tiny token threshold")
    assert model.calls == 1
    assert memory.read() == "- concise\n- use lists\n"
    assert other.read() == "- be formal\n"


def test_edited_and_deleted_preferences_change_what_the_agent_reads(connection: SqliteDb) -> None:
    memory = FeedbackMemory(connection, "kb_editor", FakeListChatModel(responses=["x"]), 999)
    memory.add("keep it short")
    memory.add("use lists")
    first, second = memory.entries()
    assert memory.update(first.id, "keep it long") and memory.delete(second.id)
    assert memory.read() == "- keep it long\n"
    assert not memory.update(second.id, "x") and not memory.delete(second.id)


def test_ids_from_before_a_summary_are_not_reused(connection: SqliteDb) -> None:
    memory = FeedbackMemory(connection, "kb_editor", FakeListChatModel(responses=["- new"]), 3)
    memory.add("short")
    [old] = memory.entries()
    memory.add("a longer preference that goes above the threshold")
    assert not memory.delete(old.id)
    assert memory.read() == "- new\n"


@pytest.mark.parametrize(
    "model", [FakeListChatModel(responses=["   "]), BrokenModel(responses=["x"])]
)
def test_failed_summary_keeps_the_preferences(
    connection: SqliteDb, model: FakeListChatModel
) -> None:
    memory = FeedbackMemory(connection, "kb_editor", model, 1)
    memory.add("some long preference text here")
    assert memory.read() == "- some long preference text here\n"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

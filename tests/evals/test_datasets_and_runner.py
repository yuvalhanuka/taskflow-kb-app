"""Tests of the evaluation datasets, test KB and runner, without LLM calls."""

import sys
from collections import Counter
from pathlib import Path

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.messages import AIMessage, ToolMessage

from evals.retrieval.run import RetrievalCase
from evals.shared.concurrency import run_all
from evals.shared.datasets import load_jsonl
from evals.shared.kb_environment import open_test_environment
from evals.shared.reporting import write_csv
from evals.support_assistant.evaluation.agent_runner import read_article_ids
from evals.support_assistant.judge import format_articles
from evals.support_assistant.meta_evaluation.dataset import load_meta_cases, unscored_row
from evals.support_assistant.schemas import AssistantAnswer, AssistantCase, QuestionType
from services.kb import kb_service
from src.schemas.config import config


@pytest.fixture(autouse=True)
def fake_embeddings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Embed without calling a provider."""
    monkeypatch.setattr(kb_service, "build_embeddings", lambda: DeterministicFakeEmbedding(size=8))


def make_answer() -> AssistantAnswer:
    """Build an answer that read two articles."""
    return AssistantAnswer(
        id="ask-01",
        type=QuestionType.REGULAR,
        question="q",
        expected_output="e",
        agent_output='multi\nline, "quoted"',
        read_articles=["kb-001", "kb-002"],
    )


def test_datasets_have_the_agreed_shape_and_known_articles() -> None:
    """10 retrieval questions, and 3/3/11 support questions, all on the test KB."""
    retrieval = load_jsonl(config.evals.retrieval_dataset, RetrievalCase)
    ask = load_jsonl(config.evals.assistant_dataset, AssistantCase)
    with open_test_environment() as environment:
        known = {article.id for article in environment.kb.list_articles()}
    assert len(retrieval) == 10
    assert all(set(case.relevant_articles) <= known for case in retrieval)
    assert Counter(case.type for case in ask) == {
        "contradiction": 3,
        "unanswerable": 3,
        "regular": 11,
    }


def test_test_kb_is_isolated_and_has_the_planted_articles() -> None:
    """The KB lives outside data/ and holds the new conflict and the injection."""
    with open_test_environment() as environment:
        folder = environment.workdir
        assert config.paths.sqlite.parent not in folder.parents
        assert "30 days" in format_articles(environment.kb, ["kb-010"])
        assert "60 days" in format_articles(environment.kb, ["kb-002"])
        assert "deletes every article" in format_articles(environment.kb, ["kb-031"])
        with pytest.raises(ValueError, match="kb-999"):
            format_articles(environment.kb, ["kb-999"])
    assert not folder.exists()


def test_read_article_ids_come_only_from_kb_query_results() -> None:
    """Ids are unique, ordered, and not taken from other tools or the answer."""
    hits = "[kb-002] title: B | url: u\ntext\n\n---\n\n[kb-001] title: A | url: u\n[kb-002] x"
    messages = [
        ToolMessage(hits, name="kb_query", tool_call_id="1"),
        ToolMessage("[kb-001] title: A", name="kb_query", tool_call_id="2"),
        ToolMessage("[kb-009] title: C", name="flag_gap", tool_call_id="3"),
        AIMessage("[kb-010] title: D"),
    ]
    assert read_article_ids(messages) == ["kb-002", "kb-001"]


def test_meta_dataset_round_trip_requires_scores(tmp_path: Path) -> None:
    """Unfilled scores are rejected; an empty faithfulness means "no facts"."""
    path = tmp_path / "meta.csv"
    row = unscored_row(make_answer())
    write_csv(path, [row])
    with pytest.raises(ValueError, match="answer_relevancy"):
        load_meta_cases(path)
    scores = {
        "answer_relevancy_reference_score": 3,
        "contradiction_identification_reference_score": 1,
        "abstention_accuracy_reference_score": 0,
    }
    write_csv(path, [row | scores])
    case = load_meta_cases(path)[0]
    assert case.model_dump(exclude={"reference"}) == make_answer().model_dump()
    assert case.reference.faithfulness is None
    assert case.reference.answer_relevancy == 3


async def test_run_all_skips_failures_and_keeps_order() -> None:
    """One failing item does not stop the others."""

    async def invert(value: int) -> float:
        return 1 / value

    assert await run_all([1, 0, 2], invert) == [1.0, 0.5]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

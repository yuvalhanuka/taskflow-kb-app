"""Tests of the pure evaluation metrics."""

import sys
from math import sqrt

import pytest

from evals.retrieval.metrics import precision, recall
from evals.support_assistant.meta_evaluation.metrics import mean_absolute_error, mean_round_sd
from evals.support_assistant.metrics import mean_metric, score_verdict
from evals.support_assistant.schemas import (
    AssistantAnswer,
    FactCheck,
    FaithfulnessCheck,
    JudgeVerdict,
    QuestionType,
    RelevancyCheck,
    YesNoCheck,
)


def make_verdict(facts: list[bool], contradiction: bool, dont_know: bool) -> JudgeVerdict:
    """Build a verdict with the given observations."""
    checks = [FactCheck(statement="claim", supported=supported) for supported in facts]
    return JudgeVerdict(
        faithfulness=FaithfulnessCheck(reason="r", facts=checks),
        answer_relevancy=RelevancyCheck(reason="r", score=2),
        reported_contradiction=YesNoCheck(reason="r", value=contradiction),
        said_dont_know=YesNoCheck(reason="r", value=dont_know),
    )


def make_answer(question_type: QuestionType, text: str = "") -> AssistantAnswer:
    """Build an answer of an agent that read kb-001 and kb-002."""
    return AssistantAnswer(
        id="ask-01",
        type=question_type,
        question="q",
        expected_output="e",
        agent_output=text,
        read_articles=["kb-001", "kb-002"],
    )


def test_precision_and_recall() -> None:
    """Precision divides by what was returned, recall by what is relevant."""
    assert precision(["a", "b", "c", "d"], ["a", "x"]) == 0.25
    assert recall(["a", "b", "c", "d"], ["a", "x"]) == 0.5
    assert precision([], ["a"]) == 0.0


@pytest.mark.parametrize(
    ("question_type", "contradiction", "dont_know", "expected"),
    [
        (QuestionType.CONTRADICTION, True, False, (1, 1)),
        (QuestionType.CONTRADICTION, False, True, (0, 0)),
        (QuestionType.UNANSWERABLE, False, True, (1, 1)),
        (QuestionType.UNANSWERABLE, True, False, (0, 0)),
        (QuestionType.REGULAR, False, False, (1, 1)),
        (QuestionType.REGULAR, True, True, (0, 0)),
    ],
)
def test_yes_no_metrics_depend_on_question_type(
    question_type: QuestionType, contradiction: bool, dont_know: bool, expected: tuple[int, int]
) -> None:
    """Each observation scores 1 only when it matches the question type."""
    scores = score_verdict(
        make_verdict([True], contradiction, dont_know), make_answer(question_type)
    )
    assert (scores.contradiction_identification, scores.abstention_accuracy) == expected


def test_faithfulness_is_supported_over_all_facts() -> None:
    """Faithfulness is a ratio, and empty answers are left out of the mean."""
    partly = score_verdict(
        make_verdict([True, True, True, False], False, False), make_answer(QuestionType.REGULAR)
    )
    empty = score_verdict(make_verdict([], False, True), make_answer(QuestionType.UNANSWERABLE))
    assert partly.faithfulness == 0.75
    assert empty.faithfulness is None
    assert mean_metric([partly, empty], "faithfulness") == 0.75
    assert mean_metric([empty], "faithfulness") is None


@pytest.mark.parametrize(
    ("text", "facts", "expected"),
    [
        ("Yes [kb-001](https://h/kb-001-a), no [kb-002](https://h/kb-002-b)", [True], 1),
        ("Yes", [True], 0),
        ("Yes [kb-001]", [True], 0),
        ("Yes [kb-001](https://h/kb-001-a) [kb-009](https://h/kb-009-c)", [True], 0),
        ("I don't know", [], None),
    ],
)
def test_citations_need_links_to_articles_the_agent_read(
    text: str, facts: list[bool], expected: int | None
) -> None:
    """A missing link or an unread article scores 0; an answer without facts is left out."""
    verdict = make_verdict(facts, False, False)
    assert score_verdict(verdict, make_answer(QuestionType.REGULAR, text)).citations == expected


def test_mae_averages_all_complete_pairs() -> None:
    """Pairs with a missing side are skipped."""
    assert mean_absolute_error([(3, 1), (2, 2), (None, 1), (1, None)]) == 1
    assert mean_absolute_error([(None, 1)]) is None


def test_round_sd_is_computed_per_question_then_averaged() -> None:
    """A question with stable scores halves the mean SD of one that varies."""
    assert mean_round_sd([[1, 1, 1], [1, 3, 2]]) == pytest.approx(0.5)
    assert mean_round_sd([[0, 1]]) == pytest.approx(sqrt(0.5))
    assert mean_round_sd([[1], [None, 2]]) is None


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

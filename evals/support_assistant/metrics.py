"""Turn the judge's observations and the answer's links into support assistant scores."""

import re
from collections.abc import Iterable
from statistics import fmean

from evals.support_assistant.schemas import (
    AssistantAnswer,
    FactCheck,
    JudgeVerdict,
    MetricScores,
    QuestionType,
)

_CITATION = re.compile(r"\[(kb-\d+)\]\(https?://[^)\s]+\)")


def faithfulness(facts: list[FactCheck]) -> float | None:
    """Compute supported facts / all facts.

    Returns:
        A value from 0 to 1, or None when the answer states no facts.
    """
    return fmean(fact.supported for fact in facts) if facts else None


def cites_sources(answer: AssistantAnswer) -> bool:
    """Check that the answer links at least one article, and only articles the agent read."""
    cited = set(_CITATION.findall(answer.agent_output))
    return bool(cited) and cited <= set(answer.read_articles)


def score_verdict(verdict: JudgeVerdict, answer: AssistantAnswer) -> MetricScores:
    """Compare the verdict with what the question type calls for, and check the citations."""
    facts = verdict.faithfulness.facts
    expects_contradiction = answer.type is QuestionType.CONTRADICTION
    expects_dont_know = answer.type is QuestionType.UNANSWERABLE
    return MetricScores(
        faithfulness=faithfulness(facts),
        answer_relevancy=verdict.answer_relevancy.score,
        contradiction_identification=int(
            verdict.reported_contradiction.value == expects_contradiction
        ),
        abstention_accuracy=int(verdict.said_dont_know.value == expects_dont_know),
        citations=int(cites_sources(answer)) if facts else None,
    )


def mean_metric(scores: Iterable[MetricScores], metric: str) -> float | None:
    """Average one metric, ignoring answers where it does not apply."""
    values = [value for score in scores if (value := getattr(score, metric)) is not None]
    return fmean(values) if values else None

"""Schemas of the support assistant questions, answers, judge output and scores."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class QuestionType(StrEnum):
    """What a question tests."""

    CONTRADICTION = "contradiction"
    UNANSWERABLE = "unanswerable"
    REGULAR = "regular"


class AssistantCase(BaseModel):
    """A question for the support assistant with its expected outcome."""

    id: str
    type: QuestionType
    question: str
    expected_output: str


class AssistantAnswer(AssistantCase):
    """A question with the agent's answer and the articles it read."""

    agent_output: str
    read_articles: list[str]


class MetricScores(BaseModel):
    """The support assistant scores; None means the answer states no facts to ground or cite."""

    faithfulness: float | None = Field(ge=0, le=1)
    answer_relevancy: int = Field(ge=1, le=3)
    contradiction_identification: int = Field(ge=0, le=1)
    abstention_accuracy: int = Field(ge=0, le=1)
    citations: int | None = Field(ge=0, le=1)


METRICS = tuple(MetricScores.model_fields)


class FactCheck(BaseModel):
    """One factual claim of the answer."""

    statement: str = Field(description="One atomic factual claim about TaskFlow from the answer.")
    supported: bool = Field(description="True only if the articles state or directly imply it.")


class MetricCheck(BaseModel):
    """Base of every metric: the judge explains first, then gives the value."""

    reason: str = Field(description="Explain the evidence for the value given below.")


class FaithfulnessCheck(MetricCheck):
    """Grounding of the answer in the articles."""

    facts: list[FactCheck] = Field(description="Every factual claim; empty if there are none.")


class RelevancyCheck(MetricCheck):
    """How well the answer addresses the question."""

    score: Literal[1, 2, 3]


class YesNoCheck(MetricCheck):
    """A yes/no observation about the answer."""

    value: bool


class JudgeVerdict(BaseModel):
    """What the judge observed; scores are computed from it in code."""

    faithfulness: FaithfulnessCheck
    answer_relevancy: RelevancyCheck
    reported_contradiction: YesNoCheck
    said_dont_know: YesNoCheck


class JudgedAnswer(BaseModel):
    """An answer with the judge's verdict and the resulting scores."""

    answer: AssistantAnswer
    verdict: JudgeVerdict
    scores: MetricScores

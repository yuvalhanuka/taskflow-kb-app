"""Flatten answers and verdicts to CSV columns."""

import json

from evals.shared.reporting import LIST_SEPARATOR
from evals.support_assistant.schemas import AssistantAnswer, JudgedAnswer


def answer_columns(answer: AssistantAnswer) -> dict[str, object]:
    """Flatten an answer."""
    return answer.model_dump(mode="json", include=set(AssistantAnswer.model_fields)) | {
        "read_articles": LIST_SEPARATOR.join(answer.read_articles)
    }


def judge_columns(judged: JudgedAnswer) -> dict[str, object]:
    """Flatten the scores, the judge's reasons and the facts; citations are checked in code."""
    scores, verdict = judged.scores, judged.verdict
    facts = [fact.model_dump() for fact in verdict.faithfulness.facts]
    return {
        "faithfulness_judge_score": scores.faithfulness,
        "faithfulness_reason": verdict.faithfulness.reason,
        "answer_relevancy_judge_score": scores.answer_relevancy,
        "answer_relevancy_reason": verdict.answer_relevancy.reason,
        "contradiction_identification_judge_score": scores.contradiction_identification,
        "contradiction_identification_reason": verdict.reported_contradiction.reason,
        "abstention_accuracy_judge_score": scores.abstention_accuracy,
        "abstention_accuracy_reason": verdict.said_dont_know.reason,
        "citations_score": scores.citations,
        "facts": json.dumps(facts, ensure_ascii=False),
    }

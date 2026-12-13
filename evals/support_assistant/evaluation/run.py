"""Support assistant evaluation: `uv run python -m evals.support_assistant.evaluation.run`."""

import asyncio
import logging

from langchain_core.callbacks import get_usage_metadata_callback

from evals.shared.datasets import load_jsonl
from evals.shared.kb_environment import open_test_environment
from evals.shared.reporting import format_table, save_report
from evals.support_assistant.csv_columns import answer_columns, judge_columns
from evals.support_assistant.evaluation.agent_runner import answer_all
from evals.support_assistant.judge import judge_all
from evals.support_assistant.metrics import mean_metric
from evals.support_assistant.schemas import METRICS, AssistantCase, JudgedAnswer, QuestionType
from src.general_utils.llm import build_chat_model
from src.schemas.config import config


async def evaluate(cases: list[AssistantCase]) -> list[JudgedAnswer]:
    """Run the agent on the test KB and judge its answers.

    Returns:
        The judged answers, without failed runs.
    """
    with open_test_environment() as environment:
        answers = await answer_all(environment, cases)
        return await judge_all(build_chat_model(config.models.judge), environment.kb, answers)


def _summary_row(label: str, judged: list[JudgedAnswer]) -> dict[str, object]:
    """Average every metric over a group of answers."""
    scores = [item.scores for item in judged]
    means = {metric: mean_metric(scores, metric) for metric in METRICS}
    return {"question_type": label, "answers": len(judged), **means}


def summarize(judged: list[JudgedAnswer]) -> list[dict[str, object]]:
    """Average the metrics per question type and overall."""
    groups = {kind: [j for j in judged if j.answer.type is kind] for kind in QuestionType}
    return [
        *(_summary_row(kind, group) for kind, group in groups.items()),
        _summary_row("all", judged),
    ]


def main() -> None:
    """Run the evaluation, print the averages and save every answer."""
    logging.basicConfig(level=logging.WARNING)
    cases = load_jsonl(config.evals.assistant_dataset, AssistantCase)
    with get_usage_metadata_callback() as usage:
        judged = asyncio.run(evaluate(cases))
    results = [answer_columns(item.answer) | judge_columns(item) for item in judged]
    summary = summarize(judged)
    failed = len(cases) - len(judged)
    folder = save_report(
        "assistant",
        results,
        summary,
        questions=len(cases),
        failed=failed,
        token_usage=usage.usage_metadata,
    )
    print(f"\n{format_table(summary)}\n\nFailed: {failed}\nSaved to {folder}")


if __name__ == "__main__":
    main()

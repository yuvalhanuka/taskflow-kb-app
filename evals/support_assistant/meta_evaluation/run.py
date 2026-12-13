"""Evaluate the judge: `uv run python -m evals.support_assistant.meta_evaluation.run --rounds 3`."""

import argparse
import asyncio
import logging

from langchain_core.callbacks import get_usage_metadata_callback

from evals.shared.kb_environment import open_test_environment
from evals.shared.reporting import format_table, save_report
from evals.support_assistant.csv_columns import answer_columns, judge_columns
from evals.support_assistant.judge import judge_all
from evals.support_assistant.meta_evaluation.dataset import (
    MetaCase,
    load_meta_cases,
    reference_column,
)
from evals.support_assistant.meta_evaluation.metrics import mean_absolute_error, mean_round_sd
from evals.support_assistant.schemas import METRICS, JudgedAnswer, MetricScores
from src.general_utils.llm import build_chat_model
from src.schemas.config import config

Rounds = list[list[JudgedAnswer]]


def _round_count(text: str) -> int:
    """Parse the number of rounds.

    Raises:
        argparse.ArgumentTypeError: If below 2, where no SD exists.
    """
    if not text.isdigit() or int(text) < 2:
        raise argparse.ArgumentTypeError("rounds must be a whole number of at least 2")
    return int(text)


async def judge_rounds(cases: list[MetaCase], rounds: int) -> Rounds:
    """Judge the same answers several times."""
    with open_test_environment() as environment:
        model = build_chat_model(config.models.judge)
        return [await judge_all(model, environment.kb, list(cases)) for _ in range(rounds)]


def _metric_row(
    metric: str, references: dict[str, MetricScores], rounds: Rounds
) -> dict[str, object]:
    """Compute bias and variance of one metric."""
    scores: dict[str, list[float | None]] = {case_id: [] for case_id in references}
    for judged in (item for judged_round in rounds for item in judged_round):
        scores[judged.answer.id].append(getattr(judged.scores, metric))
    pairs = [
        (getattr(references[case_id], metric), score)
        for case_id, values in scores.items()
        for score in values
    ]
    return {
        "metric": metric,
        "judge_bias_mae": mean_absolute_error(pairs),
        "judge_sd": mean_round_sd(scores.values()),
        "scored_pairs": sum(None not in pair for pair in pairs),
    }


def detail_rows(references: dict[str, MetricScores], rounds: Rounds) -> list[dict[str, object]]:
    """Build the rows saved to CSV."""
    return [
        answer_columns(judged.answer)
        | {"round": number}
        | {reference_column(m): getattr(references[judged.answer.id], m) for m in METRICS}
        | judge_columns(judged)
        for number, judged_round in enumerate(rounds, start=1)
        for judged in judged_round
    ]


def main() -> None:
    """Run the judge for several rounds, print its bias and SD, and save every verdict."""
    logging.basicConfig(level=logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=_round_count, default=config.evals.meta_rounds)
    count = parser.parse_args().rounds
    cases = load_meta_cases(config.evals.meta_dataset)
    references = {case.id: case.reference for case in cases}
    with get_usage_metadata_callback() as usage:
        rounds = asyncio.run(judge_rounds(cases, count))
    results = detail_rows(references, rounds)
    summary = [_metric_row(metric, references, rounds) for metric in METRICS]
    failed = len(cases) * count - len(results)
    folder = save_report(
        "assistant_meta",
        results,
        summary,
        rounds=count,
        failed=failed,
        token_usage=usage.usage_metadata,
    )
    print(f"\n{format_table(summary)}\n\nRounds: {count}\nFailed: {failed}\nSaved to {folder}")


if __name__ == "__main__":
    main()

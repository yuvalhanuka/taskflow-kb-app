"""The meta evaluation dataset: agent answers with reference scores for the judge."""

import csv
from pathlib import Path

from evals.shared.reporting import LIST_SEPARATOR
from evals.support_assistant.csv_columns import answer_columns
from evals.support_assistant.schemas import METRICS, AssistantAnswer, MetricScores


class MetaCase(AssistantAnswer):
    """An agent answer with the reference scores the judge is compared to."""

    reference: MetricScores


def reference_column(metric: str) -> str:
    """Name the CSV column that holds the reference score of a metric."""
    return f"{metric}_reference_score"


def unscored_row(answer: AssistantAnswer) -> dict[str, object]:
    """Create a dataset row whose reference scores are still empty."""
    return answer_columns(answer) | {reference_column(metric): "" for metric in METRICS}


def load_meta_cases(path: Path) -> list[MetaCase]:
    """Read the meta evaluation dataset.

    Returns:
        The validated cases; an empty faithfulness or citations score means "no facts".

    Raises:
        ValidationError: If any other reference score is missing.
    """
    with path.open(encoding="utf-8", newline="") as file:
        return [_parse_row(row) for row in csv.DictReader(file)]


def _parse_row(row: dict[str, str]) -> MetaCase:
    """Convert one CSV row to a meta case."""
    reference = {metric: row[reference_column(metric)] or None for metric in METRICS}
    articles = [item for item in row["read_articles"].split(LIST_SEPARATOR) if item]
    return MetaCase.model_validate(row | {"read_articles": articles, "reference": reference})

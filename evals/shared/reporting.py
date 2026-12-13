"""Format result tables and save the results of a run."""

import csv
import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from evals.shared.kb_environment import KB_VERSION_NAME
from src.schemas.config import config

LIST_SEPARATOR = ";"

Row = Mapping[str, object]


def save_report(
    eval_name: str, results: Sequence[Row], summary: Sequence[Row], **run_info: object
) -> Path:
    """Save the results, the summary and the run info in a new folder.

    Returns:
        The folder.
    """
    folder = config.evals.reports_dir / f"{eval_name}_{datetime.now():%Y-%m-%d_%H-%M-%S}"
    folder.mkdir(parents=True)
    write_csv(folder / "results.csv", results)
    write_csv(folder / "summary.csv", summary)
    _write_run_info(folder / "run_info.json", run_info)
    return folder


def write_csv(path: Path, rows: Sequence[Row]) -> None:
    """Save rows as CSV.

    Raises:
        ValueError: If there are no rows.
    """
    if not rows:
        raise ValueError(f"No results to save in {path}")
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _write_run_info(path: Path, details: Mapping[str, object]) -> None:
    """Save what is needed to understand or repeat a run."""
    info: dict[str, Any] = {
        "finished_at": datetime.now().isoformat(timespec="seconds"),
        "kb_version": KB_VERSION_NAME,
        "models": config.models.model_dump(),
        "retrieval": config.retrieval.model_dump(),
        **details,
    }
    path.write_text(json.dumps(info, indent=2), encoding="utf-8")


def format_table(rows: Sequence[Row]) -> str:
    """Render rows as an aligned text table."""
    lines = [list(rows[0]), *([_format_cell(value) for value in row.values()] for row in rows)]
    widths = [max(map(len, column)) for column in zip(*lines, strict=True)]
    rendered = [
        "  ".join(cell.ljust(width) for cell, width in zip(line, widths, strict=True)).rstrip()
        for line in lines
    ]
    return "\n".join([rendered[0], "  ".join("-" * width for width in widths), *rendered[1:]])


def _format_cell(value: object) -> str:
    """Render a table cell."""
    if value is None:
        return "-"
    return f"{value:.3f}" if isinstance(value, float) else str(value)

"""Read JSONL datasets."""

from pathlib import Path

from pydantic import BaseModel


def load_jsonl[CaseT: BaseModel](path: Path, schema: type[CaseT]) -> list[CaseT]:
    """Read and validate a JSONL dataset."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return [schema.model_validate_json(line) for line in lines if line.strip()]

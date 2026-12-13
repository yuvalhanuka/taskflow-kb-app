"""Isolated KB holding the "test" version of the articles."""

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from services.kb.kb_service import KbService, build_kb_service
from services.shared.sqlite import SqliteDb
from src.schemas.config import config

KB_VERSION_NAME = "test"


@dataclass(frozen=True)
class EvalEnvironment:
    """The test KB and a scratch folder for everything the agent writes."""

    kb: KbService
    workdir: Path


@contextmanager
def open_test_environment() -> Iterator[EvalEnvironment]:
    """Build the test KB in a temporary folder, so the app's data is never touched."""
    prefix = f"kb-{KB_VERSION_NAME}-"
    with tempfile.TemporaryDirectory(prefix=prefix, ignore_cleanup_errors=True) as folder:
        workdir = Path(folder)
        kb = build_kb_service(SqliteDb(workdir / "app.db"), workdir / "chroma")
        kb.bootstrap(config.evals.test_articles)
        yield EvalEnvironment(kb, workdir)

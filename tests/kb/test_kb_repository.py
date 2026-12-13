"""Tests for KbRepository: versions rebuilt from change rows, all-or-nothing commits."""

import sqlite3
import sys
from pathlib import Path

import pytest

from services.kb.kb_repository import KbRepository
from services.shared.sqlite import SqliteDb
from src.schemas import Article


def _article(article_id: str, version: int, body: str = "b") -> Article:
    return Article(
        id=article_id,
        title="T",
        category="c",
        tags=["x", "y, z"],
        url="u",
        updated_at="2026-01-01",
        body=body,
        version=version,
    )


@pytest.fixture
def repository(tmp_path: Path) -> KbRepository:
    return KbRepository(SqliteDb(tmp_path / "app.db"))


def test_every_kb_version_is_rebuilt_from_its_changes(repository: KbRepository) -> None:
    assert repository.latest_kb() is None
    repository.commit([_article("kb-1", 1), _article("kb-2", 1)], [], "seed")
    repository.commit([_article("kb-1", 2)], ["kb-2"], "CHG-1")
    repository.commit([_article("kb-3", 1)], [], "manual edit")
    latest = repository.latest_kb()
    assert latest is not None
    assert (latest.kb_version, latest.source) == (3, "manual edit")
    assert latest.articles == {"kb-1": 2, "kb-3": 1}
    assert repository.get_kb(2).articles == {"kb-1": 2}
    assert repository.get_kb(1).articles == {"kb-1": 1, "kb-2": 1}
    with pytest.raises(KeyError):
        repository.get_kb(4)


def test_article_round_trip_and_history(repository: KbRepository) -> None:
    repository.commit([_article("kb-1", 1, "one")], [], "seed")
    repository.commit([_article("kb-1", 2, "two")], [], "CHG-1")
    assert repository.get_article("kb-1", 1) == _article("kb-1", 1, "one")
    assert repository.get_article("kb-1", 9) is None
    history = repository.article_history("kb-1")
    assert [(h.version, h.kb_version, h.source) for h in history] == [
        (1, 1, "seed"),
        (2, 2, "CHG-1"),
    ]


def test_failed_commit_leaves_nothing_behind(repository: KbRepository) -> None:
    repository.commit([_article("kb-1", 1)], [], "seed")
    with pytest.raises(sqlite3.IntegrityError):
        repository.commit([_article("kb-2", 1), _article("kb-1", 1)], [], "CHG-1")
    latest = repository.latest_kb()
    assert latest is not None and latest.kb_version == 1
    assert repository.get_article("kb-2", 1) is None


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

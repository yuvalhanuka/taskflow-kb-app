"""Fixtures shared by the service tests."""

from pathlib import Path

import pytest

from services.changes.change_repository import ChangeRepository
from services.proposals.proposal_repository import ProposalRepository
from services.shared.sqlite import SqliteDb
from tests.factories import FakeDispatcher


@pytest.fixture
def connection(tmp_path: Path) -> SqliteDb:
    return SqliteDb(tmp_path / "db.sqlite")


@pytest.fixture
def changes(connection: SqliteDb) -> ChangeRepository:
    return ChangeRepository(connection)


@pytest.fixture
def proposals(connection: SqliteDb) -> ProposalRepository:
    return ProposalRepository(connection)


@pytest.fixture
def dispatcher() -> FakeDispatcher:
    return FakeDispatcher()

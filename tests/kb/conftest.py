"""Shared fixtures for KB tests."""

from pathlib import Path

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding

from services.kb.bm25_index import Bm25Index
from services.kb.kb_repository import KbRepository
from services.kb.kb_service import KbService
from services.kb.search_service import SearchService
from services.kb.vector_index import VectorIndex
from services.shared.sqlite import SqliteDb

SEED_PATH = Path(__file__).resolve().parents[2] / "data" / "seed" / "taskflow-kb-articles.json"


@pytest.fixture
def embeddings() -> DeterministicFakeEmbedding:
    return DeterministicFakeEmbedding(size=32)


@pytest.fixture
def vector(tmp_path: Path, embeddings: DeterministicFakeEmbedding) -> VectorIndex:
    return VectorIndex(tmp_path / "chroma", embeddings)


def open_kb(tmp_path: Path, vector: VectorIndex) -> KbService:
    """Open the KB stored in a folder, as an app start does."""
    repository = KbRepository(SqliteDb(tmp_path / "app.db"))
    return KbService(repository, vector, Bm25Index(), chunk_size=800, chunk_overlap=100)


@pytest.fixture
def kb(tmp_path: Path, vector: VectorIndex) -> KbService:
    service = open_kb(tmp_path, vector)
    service.bootstrap(SEED_PATH)
    return service


@pytest.fixture
def search(kb: KbService) -> SearchService:
    return SearchService(kb.vector, kb.bm25, k=3)

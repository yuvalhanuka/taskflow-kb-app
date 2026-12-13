"""Tests for the hybrid search service."""

import sys
from pathlib import Path

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding

from services.kb.bm25_index import Bm25Index
from services.kb.search_service import SearchService
from services.kb.vector_index import VectorIndex
from src.schemas import Chunk


def _chunk(article_id: str, index: int, text: str) -> Chunk:
    return Chunk(
        chunk_id=f"{article_id}::{index}",
        article_id=article_id,
        title="T",
        category="c",
        tags=[],
        updated_at="d",
        url="u",
        text=text,
    )


def _service(tmp_path: Path) -> SearchService:
    chunks = [
        _chunk("a", 0, "password reset"),
        _chunk("a", 1, "password policy"),
        _chunk("b", 0, "billing"),
    ]
    vector = VectorIndex(tmp_path, DeterministicFakeEmbedding(size=16))
    vector.add_chunks(chunks)
    bm25 = Bm25Index()
    bm25.rebuild(chunks)
    return SearchService(vector, bm25, k=3)


def test_query_dedupes_chunk_ids(tmp_path: Path) -> None:
    results = _service(tmp_path).query("password")
    ids = [chunk.chunk_id for chunk in results]
    assert len(ids) == len(set(ids))
    assert len(ids) == 3


def test_search_articles_one_id_per_article(tmp_path: Path) -> None:
    articles = _service(tmp_path).search_articles("password")
    assert len(articles) == len(set(articles))
    assert set(articles) == {"a", "b"}


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

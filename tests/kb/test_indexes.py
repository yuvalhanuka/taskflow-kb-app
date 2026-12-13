"""Tests for the vector and BM25 indexes."""

import sys
import threading
from pathlib import Path

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding

from services.kb.bm25_index import Bm25Index
from services.kb.vector_index import VectorIndex
from src.schemas import Chunk


def _chunk(article_id: str, index: int, text: str) -> Chunk:
    return Chunk(
        chunk_id=f"{article_id}::{index}",
        article_id=article_id,
        title="T",
        category="c",
        tags=["x", "y"],
        updated_at="2026-01-01",
        url="u",
        text=text,
    )


def test_vector_add_search_delete(tmp_path: Path) -> None:
    index = VectorIndex(tmp_path, DeterministicFakeEmbedding(size=16))
    assert index.search("anything", 3) == []
    index.add_chunks([_chunk("a", 0, "alpha"), _chunk("a", 1, "beta"), _chunk("b", 0, "gamma")])
    assert index.count() == 3
    top = index.search("alpha", 1)[0]
    assert top.text == "alpha"
    assert top.tags == ["x", "y"]
    index.delete_article("a")
    assert index.count() == 1


def test_vector_persists(tmp_path: Path) -> None:
    embeddings = DeterministicFakeEmbedding(size=16)
    VectorIndex(tmp_path, embeddings).add_chunks([_chunk("a", 0, "alpha")])
    assert VectorIndex(tmp_path, embeddings).count() == 1


def test_bm25_ranks_and_skips_zero_scores() -> None:
    index = Bm25Index()
    assert index.search("x", 3) == []
    index.rebuild(
        [
            _chunk("a", 0, "Reset your Password"),
            _chunk("b", 0, "billing invoices"),
            _chunk("c", 0, "other"),
        ]
    )
    results = index.search("password", 3)
    assert [chunk.article_id for chunk in results] == ["a"]
    assert index.search("zzz", 3) == []


def test_bm25_rebuild_during_search_never_errors() -> None:
    index = Bm25Index()
    corpora = [
        [_chunk("a", i, f"password reset {i}") for i in range(20)],
        [_chunk("b", i, f"billing invoice {i}") for i in range(5)],
        [],
    ]
    errors: list[Exception] = []
    stop = threading.Event()

    def search_loop() -> None:
        while not stop.is_set():
            try:
                index.search("password invoice", 5)
            except Exception as error:
                errors.append(error)

    searchers = [threading.Thread(target=search_loop) for _ in range(4)]
    for thread in searchers:
        thread.start()
    for round_number in range(60):
        index.rebuild(corpora[round_number % len(corpora)])
    stop.set()
    for thread in searchers:
        thread.join()
    assert errors == []


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

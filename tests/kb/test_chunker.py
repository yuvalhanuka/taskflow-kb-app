"""Tests for the chunker."""

import sys

import pytest

from services.kb.chunker import chunk_article
from src.schemas import Article


def _article(body: str) -> Article:
    return Article(
        id="kb-001",
        title="Title",
        category="cat",
        tags=["a", "b"],
        url="http://x",
        updated_at="2026-01-01",
        body=body,
    )


def test_single_chunk_has_title_prefix_and_id() -> None:
    chunks = chunk_article(_article("hello"), 800, 100)
    assert [chunk.chunk_id for chunk in chunks] == ["kb-001::0"]
    assert chunks[0].text == "Title\n\nhello"
    assert chunks[0].tags == ["a", "b"]


def test_long_body_is_split_with_sequential_ids() -> None:
    chunks = chunk_article(_article("word " * 100), 100, 10)
    assert len(chunks) > 1
    assert [chunk.chunk_id for chunk in chunks] == [f"kb-001::{i}" for i in range(len(chunks))]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

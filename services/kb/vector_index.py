"""Chroma-backed semantic index over article chunks."""

import logging
from pathlib import Path
from typing import Any

import chromadb
import numpy as np
from langchain_core.embeddings import Embeddings

from src.schemas import Chunk

logger = logging.getLogger(__name__)

COLLECTION_NAME = "kb_chunks"


class VectorIndex:
    """Persistent vector index of the latest KB chunks."""

    def __init__(self, persist_dir: Path, embeddings: Embeddings) -> None:
        """Open or create the persistent collection."""
        persist_dir.mkdir(parents=True, exist_ok=True)
        client = chromadb.PersistentClient(path=str(persist_dir))
        self._collection = client.get_or_create_collection(
            COLLECTION_NAME, configuration={"hnsw": {"space": "cosine"}}
        )
        self._embeddings = embeddings

    def add_chunks(self, chunks: list[Chunk]) -> None:
        """Embed and store chunks."""
        if not chunks:
            return
        self._collection.add(
            ids=[chunk.chunk_id for chunk in chunks],
            documents=[chunk.text for chunk in chunks],
            embeddings=np.asarray(
                self._embeddings.embed_documents([chunk.text for chunk in chunks]), dtype=np.float32
            ),
            metadatas=[_to_metadata(chunk) for chunk in chunks],
        )
        logger.info("Indexed %d chunks", len(chunks))

    def delete_article(self, article_id: str) -> None:
        """Remove every chunk of an article."""
        self._collection.delete(where={"article_id": article_id})

    def stale_articles(self, live: dict[str, list[Chunk]]) -> list[str]:
        """Find articles whose stored chunks differ from the live ones.

        Returns:
            Article ids to index again, including stored articles that are not live.
        """
        raw = self._collection.get(include=["documents", "metadatas"])
        stored: dict[Any, dict[str, Any]] = {}
        for text, meta in zip(raw["documents"] or [], raw["metadatas"] or [], strict=True):
            stored.setdefault(meta["article_id"], {})[str(meta["chunk_id"])] = (text, dict(meta))
        expected = {
            article_id: {chunk.chunk_id: (chunk.text, _to_metadata(chunk)) for chunk in chunks}
            for article_id, chunks in live.items()
        }
        return sorted(key for key in stored | expected if stored.get(key) != expected.get(key))

    def search(self, query: str, k: int) -> list[Chunk]:
        """Run a semantic search."""
        total = self.count()
        if total == 0:
            return []
        raw: Any = self._collection.query(
            query_embeddings=np.asarray([self._embeddings.embed_query(query)], dtype=np.float32),
            n_results=min(k, total),
        )
        rows = zip(raw["documents"][0], raw["metadatas"][0], strict=True)
        return [_to_chunk(text, metadata) for text, metadata in rows]

    def count(self) -> int:
        """Return the number of indexed chunks."""
        return self._collection.count()


def _to_metadata(chunk: Chunk) -> dict[str, str]:
    """Convert a chunk to Chroma metadata."""
    data = chunk.model_dump(exclude={"text"})
    data["tags"] = ",".join(chunk.tags)
    return data


def _to_chunk(text: str, metadata: Any) -> Chunk:
    """Rebuild a chunk from stored text and metadata."""
    tags = str(metadata["tags"])
    fields = {**metadata, "tags": tags.split(",") if tags else [], "text": text}
    return Chunk.model_validate(fields)

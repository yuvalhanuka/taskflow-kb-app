"""Hybrid semantic + keyword search."""

from services.kb.bm25_index import Bm25Index
from services.kb.vector_index import VectorIndex
from src.schemas import Chunk


class SearchService:
    """Merge semantic and BM25 results."""

    def __init__(self, vector: VectorIndex, bm25: Bm25Index, k: int) -> None:
        """Create the service."""
        self._vector = vector
        self._bm25 = bm25
        self._k = k

    def query(self, text: str) -> list[Chunk]:
        """Search the KB with both retrievers."""
        merged = self._vector.search(text, self._k) + self._bm25.search(text, self._k)
        unique: dict[str, Chunk] = {}
        for chunk in merged:
            unique.setdefault(chunk.chunk_id, chunk)
        return list(unique.values())

    def search_articles(self, text: str) -> list[str]:
        """Search and group by article."""
        return list(dict.fromkeys(chunk.article_id for chunk in self.query(text)))

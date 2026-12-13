"""In-memory BM25 keyword index over chunk texts."""

import logging
import re

from rank_bm25 import BM25Okapi

from src.schemas import Chunk

logger = logging.getLogger(__name__)

_WORD = re.compile(r"\w+")


def tokenize(text: str) -> list[str]:
    """Lowercase and split text into word tokens."""
    return _WORD.findall(text.lower())


Snapshot = tuple[list[Chunk], BM25Okapi | None]


class Bm25Index:
    """BM25 index rebuilt whenever the KB changes; swaps its state atomically."""

    def __init__(self) -> None:
        """Create an empty index."""
        self._snapshot: Snapshot = ([], None)

    def rebuild(self, chunks: list[Chunk]) -> None:
        """Replace the indexed corpus with one atomic assignment."""
        corpus = [tokenize(chunk.text) for chunk in chunks]
        model = BM25Okapi(corpus) if corpus else None
        self._snapshot = (list(chunks), model)
        logger.info("Rebuilt BM25 index with %d chunks", len(chunks))

    def search(self, query: str, k: int) -> list[Chunk]:
        """Search by keyword relevance."""
        chunks, model = self._snapshot
        if model is None:
            return []
        scores = model.get_scores(tokenize(query))
        ranked = sorted(range(len(scores)), key=lambda index: scores[index], reverse=True)
        return [chunks[index] for index in ranked[:k] if scores[index] > 0]

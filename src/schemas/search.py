"""The searchable part of an article."""

from pydantic import BaseModel


class Chunk(BaseModel):
    """A chunk of an article, ready to index."""

    chunk_id: str
    article_id: str
    title: str
    category: str
    tags: list[str]
    updated_at: str
    url: str
    text: str

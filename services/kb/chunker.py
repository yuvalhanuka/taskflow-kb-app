"""Split articles into indexable chunks."""

from langchain_text_splitters import RecursiveCharacterTextSplitter

from src.schemas import Article, Chunk


def chunk_article(article: Article, chunk_size: int, chunk_overlap: int) -> list[Chunk]:
    """Split an article body into title-prefixed chunks.

    Returns:
        Chunks with ids of the form ``{article_id}::{index}``.
    """
    splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    pieces = splitter.split_text(article.body)
    return [_build_chunk(article, index, piece) for index, piece in enumerate(pieces)]


def _build_chunk(article: Article, index: int, piece: str) -> Chunk:
    """Create one chunk from a body piece."""
    return Chunk(
        chunk_id=f"{article.id}::{index}",
        article_id=article.id,
        title=article.title,
        category=article.category,
        tags=article.tags,
        updated_at=article.updated_at,
        url=article.url,
        text=f"{article.title}\n\n{piece}",
    )

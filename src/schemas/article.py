"""Knowledge-base article models."""

from pydantic import BaseModel, Field


class Article(BaseModel):
    """A help-center article (one version of it)."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    category: str
    tags: list[str] = Field(default_factory=list)
    url: str
    updated_at: str
    body: str
    version: int = Field(default=0, ge=0)


class KbVersion(BaseModel):
    """A KB snapshot: which version of each live article it contains, and what caused it."""

    kb_version: int = Field(ge=1)
    updated_at: str
    source: str
    articles: dict[str, int]


class ArticleVersion(BaseModel):
    """One version of an article and the KB version that introduced it."""

    version: int
    kb_version: int
    source: str
    updated_at: str

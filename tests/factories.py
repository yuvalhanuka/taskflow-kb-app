"""Fakes and sample data shared by the service tests."""

from src.schemas import (
    Article,
    ArticleChange,
    ChangeSource,
    ChangeType,
    ProductChange,
    Proposal,
    Trigger,
)


class FakeDispatcher:
    """Records dispatcher calls."""

    def __init__(self) -> None:
        self.started: list[ProductChange] = []
        self.notified: list[tuple[str, list[str]]] = []

    def start_change(self, change: ProductChange) -> None:
        self.started.append(change)

    def notify_article_changed(self, change_id: str, article_ids: list[str]) -> None:
        self.notified.append((change_id, article_ids))


def make_article(article_id: str = "kb-001", body: str = "text") -> Article:
    return Article(
        id=article_id,
        title="Title",
        category="cat",
        tags=["a", "b"],
        url=f"https://x/{article_id}",
        updated_at="2026-12-01",
        body=body,
        version=2,
    )


def make_proposal(change_id: str, *article_ids: str) -> Proposal:
    items = [
        ArticleChange(
            article_id=article_id,
            article_title="T",
            root_version=1,
            change_type=ChangeType.UPDATE,
            new_article=make_article(article_id),
        )
        for article_id in article_ids
    ]
    return Proposal(change_id=change_id, trigger=Trigger.AUTO, rationale="why", items=items)


def make_change(change_id: str, published_at: str = "2026-11-01") -> ProductChange:
    return ProductChange(
        change_id=change_id,
        source=ChangeSource.AUTO,
        published_at=published_at,
        title="t",
        change_type="update",
        plans_affected=["Pro", "Standard"],
        description="d",
    )

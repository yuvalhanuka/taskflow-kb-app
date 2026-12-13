"""Shared fakes and fixtures for API tests."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from api.app import create_app
from api.container import Container
from services.agents.agent_runner import AgentRunner
from services.agents.chat_messages import ChatMessage
from services.changes.change_feed_service import ChangeFeedService
from services.changes.change_repository import ChangeRepository
from services.chat.thread_repository import RunStatus, Thread, ThreadKind, ThreadRepository
from services.feedback.feedback_memory import FeedbackMemory
from services.gaps.gap_service import GapService
from services.kb.kb_service import KbService
from services.kb.search_service import SearchService
from services.proposals.proposal_repository import ProposalRepository
from services.shared.sqlite import SqliteDb
from src.schemas import (
    AgentName,
    Article,
    ArticleChange,
    ArticleVersion,
    ChangeSource,
    ChangeType,
    Gap,
    GapStatus,
    KbVersion,
    ProductChange,
    Proposal,
    ProposalStatus,
    Trigger,
)


def make_article(article_id: str = "kb-001", version: int = 1, body: str = "old body") -> Article:
    """Build a sample article."""
    return Article(
        id=article_id,
        title="Title",
        category="Cat",
        tags=["a"],
        url=f"https://help/{article_id}",
        updated_at="2026-01-01",
        body=body,
        version=version,
    )


def make_proposal(change_id: str = "CHG-001", **overrides: Any) -> Proposal:
    """Build a sample open proposal with one update item."""
    article = make_article()
    item = ArticleChange(
        article_id=article.id,
        article_title=article.title,
        root_version=1,
        change_type=ChangeType.UPDATE,
        new_article=article.model_copy(update={"body": "new body"}),
    )
    fields: dict[str, Any] = {
        "change_id": change_id,
        "trigger": Trigger.AUTO,
        "rationale": "because",
        "items": [item],
    }
    return Proposal(**(fields | overrides))


class FakeKb:
    """Duck-typed KbService."""

    def __init__(self) -> None:
        self.articles = {"kb-001": make_article(version=3), "kb-002": make_article("kb-002")}
        self.applied: list[tuple[list[ArticleChange], str | None]] = []
        self.error: Exception | None = None

    def list_articles(self) -> list[Article]:
        return list(self.articles.values())

    def get_article(self, article_id: str, version: int | None = None) -> Article | None:
        return self.articles.get(article_id)

    def article_history(self, article_id: str) -> list[ArticleVersion]:
        return [ArticleVersion(version=1, kb_version=1, source="seed", updated_at="2026-01-01")]

    def latest_kb(self) -> KbVersion:
        return KbVersion(
            kb_version=4, updated_at="2026-01-01", source="seed", articles={"kb-001": 3}
        )

    def apply(self, changes: list[ArticleChange], source_change_id: str | None = None) -> KbVersion:
        if self.error:
            raise self.error
        self.applied.append((changes, source_change_id))
        return KbVersion(
            kb_version=5, updated_at="2026-01-02", source="CHG-001", articles={"kb-001": 4}
        )


class FakeSearch:
    """Duck-typed SearchService."""

    def search_articles(self, text: str) -> list[str]:
        return ["kb-002", "kb-001", "kb-missing"]


class FakeProposals:
    """Duck-typed ProposalRepository."""

    def __init__(self) -> None:
        self.items = {"CHG-001": make_proposal()}

    def get(self, change_id: str) -> Proposal | None:
        return self.items.get(change_id)

    def list(self, status: ProposalStatus | None = None) -> list[Proposal]:
        return [p for p in self.items.values() if status is None or p.status == status]

    def open_touching(self, article_id: str) -> list[Proposal]:
        return [p for p in self.items.values() if p.items[0].article_id == article_id]

    def set_status(self, change_id: str, status: ProposalStatus) -> None:
        self.items[change_id] = self.items[change_id].model_copy(update={"status": status})

    def update_item_article(
        self, change_id: str, article_id: str, new_article: Article
    ) -> Proposal:
        item = self.items[change_id].items[0].model_copy(update={"new_article": new_article})
        self.items[change_id] = self.items[change_id].model_copy(update={"items": [item]})
        return self.items[change_id]


class FakeChanges:
    """Duck-typed ChangeRepository."""

    def __init__(self) -> None:
        self.saved: dict[str, ProductChange] = {
            "CHG-001": ProductChange(
                change_id="CHG-001", source=ChangeSource.AUTO, description="desc"
            )
        }

    def get(self, change_id: str) -> ProductChange | None:
        return self.saved.get(change_id)

    def upsert(self, change: ProductChange) -> None:
        self.saved[change.change_id] = change

    def next_manual_id(self) -> str:
        return "MAN-001"


class FakeThreads:
    """Duck-typed ThreadRepository."""

    def __init__(self) -> None:
        self.read: list[str] = []
        self.listed_kinds: list[str] = []
        self.ensured: list[tuple[str, ThreadKind, str]] = []
        self.run_status = RunStatus.IDLE

    def ensure(self, thread_id: str, kind: ThreadKind, title: str) -> None:
        self.ensured.append((thread_id, kind, title))

    def list(self, kind: ThreadKind) -> list[Thread]:
        self.listed_kinds.append(str(kind))
        return [self._thread(kind)]

    def get(self, thread_id: str) -> Thread | None:
        return self._thread(ThreadKind.EDITOR) if thread_id == "CHG-001" else None

    def _thread(self, kind: ThreadKind) -> Thread:
        return Thread(
            thread_id="CHG-001",
            kind=kind,
            title="CHG-001",
            last_message_at="2026-01-02",
            last_read_at="2026-01-01",
            unread=True,
            run_status=self.run_status,
        )

    def mark_read(self, thread_id: str) -> None:
        self.read.append(thread_id)


class FakeRunner:
    """Duck-typed AgentRunner recording every call."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    async def message_editor(self, change_id: str, message: str, trigger: Trigger) -> str:
        self.calls.append(("message_editor", change_id, message, trigger))
        return "how can I help?"

    async def ask(self, session_id: str, message: str) -> str:
        self.calls.append(("ask", session_id, message))
        return "answer"

    async def messages(self, thread_id: str, kind: Any) -> list[ChatMessage]:
        return [
            ChatMessage(id="m1", role="user", content="hi"),
            ChatMessage(id="m2", role="assistant", content="line one\nline two"),
        ]

    def retry(self, thread: Thread) -> None:
        self.calls.append(("retry", thread.thread_id))

    def notify_accepted(self, change_id: str) -> None:
        self.calls.append(("accepted", change_id))

    def notify_rejected(self, change_id: str, reason: str | None) -> None:
        self.calls.append(("rejected", change_id, reason))

    async def aclose(self) -> None:
        self.calls.append(("aclose",))

    def notify_manual_edit(self, change_id: str, before: Article, after: Article) -> None:
        self.calls.append(("manual_edit", change_id, before, after))

    def start_change(self, change: ProductChange) -> None:
        self.calls.append(("start_change", change))


class FakeGaps:
    """Duck-typed GapService holding one gap, which shares its id with the fake proposal."""

    def __init__(self) -> None:
        self.gap = Gap(
            gap_id="CHG-001", created_at="2026-01-01", description="q", article_ids=["kb-001"]
        )

    def list(self) -> list[Gap]:
        return [self.gap]

    def active_for(self, article_ids: list[str]) -> list[Gap]:
        is_active = self.gap.status is GapStatus.ACTIVE
        return [self.gap] if is_active and set(article_ids) & set(self.gap.article_ids) else []

    def resolve(self, gap_id: str) -> Gap | None:
        if gap_id != self.gap.gap_id:
            return None
        self.gap = self.gap.model_copy(update={"status": GapStatus.RESOLVED})
        return self.gap


class FakeFeed:
    """Duck-typed ChangeFeedService."""

    def poll(self) -> list[str]:
        return ["CHG-009"]


@pytest.fixture
def container(tmp_path: Path) -> Container:
    """Container of fakes (cast to the real service types) with real preference memories."""
    db = SqliteDb(tmp_path / "db.sqlite")

    def build_memory(agent: AgentName) -> FeedbackMemory:
        return FeedbackMemory(db, agent, FakeListChatModel(responses=["- x"]), 1000)

    return Container(
        kb=cast(KbService, FakeKb()),
        search=cast(SearchService, FakeSearch()),
        proposals=cast(ProposalRepository, FakeProposals()),
        changes=cast(ChangeRepository, FakeChanges()),
        threads=cast(ThreadRepository, FakeThreads()),
        runner=cast(AgentRunner, FakeRunner()),
        feed=cast(ChangeFeedService, FakeFeed()),
        gaps=cast(GapService, FakeGaps()),
        memories={
            "kb_editor": build_memory("kb_editor"),
            "support_assistant": build_memory("support_assistant"),
        },
    )


@pytest.fixture
def client(container: Container) -> Iterator[TestClient]:
    """TestClient over an app built from the fake container."""

    async def factory() -> Container:
        return container

    with TestClient(create_app(factory)) as test_client:
        yield test_client

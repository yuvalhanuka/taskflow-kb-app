"""Fakes shared by the agent tests (no network, no real LLM)."""

from collections.abc import Iterable, Iterator, Sequence
from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatResult

from src.schemas import Article, Chunk, Gap


def make_article(article_id: str = "kb-001", version: int = 1, body: str = "old body") -> Article:
    """Build a live article."""
    return Article(
        id=article_id,
        title=f"Title {article_id}",
        category="Boards",
        tags=["a"],
        url=f"https://help.example/{article_id}",
        updated_at="2026-01-01",
        body=body,
        version=version,
    )


class FakeKb:
    """In-memory stand-in for KbService."""

    def __init__(self, live: dict[str, Article], retired: Sequence[str] = ()) -> None:
        self._live = live
        self._retired = list(retired)

    def latest_version(self, article_id: str) -> int | None:
        article = self._live.get(article_id)
        return article.version if article else None

    def article_versions(self, article_id: str) -> list[int]:
        if article_id in self._live:
            return list(range(1, self._live[article_id].version + 1))
        return [1] if article_id in self._retired else []

    def get_article(self, article_id: str, version: int | None = None) -> Article | None:
        article = self._live.get(article_id)
        if article is None or version not in (None, article.version):
            return None
        return article


class FakeSearch:
    """Records queries and returns one canned chunk."""

    def __init__(self) -> None:
        self.queries: list[str] = []

    def query(self, text: str) -> list[Chunk]:
        self.queries.append(text)
        chunk = Chunk(
            chunk_id="kb-001::0",
            article_id="kb-001",
            title="Title kb-001",
            category="Boards",
            tags=[],
            updated_at="2026-01-01",
            url="https://help.example/kb-001",
            text="Pro plan has 50,000 actions.",
        )
        return [chunk]


class FakeMemory:
    """Feedback memory holding a string and recording adds."""

    def __init__(self, content: str = "") -> None:
        self.content = content
        self.added: list[str] = []

    def read(self) -> str:
        return self.content

    def add(self, preferences: str) -> None:
        self.added.append(preferences)
        self.content += f"- {preferences}\n"


def make_gap(article_ids: list[str]) -> Gap:
    """Build an active gap."""
    return Gap(gap_id="GAP-001", created_at="", description="10 or 20?", article_ids=article_ids)


class FakeGaps:
    """Records flagged gaps and returns them for the articles they affect."""

    def __init__(self, active: Sequence[Gap] = ()) -> None:
        self.active = list(active)
        self.flagged: list[tuple[str, list[str]]] = []

    def flag(self, description: str, article_ids: list[str]) -> Gap:
        self.flagged.append((description, article_ids))
        return make_gap(article_ids)

    def active_for(self, article_ids: Iterable[str]) -> list[Gap]:
        wanted = set(article_ids)
        return [gap for gap in self.active if wanted.intersection(gap.article_ids)]


class ScriptedModel(GenericFakeChatModel):
    """Fake chat model that replays AI messages and records what it was sent."""

    seen: list[list[BaseMessage]] = []

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedModel":
        return self

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        self.seen.append(list(messages))
        return super()._generate(messages, *args, **kwargs)


def scripted_model(replies: Sequence[AIMessage]) -> ScriptedModel:
    """Create a ScriptedModel replaying the replies in order."""
    iterator: Iterator[AIMessage] = iter(replies)
    return ScriptedModel(messages=iterator, seen=[])


def tool_call(name: str, args: dict[str, Any], call_id: str = "call-1") -> AIMessage:
    """Build an AI message that calls one tool."""
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])

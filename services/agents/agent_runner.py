"""Runs the support assistant and the KB editor, persists chats and bridges sync callers."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine
from concurrent.futures import Future
from functools import partial
from typing import Any

from langchain_core.runnables import RunnableConfig

from services.agents.chat_messages import ChatMessage, to_chat_message
from services.changes.change_repository import ChangeRepository
from services.chat.thread_repository import RunStatus, Thread, ThreadKind, ThreadRepository
from src.general_utils.agent_types import AgentGraph
from src.kb_editor import prompts
from src.kb_editor.schemas import EditorContext
from src.schemas.article import Article
from src.schemas.product_change import ChangeSource, ProductChange
from src.schemas.proposal import Trigger

logger = logging.getLogger(__name__)

TITLE_MAX_CHARS = 60
_EDITABLE = ("title", "category", "tags", "body")
_START_EVENTS = {
    ChangeSource.AUTO: (prompts.NEW_CHANGE_EVENT, Trigger.AUTO),
    ChangeSource.MANUAL: (prompts.MANUAL_START_EVENT, Trigger.MANUAL),
    ChangeSource.GAP: (prompts.NEW_GAP_EVENT, Trigger.GAP),
}


def _log_failure(label: str, future: Future[Any]) -> None:
    """Log the exception of a failed scheduled run."""
    if not future.cancelled() and future.exception() is not None:
        logger.error("Scheduled agent run failed: %s", label, exc_info=future.exception())


def _retry_context(thread: Thread) -> EditorContext | None:
    """Rebuild the tool context of a thread's failed run."""
    if thread.kind is ThreadKind.ASSISTANT:
        return None
    return EditorContext(thread.thread_id, thread.run_trigger or Trigger.MANUAL)


def _format_fields(article: Article, names: list[str]) -> str:
    """Render some fields of an article, one per line."""
    values = article.model_dump()
    return "\n".join(f"{name}: {values[name]}" for name in names)


def _short(text: str) -> str:
    """Truncate text to a thread title."""
    return text[:TITLE_MAX_CHARS]


class AgentRunner:
    """Invokes the agents per chat thread; implements `EditorDispatcher`."""

    def __init__(
        self,
        support_assistant: AgentGraph,
        kb_editor: AgentGraph,
        threads: ThreadRepository,
        changes: ChangeRepository,
        *,
        recursion_limit: int = 1000,
        on_close: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        """Store collaborators.

        Args:
            on_close: Async cleanup (e.g. closing the checkpointer connection).
        """
        self._agents = {ThreadKind.ASSISTANT: support_assistant, ThreadKind.EDITOR: kb_editor}
        self._threads = threads
        self._changes = changes
        self._recursion_limit = recursion_limit
        self._on_close = on_close
        self._loop: asyncio.AbstractEventLoop | None = None
        self._locks: dict[str, asyncio.Lock] = {}

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Set the event loop on which sync `notify_*` calls schedule their runs."""
        self._loop = loop

    async def aclose(self) -> None:
        """Release resources such as the checkpointer connection."""
        if self._on_close is not None:
            await self._on_close()

    async def ask(self, session_id: str, message: str) -> str:
        """Send a user question to the support assistant."""
        self._threads.ensure(session_id, ThreadKind.ASSISTANT, _short(message))
        return await self._converse(ThreadKind.ASSISTANT, session_id, message, None)

    async def message_editor(self, change_id: str, message: str, trigger: Trigger) -> str:
        """Send a message to the KB editor thread of a change.

        Args:
            message: The text, a user message or an `[event]` message.
            trigger: What caused this invocation; stored on proposals it writes.
        """
        self._ensure_editor_thread(change_id)
        context = EditorContext(change_id, trigger)
        return await self._converse(ThreadKind.EDITOR, change_id, message, context)

    def retry(self, thread: Thread) -> None:
        """Schedule a run that continues a failed one from its last checkpoint."""
        self._threads.start_run(thread.thread_id, thread.run_trigger)
        self._schedule(self._resume(thread), f"{thread.thread_id} retry")

    async def messages(self, thread_id: str, kind: ThreadKind) -> list[ChatMessage]:
        """Read a thread's visible messages from the checkpointer."""
        state = await self._agents[kind].aget_state(self._run_config(thread_id))
        stored = state.values.get("messages", []) if state.values else []
        converted = map(to_chat_message, stored)
        return [message for message in converted if message is not None]

    def start_change(self, change: ProductChange) -> None:
        """Schedule the KB editor run that starts a new change, according to its source."""
        template, trigger = _START_EVENTS[change.source]
        text = template.format(change_id=change.change_id, change_json=change.model_dump_json())
        self._schedule_event(change.change_id, text, trigger)

    def notify_article_changed(self, change_id: str, article_ids: list[str]) -> None:
        """Schedule a run asking the agent to adjust its proposal."""
        text = prompts.ARTICLE_CHANGED_EVENT.format(article_ids=", ".join(article_ids))
        self._schedule_event(change_id, text, Trigger.ARTICLE_UPDATE)

    def notify_rejected(self, change_id: str, reason: str | None) -> None:
        """Schedule a run asking the agent to learn from a rejection."""
        text = prompts.REJECTED_EVENT.format(reason=f" (reason: {reason})" if reason else "")
        self._schedule_event(change_id, text, Trigger.MANUAL)

    def notify_accepted(self, change_id: str) -> None:
        """Schedule a run asking the agent to learn from an approval."""
        self._schedule_event(change_id, prompts.ACCEPTED_EVENT, Trigger.MANUAL)

    def notify_manual_edit(self, change_id: str, before: Article, after: Article) -> None:
        """Tell the agent every field a reviewer edited; an edit that changed nothing is skipped."""
        edited = [name for name in _EDITABLE if getattr(before, name) != getattr(after, name)]
        if not edited:
            return
        text = prompts.MANUAL_EDIT_EVENT.format(
            article_id=after.id,
            before=_format_fields(before, edited),
            after=_format_fields(after, edited),
        )
        self._schedule_event(change_id, text, Trigger.MANUAL)

    def _ensure_editor_thread(self, change_id: str) -> None:
        """Create the change thread with a title taken from the product change."""
        change = self._changes.get(change_id)
        title = (change.title or change.description or change_id) if change else change_id
        self._threads.ensure(change_id, ThreadKind.EDITOR, _short(title))

    def _run_config(self, thread_id: str) -> RunnableConfig:
        """Build the invoke config for a thread."""
        return {"configurable": {"thread_id": thread_id}, "recursion_limit": self._recursion_limit}

    async def _converse(
        self, kind: ThreadKind, thread_id: str, text: str, context: EditorContext | None
    ) -> str:
        """Send a message to the agent, serialized per thread, finishing a failed run first."""
        async with self._lock(thread_id):
            await self._finish_failed_run(thread_id)
            payload = {"messages": [{"role": "user", "content": text}]}
            return await self._invoke(kind, thread_id, payload, context)

    async def _resume(self, thread: Thread) -> str:
        """Continue a failed run from its last checkpoint, serialized per thread."""
        async with self._lock(thread.thread_id):
            return await self._invoke(thread.kind, thread.thread_id, None, _retry_context(thread))

    async def _finish_failed_run(self, thread_id: str) -> None:
        """Complete a failed run, if any, before a new message is sent.

        When it fails again the new message is still sent: the history is repaired on every
        model call, so the unfinished run cannot block the thread.

        Args:
            thread_id: Thread id; the caller holds its lock.
        """
        thread = self._threads.get(thread_id)
        if thread is None or thread.run_status is not RunStatus.FAILED:
            return
        try:
            await self._invoke(thread.kind, thread_id, None, _retry_context(thread))
        except Exception:
            logger.warning("Could not finish the failed run of %s", thread_id, exc_info=True)

    def _lock(self, thread_id: str) -> asyncio.Lock:
        """Return the lock that serializes a thread's runs."""
        return self._locks.setdefault(thread_id, asyncio.Lock())

    async def _invoke(
        self,
        kind: ThreadKind,
        thread_id: str,
        payload: dict[str, Any] | None,
        context: EditorContext | None,
    ) -> str:
        """Run the agent once and record whether it succeeded.

        Args:
            thread_id: Thread id; the caller holds its lock.
            payload: New input, or None to continue from the last checkpoint.
        """
        trigger = context.trigger if context else None
        self._threads.start_run(thread_id, trigger)
        try:
            result = await self._agents[kind].ainvoke(
                payload, config=self._run_config(thread_id), context=context
            )
        except Exception:
            self._threads.finish_run(thread_id, RunStatus.FAILED)
            raise
        self._threads.finish_run(thread_id, RunStatus.IDLE)
        return str(result["messages"][-1].text).strip()

    def _schedule_event(self, change_id: str, text: str, trigger: Trigger) -> None:
        """Run an `[event]` message on the bound loop from any thread."""
        self._schedule(self.message_editor(change_id, text, trigger), f"{change_id} {text[:40]}")

    def _schedule(self, coroutine: Coroutine[Any, Any, Any], label: str) -> None:
        """Schedule a coroutine on the bound loop, logging failures."""
        if self._loop is None:
            coroutine.close()
            logger.error("Cannot schedule '%s': no event loop bound", label)
            return
        future = asyncio.run_coroutine_threadsafe(coroutine, self._loop)
        future.add_done_callback(partial(_log_failure, label))

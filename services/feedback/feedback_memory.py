"""Persistent preference memory with LLM compaction."""

import logging
import threading

import tiktoken
from langchain_core.language_models import BaseChatModel

from services.shared.sqlite import Params, SqliteDb
from services.shared.time_utils import utc_now_iso
from src.general_utils.llm import build_chat_model
from src.schemas import AgentName, Preference
from src.schemas.config import config

logger = logging.getLogger(__name__)

ENCODING_NAME = "cl100k_base"
SUMMARIZE_PROMPT = (
    "Rewrite these preferences as a concise, de-duplicated markdown bullet "
    "list. Keep every distinct preference, one '- ' bullet per line, no other text.\n\n"
    "{preferences}"
)
_TABLE = """CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL,
    preference TEXT NOT NULL,
    created_at TEXT NOT NULL
)"""
_INSERT = "INSERT INTO feedback (agent, preference, created_at) VALUES (?, ?, ?)"


class FeedbackMemory:
    """Learned preferences of one agent, summarized when they grow too large."""

    def __init__(
        self, db: SqliteDb, agent: AgentName, summarizer: BaseChatModel, threshold_tokens: int
    ) -> None:
        """Create the memory of `agent`, summarized above `threshold_tokens`."""
        self._db = db
        self._agent = agent
        self._summarizer = summarizer
        self._threshold = threshold_tokens
        self._encoding = tiktoken.get_encoding(ENCODING_NAME)
        self._lock = threading.Lock()
        db.write(_TABLE)

    def read(self) -> str:
        """Return the preferences as a bullet list, or an empty string if there are none."""
        return "".join(f"- {entry.preference}\n" for entry in self.entries())

    def entries(self) -> list[Preference]:
        """Return the stored preferences, oldest first."""
        rows = self._db.query_all(
            "SELECT id, preference, created_at FROM feedback WHERE agent = ? ORDER BY id",
            (self._agent,),
        )
        return [Preference.model_validate(dict(row)) for row in rows]

    def add(self, preference: str) -> None:
        """Save a preference, and summarize all of them when they exceed the threshold."""
        with self._lock:
            self._db.write(_INSERT, (self._agent, preference.strip(), utc_now_iso()))
            content = self.read()
            if len(self._encoding.encode(content)) > self._threshold:
                self._compact(content)

    def update(self, preference_id: int, preference: str) -> bool:
        """Rewrite one preference; False when the agent has no such preference."""
        return self._change_one(
            "UPDATE feedback SET preference = ? WHERE id = ? AND agent = ?",
            (preference.strip(), preference_id, self._agent),
        )

    def delete(self, preference_id: int) -> bool:
        """Forget one preference; False when the agent has no such preference."""
        return self._change_one(
            "DELETE FROM feedback WHERE id = ? AND agent = ?", (preference_id, self._agent)
        )

    def _change_one(self, sql: str, params: Params) -> bool:
        """Run a change of one row, never during a summary, and tell if the row existed."""
        with self._lock, self._db.transaction() as connection:
            return connection.execute(sql, params).rowcount == 1

    def _compact(self, content: str) -> None:
        """Replace the rows with the model's summary; keep them if it fails or returns nothing."""
        logger.info("Feedback memory above %d tokens; summarizing", self._threshold)
        try:
            reply = self._summarizer.invoke(SUMMARIZE_PROMPT.format(preferences=content))
        except Exception:
            logger.exception("Could not summarize the %s memory", self._agent)
            return
        bullets = (line.strip().removeprefix("- ").strip() for line in reply.text.splitlines())
        preferences = [bullet for bullet in bullets if bullet]
        if preferences:
            self._replace(preferences)

    def _replace(self, preferences: list[str]) -> None:
        """Replace every stored preference of the agent in one transaction."""
        now = utc_now_iso()
        with self._db.transaction() as connection:
            connection.execute("DELETE FROM feedback WHERE agent = ?", (self._agent,))
            connection.executemany(_INSERT, [(self._agent, item, now) for item in preferences])


def build_feedback_memory(db: SqliteDb, agent: AgentName) -> FeedbackMemory:
    """Create one agent's memory, summarized by the utility model."""
    summarizer = build_chat_model(config.models.utility)
    return FeedbackMemory(db, agent, summarizer, config.feedback.summarize_threshold_tokens)

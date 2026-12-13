"""Converts stored agent messages to the chat messages shown in the UI."""

from typing import Literal

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from pydantic import BaseModel

from src.kb_editor.prompts import EVENT_PREFIX

SUMMARY_SOURCE_KEY = "lc_source"


class ChatMessage(BaseModel):
    """A chat message as shown in the UI."""

    id: str | None = None
    role: Literal["user", "assistant", "event"]
    content: str


def to_chat_message(message: BaseMessage) -> ChatMessage | None:
    """Map a stored LangChain message to a UI message.

    Returns:
        The UI message, or None for tool, system, summary and empty messages.
    """
    text = str(message.text).strip()
    if not text or message.additional_kwargs.get(SUMMARY_SOURCE_KEY) == "summarization":
        return None
    if isinstance(message, AIMessage):
        return ChatMessage(id=message.id, role="assistant", content=text)
    if not isinstance(message, HumanMessage):
        return None
    if text.startswith(EVENT_PREFIX):
        event = text.removeprefix(EVENT_PREFIX).strip()
        return ChatMessage(id=message.id, role="event", content=event)
    return ChatMessage(id=message.id, role="user", content=text)

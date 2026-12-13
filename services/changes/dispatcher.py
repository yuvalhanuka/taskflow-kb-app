"""Protocol implemented by the agents layer to react to changes."""

from typing import Protocol

from src.schemas import ProductChange


class EditorDispatcher(Protocol):
    """Starts and notifies the KB editor without coupling services to it."""

    def start_change(self, change: ProductChange) -> None:
        """Ask the agent to create a proposal for a new product change."""
        ...

    def notify_article_changed(self, change_id: str, article_ids: list[str]) -> None:
        """Tell the agent that articles touched by an open proposal changed."""
        ...

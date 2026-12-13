"""Manual product-change endpoint."""

from datetime import UTC, datetime

from fastapi import APIRouter

from api.dependencies import ContainerDep
from api.schemas import ManualChangeResponse
from services.chat.thread_repository import ThreadKind
from src.schemas import ChangeSource, ProductChange

router = APIRouter(prefix="/changes", tags=["changes"])


def _empty_manual_change(change_id: str) -> ProductChange:
    """Build an empty manual change published today (UTC)."""
    return ProductChange(
        change_id=change_id,
        source=ChangeSource.MANUAL,
        published_at=datetime.now(UTC).date().isoformat(),
        description="",
    )


@router.post("")
def create_manual_change(
    container: ContainerDep,
) -> ManualChangeResponse:
    """Open an empty MAN-xxx change and start its chat with the KB editor in the background."""
    change = _empty_manual_change(container.changes.next_manual_id())
    container.changes.upsert(change)
    container.threads.ensure(change.change_id, ThreadKind.EDITOR, change.change_id)
    container.runner.start_change(change)
    return ManualChangeResponse(change_id=change.change_id)

"""Knowledge-gap endpoints."""

from fastapi import APIRouter

from api.container import Container
from api.dependencies import ContainerDep, get_or_404
from api.schemas import GapView
from src.schemas import Gap

router = APIRouter(prefix="/gaps", tags=["gaps"])


def _view(container: Container, gap: Gap) -> GapView:
    """Combine a gap with the status of its proposal, if it has one."""
    proposal = container.proposals.get(gap.gap_id)
    return GapView(gap=gap, proposal_status=proposal.status if proposal else None)


@router.get("")
def list_gaps(container: ContainerDep) -> list[GapView]:
    """List every gap, newest first."""
    return [_view(container, gap) for gap in container.gaps.list()]


@router.post("/{gap_id}/resolve")
def resolve_gap(gap_id: str, container: ContainerDep) -> GapView:
    """Mark a gap as resolved; its proposal is not changed.

    Raises:
        HTTPException: 404 when the gap does not exist.
    """
    return _view(container, get_or_404(container.gaps.resolve(gap_id), f"Gap {gap_id} not found"))

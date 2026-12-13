"""Proposal review endpoints."""

import threading

from fastapi import APIRouter, HTTPException

from api.container import Container
from api.dependencies import ContainerDep, apply_or_500, get_or_404
from api.schemas import ArticleEdit, ProposalView, RejectRequest
from src.schemas import Article, KbVersion, Proposal, ProposalStatus

router = APIRouter(prefix="/proposals", tags=["proposals"])

_decision_lock = threading.Lock()


def _get_proposal(container: Container, change_id: str) -> Proposal:
    """Load a proposal.

    Raises:
        HTTPException: 404 when the proposal does not exist.
    """
    return get_or_404(container.proposals.get(change_id), f"Proposal {change_id} not found")


def _require_open(proposal: Proposal, allow_conflict: bool = False) -> None:
    """Ensure a proposal can still be reviewed.

    Raises:
        HTTPException: 409 when the proposal is closed or in conflict.
    """
    if proposal.status != ProposalStatus.OPEN:
        raise HTTPException(status_code=409, detail=f"Proposal is {proposal.status.value}")
    if proposal.conflict and not allow_conflict:
        raise HTTPException(status_code=409, detail="Proposal has a conflict; wait for update")


def _view(container: Container, proposal: Proposal) -> ProposalView:
    """Combine a proposal with its product change."""
    return ProposalView(proposal=proposal, change=container.changes.get(proposal.change_id))


def _editable_article(proposal: Proposal, article_id: str) -> Article:
    """Find the "after" article of a proposal item.

    Raises:
        HTTPException: 404 when there is no editable item for the article.
    """
    for item in proposal.items:
        if item.article_id == article_id and item.new_article is not None:
            return item.new_article
    raise HTTPException(status_code=404, detail=f"No editable item for {article_id}")


@router.get("")
def list_proposals(
    container: ContainerDep, status: ProposalStatus | None = None
) -> list[ProposalView]:
    """List proposals (optionally by status) with their product changes."""
    return [_view(container, p) for p in container.proposals.list(status)]


@router.get("/{change_id}")
def get_proposal(change_id: str, container: ContainerDep) -> ProposalView:
    """Return one proposal with its product change.

    Raises:
        HTTPException: 404 when the proposal does not exist.
    """
    return _view(container, _get_proposal(container, change_id))


@router.put("/{change_id}/items/{article_id}")
def edit_item(
    change_id: str, article_id: str, edit: ArticleEdit, container: ContainerDep
) -> Proposal:
    """Edit the 'after' text of one item and tell the agent about it.

    Raises:
        HTTPException: 404 or 409 when the proposal or item cannot be edited.
    """
    proposal = _get_proposal(container, change_id)
    _require_open(proposal, allow_conflict=True)
    before = _editable_article(proposal, article_id)
    edited = edit.apply_to(before)
    updated = container.proposals.update_item_article(change_id, article_id, edited)
    container.runner.notify_manual_edit(change_id, before, edited)
    return updated


@router.post("/{change_id}/approve")
def approve(change_id: str, container: ContainerDep) -> KbVersion:
    """Apply every item of an open, conflict-free proposal and notify the agent.

    Decisions run one at a time, so two approvals at once cannot publish a proposal twice.

    Raises:
        HTTPException: 404, 409 or 500 when the proposal cannot be applied.
    """
    with _decision_lock:
        proposal = _get_proposal(container, change_id)
        _require_open(proposal)
        version = apply_or_500(container, proposal.items, change_id)
        container.proposals.set_status(change_id, ProposalStatus.APPROVED)
    container.runner.notify_accepted(change_id)
    return version


@router.post("/{change_id}/reject")
def reject(change_id: str, body: RejectRequest, container: ContainerDep) -> Proposal:
    """Reject an open, conflict-free proposal and notify the agent.

    Raises:
        HTTPException: 404 or 409 when the proposal cannot be rejected.
    """
    with _decision_lock:
        _require_open(_get_proposal(container, change_id))
        container.proposals.set_status(change_id, ProposalStatus.REJECTED)
    container.runner.notify_rejected(change_id, body.reason)
    return _get_proposal(container, change_id)

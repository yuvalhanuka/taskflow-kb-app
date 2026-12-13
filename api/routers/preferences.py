"""Endpoints to read and change what each agent learned."""

from fastapi import APIRouter, HTTPException

from api.dependencies import ContainerDep
from api.schemas import PreferenceRequest
from src.schemas import AgentName, Preference

router = APIRouter(prefix="/preferences/{agent}", tags=["preferences"])


def _ensure_found(found: bool, preference_id: int) -> None:
    """Raise HTTP 404 when the changed preference did not exist."""
    if not found:
        raise HTTPException(status_code=404, detail=f"Preference {preference_id} not found")


@router.get("")
def list_preferences(agent: AgentName, container: ContainerDep) -> list[Preference]:
    """List the preferences of one agent, oldest first."""
    return container.memories[agent].entries()


@router.post("", status_code=204)
def add_preference(agent: AgentName, request: PreferenceRequest, container: ContainerDep) -> None:
    """Save a new preference."""
    container.memories[agent].add(request.preference)


@router.put("/{preference_id}", status_code=204)
def update_preference(
    agent: AgentName, preference_id: int, request: PreferenceRequest, container: ContainerDep
) -> None:
    """Rewrite one preference."""
    _ensure_found(
        container.memories[agent].update(preference_id, request.preference), preference_id
    )


@router.delete("/{preference_id}", status_code=204)
def delete_preference(agent: AgentName, preference_id: int, container: ContainerDep) -> None:
    """Forget one preference."""
    _ensure_found(container.memories[agent].delete(preference_id), preference_id)

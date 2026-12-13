"""Knowledge-base endpoints."""

from fastapi import APIRouter

from api.dependencies import ContainerDep
from src.schemas import KbVersion

router = APIRouter(prefix="/kb", tags=["kb"])


@router.get("/version")
def get_kb_version(container: ContainerDep) -> KbVersion:
    """Return the latest KB version."""
    return container.kb.latest_kb()

"""Helpers shared by the routers."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from api.container import Container
from services.kb.kb_service import KbApplyError
from src.schemas import ArticleChange, KbVersion


def get_container(request: Request) -> Container:
    """Return the container stored on the application state."""
    container: Container = request.app.state.container
    return container


ContainerDep = Annotated[Container, Depends(get_container)]


def get_or_404[T](value: T | None, detail: str) -> T:
    """Return a looked-up value or raise HTTP 404."""
    if value is None:
        raise HTTPException(status_code=404, detail=detail)
    return value


def apply_or_500(
    container: Container, changes: list[ArticleChange], source_change_id: str | None = None
) -> KbVersion:
    """Apply article changes through the KB service, mapping failures to HTTP 500.

    Raises:
        HTTPException: 500 when the KB service reports an apply failure.
    """
    try:
        return container.kb.apply(changes, source_change_id)
    except KbApplyError as error:
        raise HTTPException(status_code=500, detail=f"KB apply failed: {error}") from error

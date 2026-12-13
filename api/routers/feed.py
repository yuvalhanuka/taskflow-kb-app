"""Manual trigger of the changelog feed."""

import logging

import httpx
from fastapi import APIRouter, HTTPException

from api.dependencies import ContainerDep

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/feed", tags=["feed"])


@router.post("/poll")
def poll_feed(container: ContainerDep) -> list[str]:
    """Poll the changelog now and return ids of the newly started changes.

    Raises:
        HTTPException: 502 when the changelog cannot be read.
    """
    try:
        return container.feed.poll()
    except (httpx.HTTPError, ValueError) as error:
        logger.exception("Could not read the changelog")
        raise HTTPException(status_code=502, detail="Couldn’t read the changelog.") from error

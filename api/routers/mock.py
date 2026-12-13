"""Mock product changelog served from the seed CSV."""

from fastapi import APIRouter

from services.changes.change_feed_service import load_changelog_csv
from src.schemas.config import config

router = APIRouter(prefix="/mock", tags=["mock"])


@router.get("/changelog")
def get_changelog() -> list[dict[str, str]]:
    """Return the seed changelog rows."""
    return load_changelog_csv(config.paths.seed_changes)

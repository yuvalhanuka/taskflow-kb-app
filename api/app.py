"""FastAPI application factory, lifespan and feed scheduler."""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from api.container import Container, build_container
from api.routers import articles, changes, feed, gaps, kb, mock, preferences, proposals, threads
from services.changes.change_feed_service import ChangeFeedService
from src.schemas.config import PROJECT_ROOT, config

logger = logging.getLogger(__name__)

WEB_DIR = PROJECT_ROOT / "web"

UNEXPECTED_ERROR = "Something went wrong on the server. Please try again."


class WebFiles(StaticFiles):
    """Web UI files that the browser must revalidate, so an update shows up right away."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        """Serve a file that is cached only after checking it is still current."""
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


ContainerFactory = Callable[[], Awaitable[Container]]


def _start_scheduler(feed_service: ChangeFeedService) -> BackgroundScheduler:
    """Poll the changelog shortly after startup, and then on the configured interval.

    The first poll waits because the changelog is served by this same app.
    """
    scheduler = BackgroundScheduler()
    first_poll = datetime.now(UTC) + timedelta(seconds=config.feed.startup_delay_seconds)
    scheduler.add_job(
        feed_service.poll,
        "interval",
        hours=config.feed.interval_hours,
        next_run_time=first_poll,
    )
    scheduler.start()
    logger.info("Feed scheduler started (every %s h)", config.feed.interval_hours)
    return scheduler


async def _shutdown(container: Container, scheduler: BackgroundScheduler | None) -> None:
    """Stop the scheduler and release the runner resources."""
    if scheduler is not None:
        scheduler.shutdown(wait=False)
    await container.runner.aclose()
    logger.info("Shutdown complete")


def _make_lifespan(
    factory: ContainerFactory, with_scheduler: bool
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    """Create the application lifespan."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Build the container on startup and release it on shutdown."""
        container = await factory()
        app.state.container = container
        scheduler = _start_scheduler(container.feed) if with_scheduler else None
        yield
        await _shutdown(container, scheduler)

    return lifespan


async def _unexpected_error(request: Request, error: Exception) -> JSONResponse:
    """Answer an unexpected error with a readable message; the server logs the details."""
    return JSONResponse(status_code=500, content={"detail": UNEXPECTED_ERROR})


def create_app(container_factory: ContainerFactory | None = None) -> FastAPI:
    """Create the FastAPI application.

    Args:
        container_factory: Builds the service container (async). When omitted the
            real services and the feed scheduler are used; tests pass a factory of fakes.
    """
    lifespan = _make_lifespan(container_factory or build_container, container_factory is None)
    app = FastAPI(title="Knowledge Brain API", lifespan=lifespan)
    app.add_exception_handler(Exception, _unexpected_error)
    for module in (articles, gaps, preferences, kb, proposals, changes, threads, mock, feed):
        app.include_router(module.router)
    app.mount("/ui", WebFiles(directory=WEB_DIR, html=True), name="ui")
    return app

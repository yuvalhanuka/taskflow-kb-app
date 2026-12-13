"""Run many LLM calls with bounded concurrency."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence

from src.schemas.config import config

logger = logging.getLogger(__name__)


async def run_all[ItemT, ResultT](
    items: Sequence[ItemT], action: Callable[[ItemT], Awaitable[ResultT]]
) -> list[ResultT]:
    """Apply an async action to every item; log and skip the ones that fail."""
    limit = asyncio.Semaphore(config.evals.max_concurrency)

    async def run_one(item: ItemT) -> ResultT:
        async with limit:
            return await action(item)

    outcomes = await asyncio.gather(*map(run_one, items), return_exceptions=True)
    results: list[ResultT] = []
    for item, outcome in zip(items, outcomes, strict=True):
        if isinstance(outcome, BaseException):
            logger.error("Failed, left out of the averages: %s", item, exc_info=outcome)
        else:
            results.append(outcome)
    return results

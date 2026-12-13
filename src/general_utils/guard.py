"""Shared error guard for agent tools."""

import logging
import sqlite3
from collections.abc import Callable

import httpx

logger = logging.getLogger(__name__)

TEMPORARY_ERRORS = (TimeoutError, ConnectionError, httpx.TransportError, sqlite3.OperationalError)
TEMPORARY_STATUSES = {408, 429, 500, 502, 503, 504}

REFUSED_HINT = "Retrying the same call will not help; change the request to fix this reason."
TEMPORARY_HINT = "This looks temporary: retrying the same call once may help."
PERMANENT_HINT = "Retrying will not help; go on without it and tell the user what is missing."


def is_temporary(error: BaseException) -> bool:
    """Tell whether the same call may work later: a timeout, a lost connection or a busy service.

    The cause is checked too, because model clients wrap network errors in their own types.
    """
    return (
        isinstance(error, TEMPORARY_ERRORS)
        or isinstance(error.__cause__, TEMPORARY_ERRORS)
        or getattr(error, "status_code", None) in TEMPORARY_STATUSES
    )


def _describe(name: str, outcome: str, error: Exception, hint: str) -> str:
    """Write the error the agent reads: what went wrong, then what to do next."""
    return f"{name} {outcome}: {str(error).rstrip('.')}. {hint}"


def guard_tool(
    name: str, action: Callable[[], str], refusals: tuple[type[Exception], ...] = ()
) -> str:
    """Run a tool action, converting any failure into an error string for the agent.

    Args:
        refusals: Exception types that are expected refusals (reported without a stack trace).

    Returns:
        The action result, or what went wrong and whether retrying would help.
    """
    try:
        return action()
    except refusals as error:
        return _describe(name, "rejected", error, REFUSED_HINT)
    except Exception as error:
        logger.exception("%s failed", name)
        hint = TEMPORARY_HINT if is_temporary(error) else PERMANENT_HINT
        return _describe(name, "failed", error, hint)

"""Precision and recall of retrieved articles."""

from collections.abc import Sequence


def precision(retrieved: Sequence[str], relevant: Sequence[str]) -> float:
    """Compute the share of retrieved articles that are relevant.

    Returns:
        A value from 0 to 1; 0 when nothing was retrieved.
    """
    return len(set(retrieved) & set(relevant)) / len(retrieved) if retrieved else 0.0


def recall(retrieved: Sequence[str], relevant: Sequence[str]) -> float:
    """Compute the share of relevant articles that were retrieved."""
    return len(set(retrieved) & set(relevant)) / len(relevant)

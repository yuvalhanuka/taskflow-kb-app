"""Judge bias against reference scores and judge variance across rounds."""

from collections.abc import Iterable
from statistics import fmean, stdev

ScorePair = tuple[float | None, float | None]


def mean_absolute_error(pairs: Iterable[ScorePair]) -> float | None:
    """Average |reference - judge| over all question and round pairs.

    Args:
        pairs: (reference score, judge score); pairs with a missing side are skipped.

    Returns:
        The MAE, or None when no pair is complete.
    """
    errors = [abs(a - b) for a, b in pairs if a is not None and b is not None]
    return fmean(errors) if errors else None


def mean_round_sd(rounds_by_question: Iterable[list[float | None]]) -> float | None:
    """Average, over questions, the sample SD of the judge's scores across rounds.

    Returns:
        The mean SD, or None when no question has two or more scores.
    """
    present = [[score for score in rounds if score is not None] for rounds in rounds_by_question]
    deviations = [stdev(scores) for scores in present if len(scores) > 1]
    return fmean(deviations) if deviations else None

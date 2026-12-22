"""Percentile and summary statistics (pure Python).

Two percentile methods are supported:

* ``nearest-rank`` (default): for n sorted values and percentile p (0 < p <= 100),
  the rank is ceil(p / 100 * n) and the result is the value at that rank (1-based).
  Every reported percentile is an actually observed duration.
* ``linear``: linear interpolation between the two neighbouring order statistics
  at position (n - 1) * p / 100, the same method NumPy uses by default.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

from .models import Sample, Stats

PERCENTILE_METHODS = ("nearest-rank", "linear")


def percentile(values: Sequence[float], p: float, method: str = "nearest-rank") -> float:
    """Percentile value. p is 0-100; method is nearest-rank or linear."""
    if not values:
        raise ValueError("percentile of an empty sequence")
    if not 0 <= p <= 100:
        raise ValueError(f"percentile must be between 0 and 100, got {p}")
    if method not in PERCENTILE_METHODS:
        raise ValueError(f"percentile method must be one of {PERCENTILE_METHODS}, got {method!r}")
    ordered = sorted(values)
    if method == "nearest-rank":
        if p == 0:
            return ordered[0]
        rank = math.ceil(p / 100.0 * len(ordered))
        return ordered[min(max(rank, 1), len(ordered)) - 1]
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * p / 100.0
    lower = math.floor(position)
    upper = math.ceil(position)
    fraction = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def compute_stats(samples: Iterable[Sample], *, method: str = "nearest-rank") -> Stats:
    items = list(samples)
    count = len(items)
    errors = sum(1 for s in items if not s.ok)
    if count == 0:
        return Stats(0, 0, 0.0, 0.0, None, None, None, None, None, None, None)
    durations = [s.duration_ms for s in items]
    error_rate = errors / count
    return Stats(
        count=count,
        errors=errors,
        error_rate=error_rate,
        availability=1.0 - error_rate,
        min_ms=min(durations),
        avg_ms=sum(durations) / count,
        p50_ms=percentile(durations, 50, method),
        p90_ms=percentile(durations, 90, method),
        p95_ms=percentile(durations, 95, method),
        p99_ms=percentile(durations, 99, method),
        max_ms=max(durations),
    )


def group_by_endpoint(samples: Iterable[Sample]) -> dict[str, list[Sample]]:
    groups: dict[str, list[Sample]] = {}
    for s in samples:
        groups.setdefault(s.endpoint, []).append(s)
    return groups

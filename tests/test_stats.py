from __future__ import annotations

import pytest

from pytest_sla import (
    Sample,
    SLABudget,
    SLAConfigError,
    compute_stats,
    percentile,
)


def test_nearest_rank_percentiles() -> None:
    values = list(range(1, 101))  # 1..100
    assert percentile(values, 50) == 50
    assert percentile(values, 90) == 90
    assert percentile(values, 95) == 95
    assert percentile(values, 99) == 99
    assert percentile(values, 100) == 100
    assert percentile(values, 0) == 1
    assert percentile([7.0], 95) == 7.0
    assert percentile([5, 1, 3], 50) == 3  # unsorted input
    assert percentile([1, 2, 3, 4], 50) == 2


def test_percentile_errors() -> None:
    with pytest.raises(ValueError):
        percentile([], 50)
    with pytest.raises(ValueError):
        percentile([1], 101)


def test_compute_stats() -> None:
    samples = [Sample("a", float(v)) for v in range(1, 11)]
    samples.append(Sample("a", 100.0, ok=False, status_code=500))
    s = compute_stats(samples)
    assert s.count == 11 and s.errors == 1
    assert s.error_rate == pytest.approx(1 / 11)
    assert s.availability == pytest.approx(10 / 11)
    assert s.min_ms == 1.0 and s.max_ms == 100.0
    assert s.avg_ms == pytest.approx((sum(range(1, 11)) + 100) / 11)
    assert s.p50_ms == 6.0
    assert s.p99_ms == 100.0


def test_linear_interpolation_percentiles() -> None:
    values = [1, 2, 3, 4]
    assert percentile(values, 50, method="linear") == pytest.approx(2.5)
    assert percentile(values, 95, method="linear") == pytest.approx(3.85)
    assert percentile(values, 0, method="linear") == 1
    assert percentile(values, 100, method="linear") == 4
    assert percentile([7.0], 95, method="linear") == 7.0
    assert percentile([5, 1, 3], 50, method="linear") == pytest.approx(3.0)
    with pytest.raises(ValueError, match="percentile method"):
        percentile(values, 50, method="bogus")


def test_compute_stats_linear_method() -> None:
    samples = [Sample("a", float(v)) for v in (1, 2, 3, 4)]
    stats = compute_stats(samples, method="linear")
    assert stats.p50_ms == pytest.approx(2.5)
    assert stats.p95_ms == pytest.approx(3.85)
    # the default stays nearest-rank
    assert compute_stats(samples).p50_ms == 2.0


def test_compute_stats_empty() -> None:
    s = compute_stats([])
    assert s.count == 0 and s.p95_ms is None and s.availability == 0.0


def test_budget_validation() -> None:
    with pytest.raises(SLAConfigError):
        SLABudget(p95_ms=-1)
    with pytest.raises(SLAConfigError):
        SLABudget(max_error_rate=1.5)
    with pytest.raises(SLAConfigError):
        SLABudget(min_availability=-0.1)
    with pytest.raises(SLAConfigError):
        SLABudget(min_samples=-1)
    with pytest.raises(SLAConfigError, match="Unknown SLA budget"):
        SLABudget.from_mapping({"p42_ms": 1})
    b = SLABudget.from_mapping({"p95_ms": 10, "max_ms": None})
    assert b.p95_ms == 10 and b.thresholds() == {"p95_ms": 10.0}
    assert SLABudget().is_empty()

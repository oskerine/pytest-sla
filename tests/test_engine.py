from __future__ import annotations

from collections.abc import Iterator

import pytest

from pytest_sla import (
    RegistryError,
    Sample,
    SLABudget,
    Stats,
    evaluate,
    evaluators,
    format_breaches,
    register_evaluator,
    register_reporter,
    reporters,
)


@pytest.fixture(autouse=True)
def restore() -> Iterator[None]:
    ev = list(evaluators)
    rp = list(reporters)
    yield
    for i in evaluators.ids():
        if evaluators.get(i) not in ev:
            evaluators.unregister(i)
    for i in reporters.ids():
        if reporters.get(i) not in rp:
            reporters.unregister(i)


def samples(endpoint: str, durations: list[float], failed: int = 0) -> list[Sample]:
    out = [Sample(endpoint, d) for d in durations]
    for i in range(failed):
        out[i] = Sample(endpoint, durations[i], ok=False, status_code=500)
    return out


def test_builtin_evaluators_registered() -> None:
    assert evaluators.ids() == [
        "p50_ms",
        "p90_ms",
        "p95_ms",
        "p99_ms",
        "max_ms",
        "avg_ms",
        "max_error_rate",
        "min_availability",
        "min_samples",
    ]
    assert reporters.ids() == ["terminal", "json", "markdown"]


def test_pass_within_budget() -> None:
    r = evaluate("t", samples("a", [10, 20, 30]), SLABudget(p95_ms=50, max_ms=100))
    assert r.passed and r.verdict == "pass"


def test_latency_breach() -> None:
    r = evaluate("t", samples("a", [10, 20, 300]), SLABudget(p95_ms=50))
    assert not r.passed
    assert r.breaches[0].metric == "p95_ms" and r.breaches[0].scope == "overall"
    assert r.breaches[0].actual == 300 and r.breaches[0].threshold == 50


def test_error_rate_and_availability() -> None:
    data = samples("a", [10] * 10, failed=2)
    r = evaluate("t", data, SLABudget(max_error_rate=0.1))
    assert [b.metric for b in r.breaches] == ["max_error_rate"]
    r = evaluate("t", data, SLABudget(min_availability=0.9))
    assert [b.metric for b in r.breaches] == ["min_availability"]
    r = evaluate("t", data, SLABudget(max_error_rate=0.2, min_availability=0.8))
    assert r.passed


def test_min_samples() -> None:
    r = evaluate("t", [], SLABudget(p95_ms=10))
    assert [b.metric for b in r.breaches] == ["min_samples"]
    assert "only 0 sample(s)" in r.breaches[0].message
    r = evaluate("t", samples("a", [1, 2]), SLABudget(p95_ms=10, min_samples=5))
    assert [b.metric for b in r.breaches] == ["min_samples"]


def test_per_endpoint_breach_hidden_in_overall() -> None:
    data = samples("fast", [5] * 19) + samples("slow", [400])
    r = evaluate("t", data, SLABudget(p95_ms=100))
    # overall p95 is 5 (nearest rank of 20 samples), but the slow endpoint breaches
    assert r.overall.p95_ms == 5
    assert [(b.scope, b.metric) for b in r.breaches] == [("slow", "p95_ms")]
    r = evaluate("t", data, SLABudget(p95_ms=100), per_endpoint=False)
    assert r.passed


def test_no_budget_is_measured_only() -> None:
    r = evaluate("t", samples("a", [1]), None)
    assert r.verdict == "measured" and r.passed


def test_not_enforced_verdict() -> None:
    r = evaluate("t", samples("a", [999]), SLABudget(max_ms=1), enforced=False)
    assert r.verdict == "not enforced" and not r.passed


def test_format_breaches_is_actionable() -> None:
    data = samples("GET /a", [10, 500], failed=1)
    r = evaluate("t::x", data, SLABudget(p95_ms=100, max_error_rate=0.0))
    text = format_breaches(r, data)
    assert "SLA budget breached in t::x" in text
    assert "p95" in text and "error rate" in text
    assert "Failed calls: GET /a -> HTTP 500" in text
    assert "--sla-disable" in text


class MaxJitter:
    id = "max_jitter_ms"

    def check(self, stats: Stats, budget: SLABudget) -> str | None:
        if (
            stats.max_ms is not None
            and stats.min_ms is not None
            and stats.max_ms - stats.min_ms > 50
        ):
            return "jitter too high"
        return None


def test_custom_evaluator() -> None:
    register_evaluator(MaxJitter())
    r = evaluate("t", samples("a", [1, 100]), SLABudget(max_ms=1000))
    assert [b.metric for b in r.breaches] == ["max_jitter_ms"]
    with pytest.raises(RegistryError):
        register_evaluator(MaxJitter())


def test_reports(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import json

    results = [
        evaluate("t1", samples("a", [10, 20]), SLABudget(p95_ms=100)),
        evaluate("t2", samples("a", [10]) + samples("b|x", [500]), SLABudget(p95_ms=100)),
    ]
    data = json.loads(reporters.get("json").render(results))
    assert data["summary"]["failed"] == 1 and data["percentile_method"] == "nearest-rank"
    assert data["results"][1]["verdict"] == "fail"
    md = reporters.get("markdown").render(results)
    assert "| Test | Scope |" in md and "FAIL" in md and "## Breaches" in md
    assert "b\\|x" in md
    term = reporters.get("terminal").render(results)
    assert "1 breached" in term and "breach [b|x]" in term

    class Csv:
        id = "csv"

        def render(self, results):  # type: ignore[no-untyped-def]
            return "test,verdict\n"

    register_reporter(Csv())
    assert reporters.get("csv").render(results).startswith("test,")


def test_warmup_samples_are_excluded_from_statistics_and_failures() -> None:
    data = [
        Sample("a", 9999.0, ok=False, status_code=500, warmup=True),
        *samples("a", [10.0, 20.0]),
    ]
    result = evaluate("t", data, SLABudget(p95_ms=25, max_error_rate=0.0, min_samples=2))
    assert result.passed
    assert result.overall.count == 2
    assert result.overall.errors == 0
    assert result.overall.p95_ms == 20.0

    result = evaluate("t", data, SLABudget(max_ms=5))
    text = format_breaches(result, data)
    assert "Failed calls" not in text


def test_evaluate_linear_percentile_method() -> None:
    data = samples("a", [1.0, 2.0, 3.0, 4.0])
    nearest = evaluate("t", data, SLABudget(p95_ms=3.9))
    assert nearest.overall.p95_ms == 4.0
    assert not nearest.passed

    linear = evaluate("t", data, SLABudget(p95_ms=3.9), percentile_method="linear")
    assert linear.percentile_method == "linear"
    assert linear.overall.p95_ms == pytest.approx(3.85)
    assert linear.passed
    assert linear.to_dict()["percentile_method"] == "linear"

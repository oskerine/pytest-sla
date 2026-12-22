"""pytest plugin: the sla marker, the sla fixture, and session reports."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

from .core.collector import SLACollector
from .core.engine import evaluate, format_breaches
from .core.errors import SLAConfigError
from .core.models import EvaluationResult, SLABudget
from .core.reporters import reporters, write_report
from .core.stats import PERCENTILE_METHODS

_RESULTS_KEY: pytest.StashKey[list[EvaluationResult]] = pytest.StashKey()
_COLLECTOR_KEY: pytest.StashKey[SLACollector] = pytest.StashKey()


def _configured_percentile_method(config: pytest.Config) -> str:
    value = (
        config.getoption("--sla-percentile-method")
        or config.getini("sla_percentile_method")
        or "nearest-rank"
    )
    method = str(value)
    if method not in PERCENTILE_METHODS:
        raise pytest.UsageError(
            f"sla_percentile_method must be one of {', '.join(PERCENTILE_METHODS)}; got {method!r}"
        )
    return method


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "sla(p50_ms=..., p90_ms=..., p95_ms=..., p99_ms=..., max_ms=..., avg_ms=..., "
        "max_error_rate=..., min_availability=..., min_samples=1, per_endpoint=True, warmup=0): "
        "enforce an SLA budget on samples recorded with the sla fixture",
    )
    _configured_percentile_method(config)
    config.stash[_RESULTS_KEY] = []


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("sla", "SLA / latency budgets")
    group.addoption(
        "--sla-report-json", default=None, metavar="PATH", help="Write a JSON SLA report"
    )
    group.addoption(
        "--sla-report-md", default=None, metavar="PATH", help="Write a Markdown SLA report"
    )
    group.addoption(
        "--sla-disable",
        action="store_true",
        default=False,
        help="Record samples and write reports, but never fail tests on SLA breaches",
    )
    group.addoption(
        "--sla-summary",
        action="store_true",
        default=False,
        help="Print a terminal summary table of all measured tests and endpoints",
    )
    group.addoption(
        "--sla-percentile-method",
        choices=PERCENTILE_METHODS,
        default=None,
        help="Percentile method: nearest-rank (default) or linear interpolation",
    )
    parser.addini("sla_report_json", "Path for the JSON SLA report", default=None)
    parser.addini("sla_report_md", "Path for the Markdown SLA report", default=None)
    parser.addini(
        "sla_summary", "Print the terminal SLA summary (true/false)", type="bool", default=False
    )
    parser.addini(
        "sla_disable",
        "Record without enforcing SLA budgets (true/false)",
        type="bool",
        default=False,
    )
    parser.addini(
        "sla_percentile_method",
        "Percentile method: nearest-rank (default) or linear interpolation",
        default="nearest-rank",
    )


def _budget_from_marker(marker: pytest.Mark) -> tuple[SLABudget, bool, int]:
    if marker.args:
        raise SLAConfigError(
            "The sla marker takes keyword arguments only, e.g. @pytest.mark.sla(p95_ms=300)"
        )
    kwargs = dict(marker.kwargs)
    per_endpoint = kwargs.pop("per_endpoint", True)
    if not isinstance(per_endpoint, bool):
        raise SLAConfigError("per_endpoint must be True or False")
    warmup = kwargs.pop("warmup", 0)
    if isinstance(warmup, bool) or not isinstance(warmup, int) or warmup < 0:
        raise SLAConfigError("warmup must be a non-negative integer")
    budget = SLABudget.from_mapping(kwargs)
    if budget.is_empty() and budget.min_samples <= 1:
        raise SLAConfigError(
            "The sla marker needs at least one budget, e.g. @pytest.mark.sla(p95_ms=300)"
        )
    return budget, per_endpoint, warmup


@pytest.fixture
def sla(request: pytest.FixtureRequest) -> SLACollector:
    """Collector for timing samples. Budgets from @pytest.mark.sla are checked after the test."""
    collector = SLACollector(test_id=request.node.nodeid)
    marker = request.node.get_closest_marker("sla")
    if marker is not None:
        collector.budget, _, collector.warmup = _budget_from_marker(marker)
    request.node.stash[_COLLECTOR_KEY] = collector
    return collector


def pytest_runtest_setup(item: pytest.Item) -> None:
    # A test with the sla marker gets the sla fixture even if it does not list it.
    marked = item.get_closest_marker("sla") is not None
    if marked and isinstance(item, pytest.Function) and "sla" not in item.fixturenames:
        item.fixturenames = [*item.fixturenames, "sla"]


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """After the test call, check the SLA budget and turn a breach into a test failure."""
    report = yield
    if report.when != "call":
        return report
    collector = item.stash.get(_COLLECTOR_KEY, None)
    if collector is None:
        return report
    config = item.config
    budget = collector.budget
    if budget is None and not collector.samples:
        return report
    per_endpoint = True
    marker = item.get_closest_marker("sla")
    if marker is not None and budget is not None:
        _, per_endpoint, _ = _budget_from_marker(marker)
    disabled = bool(config.getoption("--sla-disable")) or bool(config.getini("sla_disable"))
    skipped = report.skipped or hasattr(report, "wasxfail")
    result = evaluate(
        item.nodeid,
        collector.samples,
        budget,
        per_endpoint=per_endpoint,
        enforced=not disabled,
        outcome=report.outcome,
        percentile_method=_configured_percentile_method(config),
    )
    collector.result = result
    config.stash[_RESULTS_KEY].append(result)

    if budget is None or disabled or result.passed or skipped:
        return report
    message = format_breaches(result, collector.samples)
    if report.passed:
        report.outcome = "failed"
        report.longrepr = message
        result.outcome = "failed"
    else:
        # keep the original failure, and show the SLA breach as well
        original = report.longrepr
        report.longrepr = f"{original}\n\n{message}" if original else message
    return report


def _results(config: pytest.Config) -> list[EvaluationResult]:
    return config.stash.get(_RESULTS_KEY, [])


def _path_option(config: pytest.Config, cli: str, ini: str) -> str | None:
    value = config.getoption(cli) or config.getini(ini)
    return str(value) if value else None


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    config = session.config
    results = _results(config)
    json_path = _path_option(config, "--sla-report-json", "sla_report_json")
    md_path = _path_option(config, "--sla-report-md", "sla_report_md")
    for reporter_id, path in (("json", json_path), ("markdown", md_path)):
        if path:
            try:
                write_report(reporter_id, results, Path(path))
            except OSError as exc:
                config.issue_config_time_warning(  # pragma: no cover
                    pytest.PytestWarning(f"pytest-sla: could not write {path}: {exc}"), stacklevel=1
                )


def pytest_terminal_summary(terminalreporter: Any, exitstatus: int, config: pytest.Config) -> None:
    if not (config.getoption("--sla-summary") or config.getini("sla_summary")):
        return
    results = _results(config)
    terminalreporter.write_sep("=", "SLA summary")
    if not results:
        terminalreporter.write_line("No SLA samples were recorded.")
        return
    terminalreporter.write_line(reporters.get("terminal").render(results))

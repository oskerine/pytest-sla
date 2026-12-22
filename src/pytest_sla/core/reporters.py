"""Report rendering: terminal, JSON and Markdown, plus a registry for custom reporters."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .engine import format_ms, format_table
from .models import EvaluationResult, SLABudget, Stats
from .registry import Registry


@runtime_checkable
class Reporter(Protocol):
    """Renders a list of evaluation results into text."""

    @property
    def id(self) -> str: ...

    def render(self, results: Sequence[EvaluationResult]) -> str: ...


def _pct(value: float) -> str:
    return f"{value * 100:.2f}%"


def summary_counts(results: Sequence[EvaluationResult]) -> dict[str, int]:
    return {
        "tests": len(results),
        "with_budget": sum(1 for r in results if r.budget is not None),
        "passed": sum(1 for r in results if r.verdict == "pass"),
        "failed": sum(1 for r in results if r.verdict == "fail"),
        "samples": sum(r.overall.count for r in results),
    }


def _percentile_method(results: Sequence[EvaluationResult]) -> str:
    return results[0].percentile_method if results else "nearest-rank"


def _percentile_sentence(method: str) -> str:
    if method == "linear":
        return "percentiles use linear interpolation"
    return "percentiles use the nearest-rank method"


def budget_text(budget: SLABudget | None) -> str:
    if budget is None:
        return "-"
    parts = []
    for name, value in budget.thresholds().items():
        if name in ("max_error_rate", "min_availability"):
            parts.append(f"{name}={_pct(value)}")
        else:
            parts.append(f"{name}<={value:g}")
    if budget.min_samples != 1:
        parts.append(f"min_samples={budget.min_samples}")
    return ", ".join(parts) or "-"


class TerminalReporter:
    """Plain-text summary printed at the end of the pytest session."""

    id = "terminal"

    def render(self, results: Sequence[EvaluationResult]) -> str:
        counts = summary_counts(results)
        lines = [
            f"{counts['tests']} test(s) measured, {counts['samples']} sample(s), "
            f"{counts['passed']} within budget, {counts['failed']} breached"
        ]
        for r in results:
            lines.append("")
            lines.append(f"{r.test_id}  [{r.verdict}]  budget: {budget_text(r.budget)}")
            rows: list[tuple[str, Stats]] = [("overall", r.overall)]
            if len(r.endpoints) > 1 or "overall" not in r.endpoints:
                rows.extend(r.endpoints.items())
            lines.append(format_table(rows, indent="  "))
            for b in r.breaches:
                lines.append(f"    breach [{b.scope}] {b.message}")
        lines.append("")
        lines.append(f"latencies in ms; {_percentile_sentence(_percentile_method(results))}")
        return "\n".join(lines)


class JsonReporter:
    """Machine-readable JSON report."""

    id = "json"

    def render(self, results: Sequence[EvaluationResult]) -> str:
        payload: dict[str, Any] = {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "percentile_method": _percentile_method(results),
            "summary": summary_counts(results),
            "results": [r.to_dict() for r in results],
        }
        return json.dumps(payload, indent=2) + "\n"


def _md(text: str) -> str:
    return text.replace("|", "\\|")


class MarkdownReporter:
    """Markdown report suitable for CI job summaries and pull request comments."""

    id = "markdown"

    def render(self, results: Sequence[EvaluationResult]) -> str:
        counts = summary_counts(results)
        lines = [
            "# SLA report",
            "",
            f"{counts['tests']} test(s) measured, {counts['samples']} sample(s), "
            f"{counts['passed']} within budget, {counts['failed']} breached.",
            "",
            "| Test | Scope | Verdict | n | Errors | p50 | p95 | p99 | Max | Budget |",
            "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
        for r in results:
            rows: list[tuple[str, Stats]] = [("overall", r.overall)]
            if len(r.endpoints) > 1:
                rows.extend(r.endpoints.items())
            for i, (scope, s) in enumerate(rows):
                verdict = r.verdict.upper() if i == 0 else ""
                budget = budget_text(r.budget) if i == 0 else ""
                name = r.test_id if i == 0 else ""
                lines.append(
                    f"| {_md(name)} | {_md(scope)} | {verdict} | {s.count} | {s.errors} | "
                    f"{format_ms(s.p50_ms)} | {format_ms(s.p95_ms)} | {format_ms(s.p99_ms)} | "
                    f"{format_ms(s.max_ms)} | {_md(budget)} |"
                )
        breaches = [(r.test_id, b) for r in results for b in r.breaches]
        if breaches:
            lines.extend(["", "## Breaches", ""])
            for test_id, b in breaches:
                lines.append(f"- `{test_id}` [{b.scope}] {b.message}")
        lines.extend(
            [
                "",
                f"_Latencies in ms; {_percentile_sentence(_percentile_method(results))}._",
                "",
            ]
        )
        return "\n".join(lines)


reporters: Registry[Reporter] = Registry("reporter")
reporters.register_all([TerminalReporter(), JsonReporter(), MarkdownReporter()])


def register_reporter(reporter: Reporter, *, replace: bool = False) -> Reporter:
    """Register a custom reporter (an object with id and render(results))."""
    return reporters.register(reporter, replace=replace)


def write_report(reporter_id: str, results: Sequence[EvaluationResult], path: str | Path) -> Path:
    target = Path(path)
    if target.parent and not target.parent.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(reporters.get(reporter_id).render(results), encoding="utf-8")
    return target

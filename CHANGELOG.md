# Changelog

## Unreleased

## 0.2.0 (2026-12-24)

- `--sla-percentile-method=linear` / `sla_percentile_method = linear` selects linear interpolation between neighbouring order statistics (NumPy default); the default remains nearest-rank. The chosen method is recorded in reports.
- `sla(..., warmup=N)`: the first N recorded samples are kept in `sla.samples` with `warmup=True` but excluded from statistics, budgets, `min_samples`, percentiles and the failed-calls list.

## 0.1.0 (2026-12-19)

First release.

- `sla` fixture (`SLACollector`) with `measure(...)`, `record(...)`, `time_call(...)`, `request(...)` and `probe(...)`.
- Optional instrumentation for `requests.Session` and `httpx.Client` / `httpx.AsyncClient`.
- `pytest.mark.sla(...)` budgets: `p50_ms`, `p90_ms`, `p95_ms`, `p99_ms`, `max_ms`, `avg_ms`, `max_error_rate`, `min_availability`, `min_samples`, `per_endpoint`. Breaches fail the test with a per-endpoint breakdown.
- Nearest-rank percentiles, pure Python.
- Evaluator and reporter registries with `register_evaluator` and `register_reporter`.
- Reports: terminal summary (`--sla-summary`), JSON (`--sla-report-json`), Markdown (`--sla-report-md`); `--sla-disable` records without enforcing.

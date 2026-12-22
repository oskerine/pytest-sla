# pytest-sla

Latency and error-rate SLA gates for pytest. Record how long your API calls take, enforce budgets such as p95, p99, maximum latency, error rate and availability with `pytest.mark.sla(...)`, and write terminal, JSON and Markdown reports for CI.

## Why

Functional API tests tell you whether an endpoint answers correctly, not whether it is still fast enough. `pytest-sla` lets you add latency and error-rate budgets to the API tests you already have:

- `sla` fixture: record timings with `sla.measure(...)`, `sla.record(...)`, `sla.probe(...)`, or by instrumenting `requests` or `httpx`
- `pytest.mark.sla(p95_ms=300, max_error_rate=0.01)`: fail the test when a budget is breached, with a breakdown per endpoint
- reports: a terminal summary table, a JSON file for tooling, and a Markdown table for CI job summaries
- extensible: add custom SLA rules (evaluators) and custom report formats (reporters) through registries

The only required runtime dependency is `pytest`. `requests` and `httpx` are optional and only needed if you use their instrumentation helpers.

## Installation

~~~bash
pip install pytest-sla
~~~

pytest discovers the plugin automatically. Requires Python 3.10+ and pytest 8.0+.

## Quickstart

~~~python
import pytest


@pytest.mark.sla(p95_ms=300, p99_ms=600, max_error_rate=0.01, min_samples=20)
def test_products_api_sla(sla):
    sla.probe("https://staging.example.com/api/products", count=20, endpoint="GET /api/products")
~~~

Run with a summary and reports:

~~~bash
pytest --sla-summary --sla-report-json=sla.json --sla-report-md=sla.md
~~~

When a budget is breached, the test fails with the breached thresholds and a table of what was measured:

~~~text
SLA budget breached in test_api.py::test_products_api_sla:
  [overall] p95 412.7 ms exceeds 300.0 ms

Measured:
  scope              n  err    min    avg    p50    p95    p99    max
  -----------------  -  ---  -----  -----  -----  -----  -----  -----
  overall           20    0   91.2  188.4  150.3  412.7  455.0  455.0
  GET /api/products 20    0   91.2  188.4  150.3  412.7  455.0  455.0
~~~

## Recording samples

### Context manager and manual recording

~~~python
def test_checkout(sla):
    with sla.measure("POST /checkout") as m:
        response = my_client.post("/checkout")
        m.set_response(response)  # status >= 400 counts as an error

    sla.record("background job", 42.5)  # any duration in milliseconds
~~~

An exception inside `sla.measure(...)` is recorded as a failed sample and re-raised.

### Standard-library HTTP

~~~python
def test_health(sla):
    result = sla.request("https://staging.example.com/health", endpoint="GET /health")
    assert result.status_code == 200

    sla.probe("https://staging.example.com/health", count=30, endpoint="GET /health")
~~~

HTTP 4xx/5xx responses are returned and recorded as failed samples. Connection errors are recorded as failed samples and re-raised.

### requests

~~~python
import pytest
import requests


@pytest.fixture
def api(sla):
    with requests.Session() as session:
        # optional label function keeps endpoint names short and stable
        sla.instrument_requests(session, label=lambda method, url: f"{method} {url.split('?')[0]}")
        yield session


@pytest.mark.sla(p95_ms=400, max_error_rate=0.0)
def test_orders(api):
    for _ in range(20):
        assert api.get("https://staging.example.com/api/orders").status_code == 200
~~~

### httpx (sync and async)

~~~python
import httpx
import pytest


@pytest.mark.sla(p95_ms=400)
def test_orders_httpx(sla):
    with httpx.Client() as client:
        sla.instrument_httpx(client)
        for _ in range(20):
            client.get("https://staging.example.com/api/orders")


@pytest.mark.sla(p95_ms=400)
async def test_orders_httpx_async(sla):
    async with httpx.AsyncClient() as client:
        sla.instrument_httpx(client)  # detects AsyncClient automatically
        for _ in range(20):
            await client.get("https://staging.example.com/api/orders")
~~~

## The sla marker

| Option | Meaning |
| --- | --- |
| `p50_ms`, `p90_ms`, `p95_ms`, `p99_ms` | Maximum allowed percentile latency in ms |
| `max_ms` | Maximum allowed single-call latency in ms |
| `avg_ms` | Maximum allowed average latency in ms |
| `max_error_rate` | Maximum fraction of failed calls (0-1) |
| `min_availability` | Minimum fraction of successful calls (0-1) |
| `min_samples` | Minimum number of samples the test must record (default 1) |
| `per_endpoint` | Also check each endpoint label separately (default `True`) |
| `warmup` | Number of first recorded samples to treat as warm-up and exclude from statistics (default 0) |

A call is failed when it is recorded with `ok=False`, when its status code is 400 or higher, or when the measured block raised an exception.

The budget is checked against all samples of the test ("overall"). When the test recorded more than one endpoint label, the same budget is also checked for each endpoint, so one slow endpoint cannot hide behind fast ones. `min_samples` applies to the test as a whole.

With `warmup=N`, the first N recorded samples of the test stay in `sla.samples` (marked `warmup=True`) but are excluded from `sla.stats`, `sla.endpoints()`, budget checks, `min_samples`, error rate, percentiles and the failed-calls list — useful for cold-start calls. The count applies to the test's recorded samples in order, across endpoints.

If the test itself already failed, the original failure is kept and the SLA breakdown is appended to it.

A test marked with `sla` gets the `sla` fixture automatically, so forgetting to request it fails with "only 0 sample(s) recorded" instead of silently passing.

### Percentiles

By default percentiles use the **nearest-rank** method: for n sorted durations and percentile p, the result is the value at rank ceil(p / 100 * n). Every reported percentile is an observed duration.

Pass `--sla-percentile-method=linear` or set `sla_percentile_method = linear` in pytest configuration to use linear interpolation between the two neighbouring order statistics (the NumPy default). JSON reports record the chosen method in `percentile_method`. With few samples, high percentiles are close to the maximum in either method, so record enough samples (`min_samples`) for the percentile you check.

## Reports

| Option | ini option | Effect |
| --- | --- | --- |
| `--sla-summary` | `sla_summary = true` | Print a terminal table of all measured tests and endpoints at the end of the session |
| `--sla-report-json=PATH` | `sla_report_json = PATH` | Write a JSON report (summary, per-test budgets, stats, endpoints, breaches) |
| `--sla-report-md=PATH` | `sla_report_md = PATH` | Write a Markdown report with a table and a list of breaches |
| `--sla-disable` | `sla_disable = true` | Record samples and write reports, but never fail tests on breaches |

Tests that use the `sla` fixture without the marker are included in reports as "measured".

Markdown report excerpt:

~~~markdown
| Test | Scope | Verdict | n | Errors | p50 | p95 | p99 | Max | Budget |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| tests/test_api.py::test_products_api_sla | overall | FAIL | 20 | 0 | 150.3 | 412.7 | 455.0 | 455.0 | p95_ms<=300, max_error_rate=1.00% |
~~~

In GitHub Actions you can append the Markdown report to the job summary:

~~~yaml
- run: pytest --sla-report-md=sla.md
- run: cat sla.md >> "$GITHUB_STEP_SUMMARY"
  if: always()
~~~

## Custom evaluators and reporters

~~~python
# conftest.py
from pytest_sla import SLABudget, Stats, register_evaluator, register_reporter


class MaxSpread:
    id = "max_spread"  # custom rules run for every evaluated scope

    def check(self, stats: Stats, budget: SLABudget) -> str | None:
        if stats.max_ms is not None and stats.min_ms is not None:
            if stats.max_ms - stats.min_ms > 1000:
                return "latency spread above 1000 ms"
        return None


register_evaluator(MaxSpread())


class CsvReporter:
    id = "csv"

    def render(self, results) -> str:
        lines = ["test,verdict,p95_ms"]
        lines += [f"{r.test_id},{r.verdict},{r.overall.p95_ms}" for r in results]
        return "\n".join(lines) + "\n"


register_reporter(CsvReporter())
~~~

Built-in evaluators: `p50_ms`, `p90_ms`, `p95_ms`, `p99_ms`, `max_ms`, `avg_ms`, `max_error_rate`, `min_availability`, `min_samples`. Built-in reporters: `terminal`, `json`, `markdown`.

The core package (`pytest_sla.core`) does not import pytest, so the models, statistics, evaluators and reporters can be reused by other tools, such as a CI gate that reads the same sample format.

## Notes and limitations

- Timings are wall-clock durations of your calls from the test process, including network time. They depend on the machine and network, so set budgets with headroom and compare runs from similar environments.
- This is not a load-testing tool: calls are measured as your tests make them, one after another unless your tests add concurrency.
- Samples recorded while fixtures are torn down, after the test body finished, are not included in the budget check.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Roadmap

- Baseline comparison: fail when p95 regresses by more than a percentage against a saved JSON report
- Per-endpoint budgets in the marker, e.g. different p95 limits per endpoint
- Shared engine conventions with the api-sla-gate GitHub Action

## Related projects

- [n8n-nodes-qa-toolkit](https://github.com/oskerine/n8n-nodes-qa-toolkit): QA and API-testing nodes for n8n, including an SLA monitor with p50-p99 latency and availability
- [pytest-mailosaur](https://github.com/oskerine/pytest-mailosaur): pytest fixtures for Mailosaur email and SMS testing

## License

[MIT](LICENSE) © 2026 Al Tikhonou

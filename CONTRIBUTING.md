# Contributing

Thanks for helping! Issues and pull requests are welcome.

## Setup

~~~bash
python -m venv .venv
. .venv/bin/activate
pip install -e . ruff mypy build twine pytest requests httpx
~~~

## Checks

~~~bash
ruff check .
ruff format --check .
mypy
pytest
python -m build && twine check dist/*
~~~

The tests include unit tests for statistics, evaluators, registries and reporters, end-to-end tests against a local HTTP server with controlled delays and error responses, adapter tests for `requests` and `httpx`, and plugin tests through pytest's `pytester`.

## Layout

| Path | What |
| --- | --- |
| `src/pytest_sla/core/models.py` | `Sample`, `SLABudget`, `Stats`, `Breach`, `EvaluationResult` |
| `src/pytest_sla/core/stats.py` | Nearest-rank percentiles and summary statistics |
| `src/pytest_sla/core/evaluators.py` | Built-in SLA rules and the evaluator registry |
| `src/pytest_sla/core/engine.py` | Evaluation of samples against a budget, failure breakdown |
| `src/pytest_sla/core/reporters.py` | Terminal, JSON and Markdown reporters and the reporter registry |
| `src/pytest_sla/core/collector.py` | `SLACollector` |
| `src/pytest_sla/core/http.py` | urllib helpers and optional requests/httpx instrumentation |
| `src/pytest_sla/core/registry.py` | Generic named registry |
| `src/pytest_sla/plugin.py` | pytest marker, fixture, options and reports |
| `tests/` | Unit, local-server, adapter and pytester tests |

The core has no pytest imports.

## How to add an evaluator

1. Write a class with an `id` attribute and `check(stats, budget) -> str | None`, returning a breach message or `None`.
2. Register it with `register_evaluator(...)`, in `core/evaluators.py` for built-in rules or in your `conftest.py` for project-specific ones.
3. Add tests in `tests/test_engine.py` and mention it in the README and `CHANGELOG.md` (*Unreleased*).

Reporters follow the same pattern with `render(results) -> str` and `register_reporter(...)`.

## Pull request guidelines

- Use Conventional Commits (`feat:`, `fix:`, `docs:`).
- Add or update tests for behaviour changes.
- Keep `pytest` as the only required runtime dependency; `requests` and `httpx` stay optional.
- Do not rename released fixture names, marker options, CLI options or registry ids.

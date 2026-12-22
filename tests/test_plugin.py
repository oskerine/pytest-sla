"""Plugin tests through pytester: marker enforcement, failure output, summaries, reports."""

from __future__ import annotations

import json

import pytest


def test_marker_and_options_registered(pytester: pytest.Pytester) -> None:
    out = pytester.runpytest("--markers").stdout.str()
    assert "@pytest.mark.sla" in out
    assert "sla" in pytester.runpytest("--fixtures").stdout.str()
    help_text = pytester.runpytest("--help").stdout.str()
    for flag in (
        "--sla-report-json",
        "--sla-report-md",
        "--sla-disable",
        "--sla-summary",
        "--sla-percentile-method",
    ):
        assert flag in help_text


def test_passing_budget(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.sla(p95_ms=500, max_error_rate=0.0)
        def test_ok(sla):
            for _ in range(5):
                sla.record("GET /health", 20.0, status_code=200)
        """
    )
    pytester.runpytest("-p", "no:cacheprovider", "--sla-summary").assert_outcomes(passed=1)


def test_latency_breach_fails_with_breakdown(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.sla(p95_ms=50, max_ms=200)
        def test_slow(sla):
            for d in (10, 12, 15, 80, 250):
                sla.record("GET /slow", float(d), status_code=200)
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider")
    result.assert_outcomes(failed=1)
    out = result.stdout.str()
    assert "SLA budget breached" in out
    assert "p95 250.0 ms exceeds 50.0 ms" in out
    assert "max 250.0 ms exceeds 200.0 ms" in out
    assert "--sla-disable" in out


def test_error_rate_breach_lists_failed_calls(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.sla(max_error_rate=0.0)
        def test_errors(sla):
            sla.record("GET /a", 10.0, status_code=200)
            sla.record("GET /a", 11.0, status_code=500)
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*error rate 50.00 % (1/2) exceeds 0.00 %*", "*HTTP 500*"])


def test_no_samples_fails_min_samples(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.sla(p95_ms=50)
        def test_forgot_to_measure(sla):
            pass
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*only 0 sample(s) recorded, min_samples is 1*"])


def test_marker_without_sla_fixture_still_enforced(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.sla(p95_ms=50)
        def test_marked_but_no_fixture():
            pass
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*only 0 sample(s) recorded*"])


def test_invalid_marker_arguments(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.sla(p95=50)
        def test_typo(sla):
            sla.record("a", 1.0)

        @pytest.mark.sla()
        def test_empty(sla):
            sla.record("a", 1.0)
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider")
    result.assert_outcomes(errors=2)
    out = result.stdout.str()
    assert "Unknown SLA budget option(s): p95" in out
    assert "needs at least one budget" in out


def test_sla_disable_records_but_does_not_fail(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.sla(max_ms=1)
        def test_slow(sla):
            sla.record("a", 100.0)
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider", "--sla-disable", "--sla-summary")
    result.assert_outcomes(passed=1)
    result.stdout.fnmatch_lines(["*not enforced*"])

    pytester.makeini(
        """
        [pytest]
        sla_disable = true
        """
    )
    pytester.runpytest("-p", "no:cacheprovider").assert_outcomes(passed=1)


def test_original_failure_is_kept(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.sla(max_ms=1)
        def test_asserts(sla):
            sla.record("a", 100.0)
            assert False, "original assertion"
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*original assertion*"])


def test_terminal_summary(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        def test_measured_only(sla):
            sla.record("GET /x", 5.0)

        @pytest.mark.sla(p95_ms=100)
        def test_budgeted(sla):
            sla.record("GET /y", 7.0)
            sla.record("GET /z", 9.0)
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider", "--sla-summary")
    result.assert_outcomes(passed=2)
    out = result.stdout.str()
    assert "SLA summary" in out
    assert "2 test(s) measured, 3 sample(s), 1 within budget, 0 breached" in out
    assert "[measured]" in out and "[pass]" in out
    assert "GET /y" in out and "GET /z" in out

    quiet = pytester.runpytest("-p", "no:cacheprovider").stdout.str()
    assert "SLA summary" not in quiet

    pytester.makeini(
        """
        [pytest]
        sla_summary = true
        """
    )
    assert "SLA summary" in pytester.runpytest("-p", "no:cacheprovider").stdout.str()


def test_json_and_markdown_reports(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.sla(p95_ms=100)
        def test_ok(sla):
            sla.probe_like = None
            sla.record("GET /ok", 12.0, status_code=200)

        @pytest.mark.sla(p95_ms=10)
        def test_bad(sla):
            sla.record("GET /bad", 99.0, status_code=200)
        """
    )
    json_path = pytester.path / "reports" / "sla.json"
    md_path = pytester.path / "reports" / "sla.md"
    result = pytester.runpytest(
        "-p",
        "no:cacheprovider",
        f"--sla-report-json={json_path}",
        f"--sla-report-md={md_path}",
    )
    result.assert_outcomes(passed=1, failed=1)
    data = json.loads(json_path.read_text())
    assert data["summary"] == {
        "tests": 2,
        "with_budget": 2,
        "passed": 1,
        "failed": 1,
        "samples": 2,
    }
    verdicts = {r["test_id"].split("::")[-1]: r["verdict"] for r in data["results"]}
    assert verdicts == {"test_ok": "pass", "test_bad": "fail"}
    bad = next(r for r in data["results"] if r["verdict"] == "fail")
    assert bad["outcome"] == "failed"
    assert bad["breaches"][0]["metric"] == "p95_ms"
    md = md_path.read_text()
    assert md.startswith("# SLA report")
    assert "| FAIL |" in md and "## Breaches" in md


def test_report_paths_from_ini(pytester: pytest.Pytester) -> None:
    pytester.makeini(
        """
        [pytest]
        sla_report_json = out/sla.json
        sla_report_md = out/sla.md
        """
    )
    pytester.makepyfile(
        """
        def test_one(sla):
            sla.record("a", 1.0)
        """
    )
    pytester.runpytest("-p", "no:cacheprovider").assert_outcomes(passed=1)
    assert (pytester.path / "out" / "sla.json").exists()
    assert (pytester.path / "out" / "sla.md").exists()


def test_measure_with_local_server(pytester: pytest.Pytester, http_server: str) -> None:
    pytester.makepyfile(
        f"""
        import pytest

        @pytest.mark.sla(p95_ms=2000, max_error_rate=0.0)
        def test_probe(sla):
            sla.probe("{http_server}/health?delay=5", count=4, endpoint="GET /health")
            assert len(sla) == 4
        """
    )
    pytester.runpytest("-p", "no:cacheprovider").assert_outcomes(passed=1)


def test_warmup_samples_stay_recorded_but_do_not_affect_budget(
    pytester: pytest.Pytester,
) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.sla(p95_ms=50, max_error_rate=0.0, warmup=2)
        def test_warmed_up(sla):
            sla.record("GET /slow", 9999.0, status_code=500)
            sla.record("GET /slow", 9999.0, status_code=500)
            for _ in range(5):
                sla.record("GET /slow", 10.0, status_code=200)
            warmups = [s.warmup for s in sla.samples]
            assert warmups == [True, True, False, False, False, False, False]
            assert sla.stats.count == 5
        """
    )
    pytester.runpytest("-p", "no:cacheprovider").assert_outcomes(passed=1)


def test_invalid_warmup_value_is_a_config_error(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.sla(p95_ms=50, warmup=-1)
        def test_bad_warmup(sla):
            sla.record("a", 1.0)
        """
    )
    result = pytester.runpytest("-p", "no:cacheprovider")
    result.assert_outcomes(errors=1)
    assert "warmup must be a non-negative integer" in result.stdout.str()


def test_percentile_method_cli_and_ini(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.sla(p95_ms=3.9)
        def test_values(sla):
            for value in (1.0, 2.0, 3.0, 4.0):
                sla.record("GET /slow", value)
        """
    )
    # nearest-rank p95 is 4.0, above the 3.9 budget
    pytester.runpytest("-p", "no:cacheprovider").assert_outcomes(failed=1)

    report = pytester.path / "linear.json"
    markdown = pytester.path / "linear.md"
    result = pytester.runpytest(
        "-p",
        "no:cacheprovider",
        "--sla-percentile-method",
        "linear",
        "--sla-report-json",
        str(report),
        "--sla-report-md",
        str(markdown),
    )
    result.assert_outcomes(passed=1)
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["percentile_method"] == "linear"
    assert data["results"][0]["percentile_method"] == "linear"
    assert data["results"][0]["overall"]["p95_ms"] == pytest.approx(3.85)
    assert "linear interpolation" in markdown.read_text(encoding="utf-8")

    pytester.makeini("[pytest]\nsla_percentile_method = linear\n")
    pytester.runpytest("-p", "no:cacheprovider").assert_outcomes(passed=1)


def test_invalid_percentile_method_ini_is_a_usage_error(pytester: pytest.Pytester) -> None:
    pytester.makeini("[pytest]\nsla_percentile_method = cubic\n")
    pytester.makepyfile("def test_ok(sla): sla.record('a', 1.0)")
    result = pytester.runpytest("-p", "no:cacheprovider")
    assert result.ret != 0
    assert "sla_percentile_method must be one of" in result.stderr.str()

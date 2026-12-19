"""End-to-end tests against a local HTTP server with controlled delays and errors."""

from __future__ import annotations

import asyncio
import urllib.error

import pytest

from pytest_sla import SLABudget, SLACollector, evaluate


def test_measure_and_urllib_request(http_server: str) -> None:
    sla = SLACollector("t")
    res = sla.request(f"{http_server}/health?delay=20", endpoint="GET /health")
    assert res.status_code == 200 and res.ok
    assert res.sample.duration_ms >= 18
    assert b"health" in res.body
    assert sla.samples[0].endpoint == "GET /health"


def test_http_500_is_recorded_not_raised(http_server: str) -> None:
    sla = SLACollector("t")
    res = sla.request(f"{http_server}/status/500", endpoint="GET /broken")
    assert res.status_code == 500 and not res.ok
    assert sla.samples[0].ok is False and sla.samples[0].status_code == 500


def test_probe_with_errors_breaches_error_rate(http_server: str) -> None:
    sla = SLACollector("t")
    got = sla.probe(f"{http_server}/flaky?every=3", count=9, endpoint="GET /flaky")
    assert len(got) == 9
    stats = sla.stats
    assert stats.errors == 3
    result = evaluate("t", sla.samples, SLABudget(max_error_rate=0.1, min_availability=0.9))
    assert {b.metric for b in result.breaches} == {"max_error_rate", "min_availability"}


def test_probe_slow_endpoint_breaches_latency(http_server: str) -> None:
    sla = SLACollector("t")
    sla.probe(f"{http_server}/fast", count=5, endpoint="GET /fast")
    sla.probe(f"{http_server}/slow?delay=80", count=5, endpoint="GET /slow")
    ok = evaluate("t", sla.samples, SLABudget(p95_ms=1000))
    assert ok.passed
    bad = evaluate("t", sla.samples, SLABudget(p95_ms=40))
    assert [(b.scope, b.metric) for b in bad.breaches] == [
        ("overall", "p95_ms"),
        ("GET /slow", "p95_ms"),
    ]


def test_connection_error_recorded_and_raised(http_server: str) -> None:
    sla = SLACollector("t")
    with pytest.raises((urllib.error.URLError, OSError)):
        sla.request("http://127.0.0.1:9/", endpoint="GET /closed", timeout=2)
    assert len(sla.samples) == 1 and not sla.samples[0].ok and sla.samples[0].error


def test_measure_context_records_exception(http_server: str) -> None:
    sla = SLACollector("t")
    with pytest.raises(RuntimeError), sla.measure("work"):
        raise RuntimeError("boom")
    assert sla.samples[0].ok is False and "boom" in (sla.samples[0].error or "")
    with sla.measure("manual") as m:
        m.fail("custom failure")
    assert sla.samples[1].ok is False and sla.samples[1].error == "custom failure"


def test_requests_instrumentation(http_server: str) -> None:
    requests = pytest.importorskip("requests")
    sla = SLACollector("t")
    with requests.Session() as session:
        sla.instrument_requests(session)
        sla.instrument_requests(session)  # idempotent
        for _ in range(3):
            session.get(f"{http_server}/health?delay=10")
        r = session.post(f"{http_server}/status/503")
        assert r.status_code == 503
    assert len(sla.samples) == 4
    assert [s.ok for s in sla.samples] == [True, True, True, False]
    assert sla.samples[0].endpoint.startswith("GET http://")
    assert sla.samples[-1].status_code == 503


def test_requests_label_function(http_server: str) -> None:
    requests = pytest.importorskip("requests")
    sla = SLACollector("t")
    session = requests.Session()
    sla.instrument_requests(session, label=lambda method, url: f"{method} {url.split('?')[0][-7:]}")
    session.get(f"{http_server}/health?delay=1")
    assert sla.samples[0].endpoint == "GET /health"


def test_httpx_instrumentation(http_server: str) -> None:
    httpx = pytest.importorskip("httpx")
    sla = SLACollector("t")
    with httpx.Client() as client:
        sla.instrument_httpx(client)
        client.get(f"{http_server}/health?delay=10")
        client.get(f"{http_server}/status/500")
    assert [s.status_code for s in sla.samples] == [200, 500]
    assert [s.ok for s in sla.samples] == [True, False]


def test_httpx_async_instrumentation(http_server: str) -> None:
    httpx = pytest.importorskip("httpx")
    sla = SLACollector("t")

    async def run() -> None:
        async with httpx.AsyncClient() as client:
            sla.instrument_httpx(client)
            await client.get(f"{http_server}/health?delay=10")
            await client.get(f"{http_server}/status/502")

    asyncio.run(run())
    assert [s.status_code for s in sla.samples] == [200, 502]
    assert sla.samples[0].duration_ms >= 8

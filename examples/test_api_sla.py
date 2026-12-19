"""Example: enforce latency budgets on HTTP calls made with the standard library.

Point BASE_URL at your service. This file is meant to be read; it needs a running service.
"""

import os
import time

import pytest

from pytest_sla import SLACollector

BASE_URL = os.environ.get("BASE_URL", "https://httpbin.org")


@pytest.mark.sla(p95_ms=800, max_error_rate=0.0, min_samples=10)
def test_health_endpoint_sla(sla: SLACollector) -> None:
    sla.probe(f"{BASE_URL}/status/200", count=10, endpoint="GET /status/200")


@pytest.mark.sla(p50_ms=500, p99_ms=1500, min_availability=0.99)
def test_two_endpoints(sla: SLACollector) -> None:
    for _ in range(10):
        # measure() times any block of code; record the status from your own client here
        with sla.measure("compute report"):
            time.sleep(0.01)
    sla.probe(f"{BASE_URL}/uuid", count=10, endpoint="GET /uuid")

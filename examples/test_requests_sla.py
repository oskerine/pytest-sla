"""Example: instrument a requests.Session so every call is recorded."""

import os

import pytest

from pytest_sla import SLACollector

requests = pytest.importorskip("requests")
BASE_URL = os.environ.get("BASE_URL", "https://httpbin.org")


@pytest.fixture
def api(sla: SLACollector):  # type: ignore[no-untyped-def]
    with requests.Session() as session:
        sla.instrument_requests(
            session, label=lambda method, url: method + " " + url.replace(BASE_URL, "")
        )
        yield session


@pytest.mark.sla(p95_ms=800, max_error_rate=0.01)
def test_users_api(api) -> None:  # type: ignore[no-untyped-def]
    for _ in range(20):
        response = api.get(f"{BASE_URL}/get")
        assert response.status_code == 200

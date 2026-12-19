"""HTTP helpers and optional instrumentation for requests and httpx."""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .collector import SLACollector, status_is_ok
from .errors import SLAMissingDependencyError
from .models import Sample

LabelFunc = Callable[[str, str], str]


def default_label(method: str, url: str) -> str:
    return f"{method.upper()} {url}"


@dataclass
class HttpResult:
    """Response of SLACollector.request()."""

    status_code: int
    body: bytes
    headers: dict[str, str]
    duration_ms: float
    sample: Sample

    @property
    def ok(self) -> bool:
        return status_is_ok(self.status_code)

    def text(self, encoding: str = "utf-8") -> str:
        return self.body.decode(encoding, errors="replace")


def request(
    collector: SLACollector,
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
    endpoint: str | None = None,
    ok: Callable[[int], bool] = status_is_ok,
) -> HttpResult:
    """Send one request with urllib, record it, and return the response.

    HTTP error statuses (4xx/5xx) are returned, not raised, and recorded as failed samples.
    Connection errors and timeouts are recorded as failed samples and re-raised.
    """
    label = endpoint or default_label(method, url)
    req = urllib.request.Request(url, data=data, method=method.upper(), headers=headers or {})
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            status = int(resp.status)
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as err:
        body = err.read() if hasattr(err, "read") else b""
        status = int(err.code)
        hdrs = {k.lower(): v for k, v in (err.headers.items() if err.headers else [])}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        duration = (time.perf_counter() - start) * 1000.0
        collector.record(label, duration, ok=False, error=f"{type(exc).__name__}: {exc}")
        raise
    duration = (time.perf_counter() - start) * 1000.0
    sample = collector.record(label, duration, ok=ok(status), status_code=status)
    return HttpResult(status, body, hdrs, duration, sample)


def probe(
    collector: SLACollector,
    url: str,
    *,
    count: int = 10,
    method: str = "GET",
    endpoint: str | None = None,
    **kwargs: Any,
) -> list[Sample]:
    """Send count requests to url and return the recorded samples."""
    if count < 1:
        raise ValueError("count must be at least 1")
    start = len(collector.samples)
    for _ in range(count):
        request(collector, url, method=method, endpoint=endpoint, **kwargs)
    return collector.samples[start:]


def _require(module: str, extra: str) -> Any:
    try:
        return __import__(module)
    except ImportError as exc:
        raise SLAMissingDependencyError(
            f"{module} is not installed. Install it with: pip install pytest-sla[{extra}]"
        ) from exc


def instrument_requests(
    collector: SLACollector,
    session: Any,
    *,
    label: LabelFunc | None = None,
) -> Any:
    """Wrap session.request so every call through the session is recorded. Returns the session."""
    _require("requests", "requests")
    if getattr(session, "_pytest_sla_instrumented", False):
        return session
    original = session.request
    make_label = label or default_label

    def wrapped(method: str, url: str, *args: Any, **kwargs: Any) -> Any:
        name = make_label(method, url)
        with collector.measure(name) as m:
            response = original(method, url, *args, **kwargs)
            m.set_response(response)
            return response

    session.request = wrapped
    session._pytest_sla_instrumented = True
    return session


def instrument_httpx(
    collector: SLACollector,
    client: Any,
    *,
    label: LabelFunc | None = None,
) -> Any:
    """Wrap client.request so every call is recorded. Works with httpx.Client and AsyncClient."""
    httpx = _require("httpx", "httpx")
    if getattr(client, "_pytest_sla_instrumented", False):
        return client
    original = client.request
    make_label = label or default_label

    if isinstance(client, httpx.AsyncClient):

        async def awrapped(method: str, url: Any, *args: Any, **kwargs: Any) -> Any:
            name = make_label(method, str(url))
            with collector.measure(name) as m:
                response = await original(method, url, *args, **kwargs)
                m.set_response(response)
                return response

        client.request = awrapped
    else:

        def wrapped(method: str, url: Any, *args: Any, **kwargs: Any) -> Any:
            name = make_label(method, str(url))
            with collector.measure(name) as m:
                response = original(method, url, *args, **kwargs)
                m.set_response(response)
                return response

        client.request = wrapped
    client._pytest_sla_instrumented = True
    return client

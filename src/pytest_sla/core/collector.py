"""SLACollector: records samples and offers measurement helpers."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from .models import EvaluationResult, Sample, SLABudget
from .stats import compute_stats


def status_is_ok(status_code: int | None) -> bool:
    """HTTP statuses below 400 count as successful."""
    return status_code is None or status_code < 400


class Measurement:
    """Handle yielded by SLACollector.measure(); lets you attach status or failure info."""

    def __init__(self, endpoint: str) -> None:
        self.endpoint = endpoint
        self.status_code: int | None = None
        self.ok: bool | None = None
        self.error: str | None = None
        self.duration_ms: float | None = None
        self.sample: Sample | None = None

    def set_response(self, response: Any) -> Any:
        """Read status_code (or status) from a response object and return it."""
        status = getattr(response, "status_code", None)
        if status is None:
            status = getattr(response, "status", None)
        if isinstance(status, int):
            self.status_code = status
        return response

    def fail(self, error: str | None = None) -> None:
        self.ok = False
        if error:
            self.error = error


class SLACollector:
    """Collects timing samples for one test."""

    def __init__(self, test_id: str = "") -> None:
        self.test_id = test_id
        self.samples: list[Sample] = []
        self.budget: SLABudget | None = None
        self.result: EvaluationResult | None = None
        # Number of first recorded samples that are warm-up only; settable
        # from the sla marker before the test body runs.
        self.warmup = 0

    # ---- recording -----------------------------------------------------------------

    def record(
        self,
        endpoint: str,
        duration_ms: float,
        *,
        ok: bool | None = None,
        status_code: int | None = None,
        error: str | None = None,
    ) -> Sample:
        """Add a sample. ok defaults to status_code < 400 (or True without a status)."""
        if ok is None:
            ok = status_is_ok(status_code)
        sample = Sample(
            endpoint=endpoint,
            duration_ms=float(duration_ms),
            ok=ok,
            status_code=status_code,
            error=error,
            warmup=len(self.samples) < self.warmup,
        )
        self.samples.append(sample)
        return sample

    @contextmanager
    def measure(self, endpoint: str) -> Iterator[Measurement]:
        """Time a block of code and record it as one sample.

        Exceptions inside the block are recorded as a failed sample and re-raised.
        Pass a response to measurement.set_response(...) so the status is recorded.
        """
        m = Measurement(endpoint)
        start = time.perf_counter()
        try:
            yield m
        except BaseException as exc:
            m.duration_ms = (time.perf_counter() - start) * 1000.0
            m.sample = self.record(
                endpoint,
                m.duration_ms,
                ok=False,
                status_code=m.status_code,
                error=f"{type(exc).__name__}: {exc}",
            )
            raise
        m.duration_ms = (time.perf_counter() - start) * 1000.0
        ok = m.ok if m.ok is not None else status_is_ok(m.status_code)
        m.sample = self.record(
            endpoint, m.duration_ms, ok=ok, status_code=m.status_code, error=m.error
        )

    def time_call(self, endpoint: str, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Call func, record its duration and response status, and return its result."""
        with self.measure(endpoint) as m:
            result = func(*args, **kwargs)
            m.set_response(result)
            return result

    # ---- HTTP helpers (lazy imports keep optional libraries optional) ---------------

    def request(self, url: str, **kwargs: Any) -> Any:
        """Make one HTTP request with urllib and record it. See http.request."""
        from .http import request

        return request(self, url, **kwargs)

    def probe(self, url: str, count: int = 10, **kwargs: Any) -> list[Sample]:
        """Send count requests with urllib and record each. See http.probe."""
        from .http import probe

        return probe(self, url, count=count, **kwargs)

    def instrument_requests(self, session: Any, **kwargs: Any) -> Any:
        """Record every request made through a requests.Session."""
        from .http import instrument_requests

        return instrument_requests(self, session, **kwargs)

    def instrument_httpx(self, client: Any, **kwargs: Any) -> Any:
        """Record every request made through an httpx.Client or httpx.AsyncClient."""
        from .http import instrument_httpx

        return instrument_httpx(self, client, **kwargs)

    # ---- results -------------------------------------------------------------------

    @property
    def stats(self) -> Any:
        return compute_stats(s for s in self.samples if not s.warmup)

    def endpoints(self) -> list[str]:
        return list(dict.fromkeys(s.endpoint for s in self.samples if not s.warmup))

    def __len__(self) -> int:
        return len(self.samples)

"""Local HTTP server with controlled delays and status codes."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

pytest_plugins = ["pytester"]


class _Handler(BaseHTTPRequestHandler):
    server: Any

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        query = parse_qs(parts.query)
        delay_ms = float(query.get("delay", ["0"])[0])
        self.server.hits.append(parts.path)
        if parts.path.startswith("/flaky"):
            n = self.server.counter.get(parts.path, 0)
            self.server.counter[parts.path] = n + 1
            every = int(query.get("every", ["3"])[0])
            status = 500 if (n + 1) % every == 0 else 200
        elif parts.path.startswith("/status/"):
            status = int(parts.path.split("/")[2])
        else:
            status = 200
        if delay_ms:
            time.sleep(delay_ms / 1000.0)
        body = json.dumps({"path": parts.path, "status": status}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_GET


@pytest.fixture
def http_server() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    server.hits = []  # type: ignore[attr-defined]
    server.counter = {}  # type: ignore[attr-defined]
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
    )
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()

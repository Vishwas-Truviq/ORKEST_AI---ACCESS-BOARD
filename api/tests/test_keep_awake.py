"""The uptime monitor's /health call also keeps the license server (InstaBox) awake."""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.distribution import KeepAwake
from app.main import create_app
from app.repository import InMemoryRepository

PEPPER = "keep-awake-test-pepper-0123456789-abcdef"


@pytest.fixture
def server():
    seen: list[tuple[str, str | None]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("Authorization")))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}", seen
    httpd.shutdown()
    httpd.server_close()


def _settings(url: str) -> Settings:
    return Settings(access_code_pepper=PEPPER, distribution_service_url=url, distribution_service_token="t" * 40)


def test_health_pings_the_license_server_once_and_sends_no_token(server):
    url, seen = server
    client = TestClient(create_app(repo=InMemoryRepository(PEPPER), settings=_settings(url)))
    assert client.head("/health").status_code == 200
    assert client.get("/health").json() == {"status": "ok", "database": "ok"}
    assert seen == [("/healthz", None)]  # the second call came within a minute


def test_the_next_ping_goes_out_after_the_gap(server):
    url, seen = server
    keep = KeepAwake(min_gap_seconds=0)
    assert keep.ping(_settings(url)) and keep.ping(_settings(url))
    assert len(seen) == 2


@pytest.mark.parametrize("url", ["http://127.0.0.1:9", ""])
def test_health_stays_ok_when_the_license_server_is_away_or_not_configured(url):
    client = TestClient(create_app(repo=InMemoryRepository(PEPPER), settings=_settings(url)))
    assert client.get("/health").status_code == 200


def test_the_database_error_answer_also_pings(server):
    url, seen = server
    app = create_app(repo=InMemoryRepository(PEPPER), settings=_settings(url))
    app.state.repo.ping = lambda: False
    assert TestClient(app).get("/health").status_code == 503
    assert len(seen) == 1

"""What the Access Board asks the license server for, against a small local server."""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API_ROOT))
sys.path.insert(0, str(API_ROOT / "tests"))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.repository import InMemoryRepository  # noqa: E402
from test_api_endpoints import JWT_SECRET, PEPPER, _make_token  # noqa: E402

TOKEN = "t" * 40


@pytest.fixture()
def board():
    seen: list = []
    answers: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def _serve(self):
            raw = self.rfile.read(int(self.headers.get("content-length") or 0))
            seen.append((self.command, self.path, json.loads(raw) if raw else None, self.headers["authorization"]))
            status, body = answers[(self.command, self.path.removeprefix("/internal/distribution/"))]
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = _serve

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    settings = Settings(_env_file=None, supabase_url="https://example.supabase.co", supabase_jwt_secret=JWT_SECRET, admin_emails="admin@company.com",
                        access_code_pepper=PEPPER, distribution_service_token=TOKEN, distribution_service_url=f"http://127.0.0.1:{server.server_port}")
    client = TestClient(create_app(repo=InMemoryRepository(PEPPER), settings=settings), headers={"Authorization": f"Bearer {_make_token()}"})
    company = client.post("/api/v1/admin/clients", json={"name": "Buyer"}).json()["id"]
    cap = next(p for p in client.get("/api/v1/admin/packs").json() if p["slug"] == "temporal")["capabilities"][0]["id"]
    yield client, company, cap, seen, answers
    server.shutdown()
    server.server_close()


def test_options_carry_the_download_address_only_when_the_package_is_there(board):
    client, _, _, seen, answers = board
    answers[("GET", "options")] = (200, {"auth": [], "cli": {"available": True, "path": "/download/orkest-cli.tgz"}})
    body = client.get("/api/v1/admin/distribution/options").json()
    assert body["configured"] is True and body["cli_download_url"].endswith("/download/orkest-cli.tgz")
    assert seen[-1][3] == "Bearer " + TOKEN
    answers[("GET", "options")] = (200, {"auth": [], "cli": {"available": False}})
    assert client.get("/api/v1/admin/distribution/options").json()["cli_download_url"] is None


def test_a_build_names_the_client_and_the_choices_and_a_refusal_is_shown_as_it_is(board):
    client, company, cap, seen, answers = board
    order = {"client_id": company, "capability_ids": [cap], "providers": {"auth": "keycloak", "memory": "local"}, "deployment_model": "local-docker"}
    answers[("POST", "builds")] = (202, {"id": "b0123456789abcdef", "edition": "temporal-only", "state": "queued"})
    assert client.post("/api/v1/admin/distribution/builds", json=order).json()["id"] == "b0123456789abcdef"
    assert seen[-1][2] == {"client_id": company, "capabilities": ["temporal/temporal-e2e"], "providers": {"auth": "keycloak", "memory": "local", "secrets": "openbao"},
                           "deployment_model": "local-docker", "rebuild": False}
    answers[("POST", "builds")] = (400, {"error": "This deployment model is not available yet."})
    refused = client.post("/api/v1/admin/distribution/builds", json=order)
    assert (refused.status_code, refused.json()["detail"]) == (400, "This deployment model is not available yet.")
    answers[("GET", "builds/b0123456789abcdef")] = (404, {"error": "This build is not known. Start it again."})
    assert client.get("/api/v1/admin/distribution/builds/b0123456789abcdef").status_code == 404
    assert client.get("/api/v1/admin/distribution/builds/temporal-only").status_code == 400


def test_a_code_needs_an_image_built_for_that_client(board):
    client, company, cap, seen, answers = board
    order = {"client_id": company, "capability_ids": [cap], "license_days": 90}
    answers[("POST", "profiles")] = (200, {"profiles": []})
    refused = client.post("/api/v1/admin/codes", json=order)
    assert refused.status_code == 400 and "Build it first" in refused.json()["detail"]
    assert seen[-1][2]["client_id"] == company
    answers[("POST", "profiles")] = (200, {"profiles": [{"profile": "default", "deploymentModel": "local-docker"}]})
    assert client.post("/api/v1/admin/codes", json={**order, "deployment_model": "kubernetes"}).status_code == 400
    made = client.post("/api/v1/admin/codes", json=order)
    assert made.status_code == 201 and made.json()["record"]["license_days"] == 90


def test_the_license_and_open_code_routes_need_the_service_token(board):
    client, *_ = board
    root = "/api/v1/internal/distribution/"
    assert client.post(root + "open-codes", json={}).status_code == 403
    service = {"Authorization": "Bearer " + TOKEN}
    assert client.post(root + "open-codes", json={}, headers=service).json() == {"codes": []}
    assert client.post(root + "license", json={"activation_id": "x"}, headers=service).status_code == 403

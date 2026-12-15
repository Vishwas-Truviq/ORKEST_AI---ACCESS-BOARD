from __future__ import annotations

import sys
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

fastapi = pytest.importorskip("fastapi")
jwt = pytest.importorskip("jwt")

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.repository import InMemoryRepository  # noqa: E402

JWT_SECRET = "test-supabase-jwt-secret-at-least-32-chars"
PEPPER = "test-access-code-pepper-at-least-32-chars"


def _make_token(email: str = "admin@company.com", role: str = "admin") -> str:
    return jwt.encode(
        {"sub": "user-123", "email": email, "aud": "authenticated", "app_metadata": {"role": role}},
        JWT_SECRET,
        algorithm="HS256",
    )


@pytest.fixture()
def client() -> TestClient:
    settings = Settings(
        database_url="postgresql://unused",
        supabase_url="https://example.supabase.co",
        supabase_jwt_secret=JWT_SECRET,
        admin_emails="admin@company.com",
        access_code_pepper=PEPPER,
    )
    repo = InMemoryRepository(PEPPER)
    app = create_app(repo=repo, settings=settings)
    return TestClient(app)


def test_healthz_and_auth_required(client: TestClient):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}

    h = client.get("/health")
    assert h.status_code == 200
    assert h.json() == {"status": "ok", "database": "ok"}

    h_head = client.head("/health")
    assert h_head.status_code == 200

    assert client.get("/api/v1/admin/dashboard").status_code == 401
    bad_token = _make_token(email="outsider@company.com", role="viewer")
    assert client.get("/api/v1/admin/dashboard", headers={"Authorization": f"Bearer {bad_token}"}).status_code == 403


def test_health_returns_503_when_db_ping_fails(client: TestClient):
    orig_ping = client.app.state.repo.ping
    client.app.state.repo.ping = lambda: (_ for _ in ()).throw(RuntimeError("connection refused"))
    try:
        r = client.get("/health")
        assert r.status_code == 503
        assert r.json() == {"status": "degraded", "database": "error"}
    finally:
        client.app.state.repo.ping = orig_ping


def test_end_to_end_admin_and_activation_journey(client: TestClient):
    headers = {"Authorization": f"Bearer {_make_token()}"}

    # 1. Create a business client
    c_res = client.post(
        "/api/v1/admin/clients",
        headers=headers,
        json={"name": "Contoso Manufacturing", "contact_name": "Alice Smith", "contact_email": "alice@contoso.com"},
    )
    assert c_res.status_code == 201
    client_id = c_res.json()["id"]

    # 2. Fetch configurable packs
    packs = client.get("/api/v1/admin/packs", headers=headers).json()
    temporal = next(p for p in packs if p["slug"] == "temporal")
    cap_id = temporal["capabilities"][0]["id"]

    # 3. Generate one-time access code
    code_res = client.post(
        "/api/v1/admin/codes",
        headers=headers,
        json={"client_id": client_id, "capability_ids": [cap_id], "max_installations": 1, "expires_in_days": 30},
    )
    assert code_res.status_code == 201
    raw_code = code_res.json()["code"]
    code_id = code_res.json()["record"]["id"]

    # 4. Activate from CLI
    act = client.post(
        "/api/v1/activate",
        json={"code": raw_code, "machine_id": "prod-node-1", "hostname": "app-01", "os_info": "Ubuntu 24.04", "cli_version": "0.1.0"},
    )
    assert act.status_code == 200
    body = act.json()
    assert body["client"]["name"] == "Contoso Manufacturing"
    assert [c["capability_slug"] for c in body["capabilities"]] == ["temporal-e2e"]

    # 5. Duplicate activation fails uniformly with 403
    dup = client.post("/api/v1/activate", json={"code": raw_code, "machine_id": "prod-node-1"})
    assert dup.status_code == 403

    # 6. Dashboard reflects real counts
    dash = client.get("/api/v1/admin/dashboard", headers=headers).json()
    assert dash["active_clients"] == 1
    assert dash["active_installations"] == 1
    assert dash["active_codes"] == 0  # max_installations=1 now exhausted

    # 7. Revoke code and verify audit chain
    rev = client.post(f"/api/v1/admin/codes/{code_id}/revoke", headers=headers, json={"reason": "Completed"})
    assert rev.status_code == 200
    assert rev.json()["status"] == "revoked"

    audit = client.get("/api/v1/admin/audit", headers=headers).json()
    assert audit["chain"]["ok"] is True

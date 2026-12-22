from __future__ import annotations

import sys
import time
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
        {"sub": "user-123", "email": email, "aud": "authenticated", "iss": "https://example.supabase.co/auth/v1", "exp": int(time.time()) + 600, "app_metadata": {"role": role}},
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

@pytest.mark.parametrize("changes,expected", [
    ({"app_metadata": {}}, 403),
    ({"app_metadata": {"role": "viewer"}}, 403),
    ({"sub": ""}, 401),
    ({"iss": "https://different.example/auth/v1"}, 401),
    ({"exp": 1}, 401),
    ({"email": "other@example.com"}, 403),
])
def test_admin_claims_fail_closed(client, changes, expected):
    claims = jwt.decode(_make_token(), options={"verify_signature": False})
    claims.update(changes)
    token = jwt.encode(claims, JWT_SECRET, algorithm="HS256")
    assert client.get("/api/v1/admin/dashboard", headers={"Authorization": f"Bearer {token}"}).status_code == expected


def test_distribution_preview_commit_retry_and_revocation(client, monkeypatch):
    from app.config import get_settings
    from app.routes import admin
    settings = client.app.dependency_overrides[get_settings]()
    settings.distribution_service_token = "fixture-distribution-token-" + "x" * 32
    monkeypatch.setattr(admin, "release_profiles", lambda cfg, caps, client_id: [{"profile": "default"}] if caps == ["temporal/temporal-e2e"] else [])
    headers = {"Authorization": f"Bearer {_make_token()}"}
    company = client.post("/api/v1/admin/clients", headers=headers, json={"name": "Temporal buyer"}).json()
    packs = client.get("/api/v1/admin/packs", headers=headers).json()
    temporal = next(p for p in packs if p["slug"] == "temporal")["capabilities"][0]["id"]
    camunda = next(p for p in packs if p["slug"] == "camunda")["capabilities"][0]["id"]
    payload = {"client_id": company["id"], "capability_ids": [temporal, camunda], "max_installations": 1}
    assert client.post("/api/v1/admin/codes", headers=headers, json=payload).status_code == 400
    payload["capability_ids"] = [temporal]
    issued = client.post("/api/v1/admin/codes", headers=headers, json=payload).json()
    code = issued["code"]
    body = {"code": code, "machine_id": "machine-a"}
    root = "/api/v1/internal/distribution/"
    service = {"Authorization": "Bearer " + settings.distribution_service_token}
    assert client.post(root + "preview", json=body).status_code == 403
    assert client.post("/api/v1/activate", json=body).status_code == 409
    preview = client.post(root + "preview", headers=service, json=body)
    assert preview.status_code == 200
    assert preview.json()["activation_id"] is None
    assert client.post(root + "commit", headers=service, json={**body, "expected_capabilities": ["camunda/camunda7-e2e"]}).status_code == 403
    body["expected_capabilities"] = ["temporal/temporal-e2e"]
    committed = client.post(root + "commit", headers=service, json=body)
    assert committed.status_code == 200
    activation = committed.json()["activation_id"]
    assert client.post(root + "commit", headers=service, json=body).json()["activation_id"] == activation
    assert client.post(root + "commit", headers=service, json={**body, "machine_id": "machine-b"}).status_code == 403
    assert client.get("/api/v1/admin/codes", headers=headers).json()[0]["used_installations"] == 1
    assert client.post(root + "grant", headers=service, json={"activation_id": activation}).status_code == 200
    assert client.post(f"/api/v1/admin/codes/{issued['record']['id']}/revoke", headers=headers, json={"reason":"test"}).status_code == 200
    assert client.post(root + "grant", headers=service, json={"activation_id": activation}).status_code == 403

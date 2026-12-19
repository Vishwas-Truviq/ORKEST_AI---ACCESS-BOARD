"""Item 10: admin authorization claims, no mutation on denial, recoverable conflict, opaque logs, quota bound."""
from __future__ import annotations

import logging
import sys
import threading
import time
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

pytest.importorskip("fastapi")
jwt = pytest.importorskip("jwt")

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.repository import InMemoryRepository  # noqa: E402
from app.security import RateLimiter  # noqa: E402

SECRET = "test-supabase-jwt-secret-at-least-32-chars"
PEPPER = "test-access-code-pepper-at-least-32-chars"
ISS = "https://example.supabase.co/auth/v1"


def _claims(**over):
    base = {"sub": "synthetic-user-1", "email": "admin@company.test", "aud": "authenticated", "iss": ISS,
            "exp": int(time.time()) + 600, "app_metadata": {"role": "admin"}}
    base.update(over)
    return {k: v for k, v in base.items() if v is not _DROP}


_DROP = object()


def _token(**over) -> str:
    return jwt.encode(_claims(**over), SECRET, algorithm="HS256")


def _make(**settings_over):
    settings = Settings(database_url="postgresql://unused", supabase_url="https://example.supabase.co",
                        supabase_jwt_secret=SECRET, admin_emails="admin@company.test", access_code_pepper=PEPPER,
                        **settings_over)
    repo = InMemoryRepository(PEPPER)
    return TestClient(create_app(repo=repo, settings=settings)), repo


@pytest.fixture()
def env():
    return _make()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("label,token,expected", [
    ("no role", _token(app_metadata={}), 403),
    ("ordinary user", _token(app_metadata={"role": "user"}), 403),
    ("email outside narrow policy", _token(email="other@company.test"), 403),
    ("missing email", _token(email=_DROP), 403),
    ("missing subject", _token(sub=_DROP), 401),
    ("wrong issuer", _token(iss="https://evil.example/auth/v1"), 401),
    ("wrong audience", _token(aud="anon"), 401),
    ("missing audience", _token(aud=_DROP), 401),
    ("expired", _token(exp=int(time.time()) - 5), 401),
    ("no expiry", _token(exp=_DROP), 401),
])
def test_denied_identities_cause_no_mutation(env, label, token, expected):
    client, repo = env
    before = (len(repo.clients), len(repo.codes), len(repo.audit_logs))
    body = {"name": "Should Not Exist"}
    assert client.post("/api/v1/admin/clients", headers=_auth(token), json=body).status_code == expected, label
    assert client.post("/api/v1/admin/codes", headers=_auth(token),
                       json={"client_id": "x", "capability_ids": ["y"]}).status_code == expected, label
    assert (len(repo.clients), len(repo.codes), len(repo.audit_logs)) == before


def test_tampered_signature_is_rejected(env):
    client, repo = env
    forged = jwt.encode(_claims(), "another-secret-another-secret-123456", algorithm="HS256")
    assert client.post("/api/v1/admin/clients", headers=_auth(forged), json={"name": "x"}).status_code == 401
    assert not repo.clients


def _issue(client):
    h = _auth(_token())
    c = client.post("/api/v1/admin/clients", headers=h, json={"name": "Synthetic Co"}).json()
    cap = client.get("/api/v1/admin/packs", headers=h).json()[0]["capabilities"][0]["id"]
    return h, c, cap


def test_duplicate_issuance_request_returns_recoverable_conflict_without_a_code(env):
    client, repo = env
    h, c, cap = _issue(client)
    rid = "11111111-1111-4111-8111-111111111111"
    payload = {"client_id": c["id"], "capability_ids": [cap], "request_id": rid}
    first = client.post("/api/v1/admin/codes", headers=h, json=payload)
    assert first.status_code == 201
    again = client.post("/api/v1/admin/codes", headers=h, json=payload)
    assert again.status_code == 409
    assert first.json()["code"] not in again.text
    assert "code" not in again.json()
    assert len(repo.codes) == 1
    assert "Find it in the code list" in again.json()["detail"]


def test_repository_duplicate_error_maps_to_409(env, monkeypatch):
    from app.repository import DuplicateRequestError

    client, repo = env
    h, c, cap = _issue(client)
    monkeypatch.setattr(repo, "create_code", lambda *a, **k: (_ for _ in ()).throw(DuplicateRequestError("dup")))
    r = client.post("/api/v1/admin/codes", headers=h, json={"client_id": c["id"], "capability_ids": [cap]})
    assert r.status_code == 409


def test_final_seat_race_in_memory_grants_exactly_one(env):
    client, repo = env
    h, c, cap = _issue(client)
    code = client.post("/api/v1/admin/codes", headers=h, json={"client_id": c["id"], "capability_ids": [cap]}).json()
    statuses: list[int] = []
    barrier = threading.Barrier(8)

    def go(i):
        barrier.wait()
        r = client.post("/api/v1/activate", json={"code": code["code"], "machine_id": f"m-{i}"})
        statuses.append(r.status_code)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(statuses).count(200) == 1
    assert code["record"]["id"] in repo.codes
    assert repo.codes[code["record"]["id"]]["used_installations"] == 1


def test_same_machine_retry_is_denied_without_a_second_seat(env):
    client, repo = env
    h, c, cap = _issue(client)
    code = client.post("/api/v1/admin/codes", headers=h,
                       json={"client_id": c["id"], "capability_ids": [cap], "max_installations": 3}).json()
    assert client.post("/api/v1/activate", json={"code": code["code"], "machine_id": "same"}).status_code == 200
    assert client.post("/api/v1/activate", json={"code": code["code"], "machine_id": "same"}).status_code == 403
    assert repo.codes[code["record"]["id"]]["used_installations"] == 1


def test_logs_hold_opaque_identifiers_and_never_raw_secrets(env, caplog):
    client, repo = env
    h, c, cap = _issue(client)
    code = client.post("/api/v1/admin/codes", headers=h, json={"client_id": c["id"], "capability_ids": [cap]}).json()
    raw = code["code"]
    token = _token()
    with caplog.at_level(logging.DEBUG):
        client.post("/api/v1/activate", json={"code": raw, "machine_id": "machine-secret-name", "hostname": "host-secret"})
        client.post("/api/v1/activate", json={"code": raw, "machine_id": "machine-secret-name"})
        client.get("/api/v1/admin/dashboard", headers=_auth(_token(app_metadata={})))
        client.get("/api/v1/admin/dashboard", headers=_auth("not-a-real-token"))
    text = caplog.text
    assert "orkest.board" in text, "security events must be logged"
    for secret in (raw, token, "machine-secret-name", "host-secret", "synthetic-user-1", "admin@company.test", "testclient"):
        assert secret not in text, f"{secret!r} leaked into logs"
    assert "client=" in text


def test_rate_limiter_enforces_limit_under_threads():
    limiter = RateLimiter(limit=10, fail_limit=5, lock_seconds=60)
    allowed: list[bool] = []
    barrier = threading.Barrier(40)

    def hit():
        barrier.wait()
        allowed.append(limiter.allow("ip"))

    ts = [threading.Thread(target=hit) for _ in range(40)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert allowed.count(True) == 10


def test_multi_replica_deployment_without_shared_quota_is_refused():
    with pytest.raises(RuntimeError, match="process-local"):
        _make(expected_replicas=2)
    client, _ = _make(expected_replicas=2, allow_process_local_rate_limit=True)  # explicit, documented opt-in
    assert client.get("/healthz").status_code == 200

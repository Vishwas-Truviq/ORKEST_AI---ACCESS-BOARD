from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

# Allow importing app.security without triggering FastAPI imports in app.main
API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.security import (  # noqa: E402
    RateLimiter,
    compute_audit_hash,
    generate_access_code,
    hash_access_code,
    is_valid_code_format,
    validate_pepper,
    verify_audit_chain,
)

PEPPER = "test-pepper-value-that-is-at-least-32-chars"
ADMIN = {"id": "admin-1", "label": "leader@company.com"}


def test_pepper_and_code_format():
    with pytest.raises(ValueError):
        validate_pepper("too-short")
    code = generate_access_code()
    assert code.startswith("ork_")
    assert is_valid_code_format(code)
    assert not is_valid_code_format("ork_invalid")
    h1 = hash_access_code(code, PEPPER)
    h2 = hash_access_code(code, PEPPER)
    assert h1 == h2
    assert len(h1) == 64


def test_rate_limiter_locks_after_repeated_failures():
    now = [1000.0]
    limiter = RateLimiter(limit=5, window_seconds=60, fail_limit=3, lock_seconds=300, clock=lambda: now[0])
    assert limiter.allow("10.0.0.1") is True
    limiter.record_failure("10.0.0.1")
    limiter.record_failure("10.0.0.1")
    assert limiter.allow("10.0.0.1") is True
    limiter.record_failure("10.0.0.1")
    assert limiter.allow("10.0.0.1") is False
    now[0] += 301
    assert limiter.allow("10.0.0.1") is True


def test_audit_hash_chain_detects_tampering():
    t0 = "2026-12-15T00:00:00+00:00"
    prev = "0" * 64
    h1 = compute_audit_hash(
        seq=1,
        created_at=t0,
        actor_type="admin",
        actor_id="u1",
        actor_label="admin@co.com",
        action="client.created",
        target_type="client",
        target_id="c1",
        details={"name": "Acme"},
        prev_hash=prev,
    )
    e1 = {
        "seq": 1,
        "created_at": t0,
        "actor_type": "admin",
        "actor_id": "u1",
        "actor_label": "admin@co.com",
        "action": "client.created",
        "target_type": "client",
        "target_id": "c1",
        "details": {"name": "Acme"},
        "prev_hash": prev,
        "entry_hash": h1,
    }
    assert verify_audit_chain([e1]) == {"ok": True, "checked": 1, "broken_at": None}
    tampered = {**e1, "details": {"name": "Evil"}}
    assert verify_audit_chain([tampered]) == {"ok": False, "checked": 1, "broken_at": 1}


def test_full_licensing_lifecycle_with_inmemory_repo():
    from app.repository import InMemoryRepository

    now = [datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)]
    repo = InMemoryRepository(PEPPER, clock=lambda: now[0])
    assert repo.ping() is True

    # Seeded packs are Camunda, Temporal, Kogito, and configurable
    packs = repo.list_packs()
    slugs = {p["slug"] for p in packs}
    assert {"camunda", "temporal", "kogito"}.issubset(slugs)

    custom = repo.create_pack({"slug": "pega-bridge", "name": "Pega Bridge", "description": "Custom pack"}, ADMIN)
    cap_custom = repo.create_capability(custom["id"], {"slug": "pega-export", "name": "Pega Exporter", "description": ""}, ADMIN)
    assert cap_custom is not None

    client = repo.create_client({"name": "Northwind Logistics", "contact_name": "Jane Doe", "contact_email": "jane@northwind.com"}, ADMIN)
    cam_pack = next(p for p in packs if p["slug"] == "camunda")
    cam8_cap = next(c for c in cam_pack["capabilities"] if c["slug"] == "camunda8-e2e")

    created = repo.create_code(
        {
            "client_id": client["id"],
            "capability_ids": [cam8_cap["id"], cap_custom["id"]],
            "max_installations": 2,
            "expires_in_days": 30,
        },
        ADMIN,
    )
    raw_code = created["code"]
    assert raw_code.startswith("ork_")
    assert created["record"]["code_prefix"] == raw_code[:10]

    # First activation succeeds and returns ONLY purchased capabilities
    act1 = repo.activate_code({"code": raw_code, "machine_id": "machine-A", "hostname": "srv-1", "os_info": "linux", "cli_version": "0.1.0"})
    assert act1["client"]["name"] == "Northwind Logistics"
    assert {c["capability_slug"] for c in act1["capabilities"]} == {"camunda8-e2e", "pega-export"}
    assert act1["distribution"]["manifest_ready"] is False

    # Duplicate redemption from same machine is rejected
    with pytest.raises(PermissionError, match="not valid"):
        repo.activate_code({"code": raw_code, "machine_id": "machine-A", "hostname": "srv-1"})

    # Second machine succeeds (max_installations=2)
    act2 = repo.activate_code({"code": raw_code, "machine_id": "machine-B", "hostname": "srv-2"})
    assert act2["activation_id"] != act1["activation_id"]

    # Third machine fails because max_installations=2 is exhausted
    with pytest.raises(PermissionError, match="not valid"):
        repo.activate_code({"code": raw_code, "machine_id": "machine-C", "hostname": "srv-3"})

    # Revoking an installation works
    insts = repo.list_installations(client_id=client["id"])
    assert len(insts) == 2
    revoked_inst = repo.revoke_installation(insts[0]["id"], "Decommissioned", ADMIN)
    assert revoked_inst["status"] == "revoked"

    # Revoking a second code blocks activation
    created2 = repo.create_code(
        {"client_id": client["id"], "capability_ids": [cam8_cap["id"]], "max_installations": 1, "expires_in_days": 10},
        ADMIN,
    )
    repo.revoke_code(created2["record"]["id"], "Cancelled order", ADMIN)
    with pytest.raises(PermissionError, match="not valid"):
        repo.activate_code({"code": created2["code"], "machine_id": "machine-D"})

    # Audit chain remains intact and never stores the raw access code
    audit = repo.list_audit(limit=100)
    assert audit["chain"]["ok"] is True
    for entry in audit["entries"]:
        assert raw_code not in str(entry["details"])
        assert created2["code"] not in str(entry["details"])

    # Expiry blocks activation
    created3 = repo.create_code(
        {"client_id": client["id"], "capability_ids": [cam8_cap["id"]], "max_installations": 1, "expires_in_days": 1},
        ADMIN,
    )
    now[0] += timedelta(days=2)
    with pytest.raises(PermissionError, match="not valid"):
        repo.activate_code({"code": created3["code"], "machine_id": "machine-E"})

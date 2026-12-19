"""Concurrency acceptance against a disposable PostgreSQL server (item 10).

Skipped unless BOARD_TEST_DATABASE_URL points at a throwaway server whose role may create databases, e.g.
    postgresql://postgres:pw@127.0.0.1:55432/postgres
Every test run creates and drops its own database; nothing else on the server is touched.
"""
from __future__ import annotations

import os
import sys
import threading
import uuid
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

ADMIN_URL = os.environ.get("BOARD_TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="BOARD_TEST_DATABASE_URL (disposable PostgreSQL) not set")

psycopg = pytest.importorskip("psycopg")

from app.pg_repository import PostgresRepository  # noqa: E402

PEPPER = "test-access-code-pepper-at-least-32-chars"
MIGRATIONS = sorted((API_ROOT.parent / "supabase" / "migrations").glob("*.sql"))
ACTOR = {"id": "synthetic-admin", "label": "synthetic@example.test"}


@pytest.fixture()
def dsn():
    name = "board_test_" + uuid.uuid4().hex[:12]
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    base = ADMIN_URL.rsplit("/", 1)[0]
    url = f"{base}/{name}"
    with psycopg.connect(url, autocommit=True) as conn:
        for path in MIGRATIONS:
            conn.execute(path.read_text(encoding="utf-8"))
    try:
        yield url
    finally:
        with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def _issue(repo: PostgresRepository, seats: int = 1, request_id: str | None = None):
    client = repo.create_client({"name": "Synthetic Co", "contact_name": "", "contact_email": "", "notes": ""}, ACTOR)
    cap = repo.list_packs()[0]["capabilities"][0]["id"]
    return repo.create_code(
        {"client_id": client["id"], "capability_ids": [cap], "max_installations": seats, "expires_in_days": 5,
         "release_profile": "default", "request_id": request_id},
        ACTOR,
    )


def _race(workers):
    results: list[object] = [None] * len(workers)

    def run(i, fn):
        try:
            results[i] = fn()
        except Exception as exc:  # noqa: BLE001
            results[i] = exc

    barrier = threading.Barrier(len(workers))

    def wrapped(i, fn):
        barrier.wait()
        run(i, fn)

    threads = [threading.Thread(target=wrapped, args=(i, fn)) for i, fn in enumerate(workers)]
    [t.start() for t in threads]
    [t.join(timeout=60) for t in threads]
    return results


def _counts(dsn_url: str, code_id: str):
    with psycopg.connect(dsn_url) as conn:
        used = conn.execute("SELECT used_installations FROM access_codes WHERE id=%s", (code_id,)).fetchone()[0]
        rows = conn.execute("SELECT count(*) FROM installations WHERE code_id=%s", (code_id,)).fetchone()[0]
        acts = conn.execute("SELECT count(*) FROM audit_logs WHERE action='code.activated'").fetchone()[0]
        denied = conn.execute("SELECT count(*) FROM audit_logs WHERE action='code.activation_denied'").fetchone()[0]
    return used, rows, acts, denied


def test_two_replicas_race_for_the_final_seat(dsn):
    replica_a, replica_b = PostgresRepository(dsn, PEPPER), PostgresRepository(dsn, PEPPER)
    try:
        issued = _issue(replica_a, seats=1)
        code = issued["code"]
        workers = [
            (lambda r=(replica_a if i % 2 == 0 else replica_b), m=f"machine-{i}": r.activate_code({"code": code, "machine_id": m}))
            for i in range(10)
        ]
        results = _race(workers)
        ok = [r for r in results if isinstance(r, dict)]
        denied = [r for r in results if isinstance(r, PermissionError)]
        assert len(ok) == 1, results
        assert len(denied) == 9, results
        used, rows, acts, denials = _counts(dsn, issued["record"]["id"])
        assert (used, rows, acts, denials) == (1, 1, 1, 9)
        assert replica_a.list_audit()["chain"]["ok"] is True
    finally:
        replica_a.close()
        replica_b.close()


def test_same_machine_retry_never_takes_a_second_seat(dsn):
    repo = PostgresRepository(dsn, PEPPER)
    try:
        issued = _issue(repo, seats=3)
        code = issued["code"]
        results = _race([lambda: repo.activate_code({"code": code, "machine_id": "same-machine"}) for _ in range(6)])
        assert sum(isinstance(r, dict) for r in results) == 1, results
        used, rows, _, _ = _counts(dsn, issued["record"]["id"])
        assert (used, rows) == (1, 1)
    finally:
        repo.close()


def test_duplicate_issuance_request_is_a_recoverable_conflict_not_a_second_code(dsn):
    from app.repository import DuplicateRequestError

    repo = PostgresRepository(dsn, PEPPER)
    try:
        request_id = str(uuid.uuid4())
        issued = _issue(repo, request_id=request_id)
        cap = repo.list_packs()[0]["capabilities"][0]["id"]
        with pytest.raises(DuplicateRequestError):
            repo.create_code({"client_id": issued["record"]["client_id"], "capability_ids": [cap], "max_installations": 1,
                              "expires_in_days": 5, "release_profile": "default", "request_id": request_id}, ACTOR)
        assert len(repo.list_codes()) == 1
        # the repository is still usable after the conflict
        assert repo.ping()
    finally:
        repo.close()


def test_code_revocation_blocks_new_activation_but_not_existing_installation(dsn):
    repo = PostgresRepository(dsn, PEPPER)
    try:
        issued = _issue(repo, seats=2)
        code = issued["code"]
        first = repo.activate_code({"code": code, "machine_id": "machine-a"})
        repo.revoke_code(issued["record"]["id"], "synthetic test", ACTOR)
        with pytest.raises(PermissionError):
            repo.activate_code({"code": code, "machine_id": "machine-b"})
        installs = repo.list_installations()
        assert [i["status"] for i in installs] == ["active"], "revoking a code must not silently end an installation"
        assert first["activation_id"] == installs[0]["id"]
        repo.revoke_installation(installs[0]["id"], "synthetic", ACTOR)
        assert repo.list_installations()[0]["status"] == "revoked"
    finally:
        repo.close()


def test_audit_history_is_accurate_and_holds_no_raw_code(dsn):
    repo = PostgresRepository(dsn, PEPPER)
    try:
        issued = _issue(repo, seats=1)
        code = issued["code"]
        repo.activate_code({"code": code, "machine_id": "machine-a"})
        with pytest.raises(PermissionError):
            repo.activate_code({"code": code, "machine_id": "machine-b"})
        audit = repo.list_audit()
        assert audit["chain"]["ok"] is True
        assert [e["action"] for e in audit["entries"] if e["action"].startswith("code.")][-3:] == [
            "code.generated", "code.activated", "code.activation_denied",
        ] or {"code.generated", "code.activated", "code.activation_denied"} <= {e["action"] for e in audit["entries"]}
        assert code not in repr(audit)
    finally:
        repo.close()

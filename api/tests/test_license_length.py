"""License length, renewal after a revocation, and which codes still need their images. The same checks run on both repositories."""
from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.repository import InMemoryRepository  # noqa: E402

PEPPER = "test-access-code-pepper-at-least-32-chars"
ACTOR = {"id": "synthetic-admin", "label": "synthetic@example.test"}
ADMIN_URL = os.environ.get("BOARD_TEST_DATABASE_URL", "")
SOON = timedelta(minutes=5)


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.skipif(not ADMIN_URL, reason="BOARD_TEST_DATABASE_URL not set"))])
def world(request):
    """(repository, shift): `shift(days)` makes everything that happened so far that many days older."""
    if request.param == "memory":
        clock = {"now": datetime.now(timezone.utc)}
        yield InMemoryRepository(PEPPER, clock=lambda: clock["now"]), lambda days: clock.update(now=clock["now"] + timedelta(days=days)), lambda: clock["now"]
        return
    import psycopg

    from app.pg_repository import PostgresRepository

    name = "board_test_" + uuid.uuid4().hex[:12]
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    url = f'{ADMIN_URL.rsplit("/", 1)[0]}/{name}'
    with psycopg.connect(url, autocommit=True) as conn:
        for path in sorted((API_ROOT.parent / "supabase" / "migrations").glob("*.sql")):
            conn.execute(path.read_text(encoding="utf-8"))
    repo = PostgresRepository(url, PEPPER)

    def shift(days: int) -> None:
        with psycopg.connect(url, autocommit=True) as conn:
            d = timedelta(days=days)
            conn.execute("UPDATE access_codes SET expires_at = expires_at - %s, revoked_at = revoked_at - %s", (d, d))
            conn.execute("UPDATE installations SET license_expires_at = license_expires_at - %s, revoked_at = revoked_at - %s", (d, d))
            conn.execute("UPDATE business_clients SET suspended_at = suspended_at - %s", (d,))

    try:
        yield repo, shift, lambda: datetime.now(timezone.utc)
    finally:
        repo.close()
        with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def issue(repo, **over):
    client = repo.create_client({"name": "Synthetic Co"}, ACTOR)
    cap = next(p for p in repo.list_packs() if p["slug"] == "temporal")["capabilities"][0]["id"]
    made = repo.create_code({"client_id": client["id"], "capability_ids": [cap], "max_installations": 1, "expires_in_days": 5,
                             "license_days": 90, "deployment_model": "local-docker", "release_profile": "default", **over}, ACTOR)
    return client, made["code"], made["record"]


def redeem(repo, code, machine="m1", step="commit"):
    return repo.activate_code({"code": code, "machine_id": machine, "expected_capabilities": ["temporal/temporal-e2e"]}, distribution=step)


def close_to(value, expected):
    return abs(value - expected) < SOON


def test_the_license_starts_at_activation_and_outlives_the_code(world):
    repo, shift, now = world
    _, code, record = issue(repo)
    assert (record["license_days"], record["deployment_model"]) == (90, "local-docker")
    shift(3)
    assert close_to(redeem(repo, code, step="preview")["expires_at"], now() + timedelta(days=90))
    first = redeem(repo, code)
    assert first["license_days"] == 90 and close_to(first["expires_at"], now() + timedelta(days=90))
    shift(30)  # the code itself has expired
    assert repo.list_codes()[0]["status"] == "expired"
    again = redeem(repo, code)
    assert again["activation_id"] == first["activation_id"] and close_to(again["expires_at"], now() + timedelta(days=60))
    assert close_to(repo.distribution_grant(first["activation_id"])["expires_at"], now() + timedelta(days=60))
    with pytest.raises(PermissionError):
        redeem(repo, code, machine="m2")
    shift(61)
    with pytest.raises(PermissionError):
        redeem(repo, code)
    with pytest.raises(PermissionError):
        repo.distribution_grant(first["activation_id"])


def test_a_code_without_a_length_ends_its_license_with_itself(world):
    repo, _, now = world
    _, code, _ = issue(repo, license_days=None)
    assert close_to(redeem(repo, code)["expires_at"], now() + timedelta(days=5))


@pytest.mark.parametrize("how", ["code", "installation", "client"])
def test_a_revoked_installation_may_renew_for_seven_days(world, how):
    repo, shift, now = world
    client, code, record = issue(repo)
    act = redeem(repo, code)["activation_id"]
    state = repo.distribution_license(act)
    assert state["revoked"] is False and state["client_id"] == client["id"] and close_to(state["expires_at"], now() + timedelta(days=90))
    if how == "code":
        repo.revoke_code(record["id"], "test", ACTOR)
    elif how == "installation":
        repo.revoke_installation(act, "test", ACTOR)
    else:
        repo.update_client(client["id"], {"status": "suspended"}, ACTOR)
    with pytest.raises(PermissionError):
        repo.distribution_grant(act)  # no more images, at once
    with pytest.raises(PermissionError):
        redeem(repo, code)
    shift(2)
    if how == "client":
        repo.update_client(client["id"], {"notes": "an edit does not start the seven days again"}, ACTOR)
    state = repo.distribution_license(act)
    assert state["revoked"] is True and close_to(state["expires_at"], now() + timedelta(days=5))
    if how == "client":
        repo.update_client(client["id"], {"status": "active"}, ACTOR)
        assert repo.distribution_license(act)["revoked"] is False


def test_open_codes_are_those_with_a_free_seat(world):
    repo, shift, _ = world
    client, code, record = issue(repo, max_installations=2)
    expected = [{"client_id": client["id"], "capabilities": ["temporal/temporal-e2e"], "profile": "default"}]
    assert repo.open_codes() == expected
    redeem(repo, code)
    assert repo.open_codes() == expected
    redeem(repo, code, machine="m2")
    assert repo.open_codes() == []
    _, _, other = issue(repo)
    assert len(repo.open_codes()) == 1
    repo.revoke_code(other["id"], "test", ACTOR)
    issue(repo)
    shift(6)
    assert repo.open_codes() == []


def test_an_unknown_installation_is_refused(world):
    with pytest.raises(PermissionError):
        world[0].distribution_license("nope")

"""InstaBox sleeps: the board wakes it for an operator only, and keeps the copy of its records."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API_ROOT))
sys.path.insert(0, str(API_ROOT / "tests"))

from app.distribution import wake_license_server  # noqa: E402
from app.repository import BACKUPS_KEPT, InMemoryRepository  # noqa: E402
from test_api_endpoints import PEPPER  # noqa: E402
from test_distribution_calls import TOKEN, board  # noqa: E402,F401
from test_postgres_concurrency import ADMIN_URL, dsn  # noqa: E402,F401

AWAKE = "/api/v1/admin/distribution/awake"
SAVE = "/api/v1/internal/distribution/backup"
SERVICE = {"Authorization": f"Bearer {TOKEN}"}


def test_the_uptime_check_leaves_the_license_server_alone_and_the_dashboard_wakes_it(board):
    client, _, _, seen, answers = board
    answers[("GET", "/healthz")] = (200, {"ok": True})
    assert client.get("/health").status_code == 200 and client.head("/health").status_code == 200
    assert seen == []
    assert client.get("/api/v1/admin/dashboard").status_code == 200
    assert seen == [("GET", "/healthz", None, None)]  # and no service token is sent


def test_awake_says_whether_the_server_answers(board):
    client, _, _, _, answers = board
    answers[("GET", "/healthz")] = (503, {})
    assert client.get(AWAKE).json() == {"awake": False}
    answers[("GET", "/healthz")] = (200, {"ok": True})
    assert client.get(AWAKE).json() == {"awake": True}
    assert client.get(AWAKE, headers={"Authorization": ""}).status_code == 401


def test_a_sleeping_server_never_breaks_the_dashboard():
    from app.config import Settings
    for url in ("http://127.0.0.1:9", ""):
        assert wake_license_server(Settings(_env_file=None, distribution_service_url=url, distribution_service_token=TOKEN), timeout=2) is False


def test_backup_is_kept_for_the_service_only_and_an_older_one_is_refused(board):
    client, *_ = board
    assert client.post(SAVE, json={"seq": 1, "data": "AAAA"}).status_code == 403  # an operator's sign-in is not the service token
    assert client.post(SAVE + "-latest", json={}, headers=SERVICE).json() == {"seq": 0, "data": None}
    assert client.post(SAVE, json={"seq": 5, "data": "AAAA"}, headers=SERVICE).json() == {"saved": True}
    assert client.post(SAVE, json={"seq": 5, "data": "BBBB"}, headers=SERVICE).status_code == 200
    assert client.post(SAVE, json={"seq": 2, "data": "CCCC"}, headers=SERVICE).status_code == 409
    assert client.post(SAVE + "-latest", json={}, headers=SERVICE).json() == {"seq": 5, "data": "BBBB"}


def _check_store(repo):
    for seq in range(1, BACKUPS_KEPT + 6):
        assert repo.save_distribution_backup(seq, f"copy{seq}") is True
    assert repo.save_distribution_backup(3, "old") is False
    assert repo.latest_distribution_backup() == {"seq": BACKUPS_KEPT + 5, "data": f"copy{BACKUPS_KEPT + 5}"}


def test_memory_store_keeps_the_newest_copies():
    repo = InMemoryRepository(PEPPER)
    _check_store(repo)
    assert len(repo.backups) == BACKUPS_KEPT


@pytest.mark.skipif(not ADMIN_URL, reason="BOARD_TEST_DATABASE_URL (disposable PostgreSQL) not set")
def test_postgres_store_keeps_the_newest_copies_and_says_when_the_table_is_missing(dsn):
    import psycopg
    from app.pg_repository import PostgresRepository
    repo = PostgresRepository(dsn, PEPPER)
    try:
        assert repo.latest_distribution_backup() is None
        _check_store(repo)
        with psycopg.connect(dsn, autocommit=True) as conn:
            assert conn.execute("SELECT count(*) FROM public.license_server_backups").fetchone()[0] == BACKUPS_KEPT
            assert conn.execute("SELECT relrowsecurity FROM pg_class WHERE relname = 'license_server_backups'").fetchone()[0] is True
            conn.execute("DROP TABLE public.license_server_backups")
        with pytest.raises(LookupError):
            repo.save_distribution_backup(99, "x")
        with pytest.raises(LookupError):
            repo.latest_distribution_backup()
    finally:
        repo.close()

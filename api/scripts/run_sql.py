from __future__ import annotations

import sys
from pathlib import Path

import psycopg

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.config import get_settings  # noqa: E402


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python run_sql.py <path-to-sql-file>")
        return 2
    sql_path = Path(sys.argv[1])
    sql_text = sql_path.read_text(encoding="utf-8")
    settings = get_settings()
    if not settings.database_url:
        print("DATABASE_URL is not configured.")
        return 1
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(sql_text)
        conn.commit()
    print(f"Applied {sql_path.name} successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from psycopg.errors import UndefinedTable, UniqueViolation
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .repository import BACKUPS_KEPT, DUPLICATE_REQUEST_MESSAGE, DuplicateRequestError, license_end, license_state, new_license_end
from .security import (
    compute_audit_hash,
    generate_access_code,
    hash_access_code,
    is_valid_code_format,
    validate_pepper,
    verify_audit_chain,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _code_status(row: dict[str, Any], now: datetime) -> str:
    if row["revoked_at"] is not None:
        return "revoked"
    if row["expires_at"] <= now:
        return "expired"
    if row["used_installations"] >= row["max_installations"]:
        return "exhausted"
    return "active"


class PostgresRepository:
    """Supabase Postgres repository using psycopg connection pool and atomic transactions."""

    def __init__(self, database_url: str, pepper: str) -> None:
        validate_pepper(pepper)
        self.pepper = pepper
        self.pool = ConnectionPool(conninfo=database_url, min_size=1, max_size=10, kwargs={"row_factory": dict_row})

    def close(self) -> None:
        self.pool.close()

    def ping(self) -> bool:
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            row = cur.fetchone()
            return row is not None

    def _append_audit(
        self,
        cur: Any,
        *,
        actor_type: str,
        actor_id: str,
        actor_label: str,
        action: str,
        target_type: str,
        target_id: str,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        # Serialize audit chain writes using a transaction-scoped advisory lock
        cur.execute("SELECT pg_advisory_xact_lock(90421001)")
        cur.execute("SELECT seq, entry_hash FROM public.audit_logs ORDER BY seq DESC LIMIT 1")
        last = cur.fetchone()
        next_seq = (last["seq"] + 1) if last else 1
        prev_hash = last["entry_hash"] if last else ("0" * 64)
        now = _utcnow()
        safe_details = details or {}
        entry_hash = compute_audit_hash(
            seq=next_seq,
            created_at=now.isoformat(),
            actor_type=actor_type,
            actor_id=actor_id,
            actor_label=actor_label,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=safe_details,
            prev_hash=prev_hash,
        )
        cur.execute(
            """
            INSERT INTO public.audit_logs
              (seq, actor_type, actor_id, actor_label, action, target_type, target_id, details, prev_hash, entry_hash, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)
            RETURNING *
            """,
            (
                next_seq,
                actor_type,
                actor_id,
                actor_label,
                action,
                target_type,
                target_id,
                json.dumps(safe_details),
                prev_hash,
                entry_hash,
                now,
            ),
        )
        return cur.fetchone()

    def get_dashboard(self) -> dict[str, Any]:
        now = _utcnow()
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT status, count(*) AS c FROM public.business_clients GROUP BY status")
            client_counts = {r["status"]: r["c"] for r in cur.fetchall()}
            cur.execute("SELECT count(*) AS c FROM public.technology_packs WHERE is_active = true")
            active_packs = cur.fetchone()["c"]
            cur.execute("SELECT count(*) AS c FROM public.pack_capabilities WHERE is_active = true")
            active_caps = cur.fetchone()["c"]
            cur.execute(
                """
                SELECT count(*) AS c FROM public.access_codes
                WHERE revoked_at IS NULL AND expires_at > %s AND used_installations < max_installations
                """,
                (now,),
            )
            active_codes = cur.fetchone()["c"]
            cur.execute("SELECT count(*) AS c FROM public.installations WHERE status = 'active'")
            active_inst = cur.fetchone()["c"]
            cur.execute("SELECT * FROM public.audit_logs ORDER BY seq DESC LIMIT 10")
            recent_audit = [{**r, "id": str(r["id"])} for r in cur.fetchall()]
            return {
                "active_clients": client_counts.get("active", 0),
                "suspended_clients": client_counts.get("suspended", 0),
                "active_packs": active_packs,
                "active_capabilities": active_caps,
                "active_codes": active_codes,
                "active_installations": active_inst,
                "recent_audit": recent_audit,
            }

    def list_clients(self, search: str = "", status: str = "") -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if status:
            clauses.append("status = %s")
            params.append(status)
        if search.strip():
            q = f"%{search.strip()}%"
            clauses.append("(name ILIKE %s OR contact_name ILIKE %s OR contact_email ILIKE %s)")
            params.extend([q, q, q])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute(f"SELECT * FROM public.business_clients {where} ORDER BY created_at DESC", params)
            return [{**r, "id": str(r["id"])} for r in cur.fetchall()]

    def create_client(self, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any]:
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.business_clients (name, contact_name, contact_email, notes)
                VALUES (%s, %s, %s, %s)
                RETURNING *
                """,
                (
                    data["name"].strip(),
                    data.get("contact_name", "").strip(),
                    data.get("contact_email", "").strip(),
                    data.get("notes", "").strip(),
                ),
            )
            row = cur.fetchone()
            self._append_audit(
                cur,
                actor_type="admin",
                actor_id=actor["id"],
                actor_label=actor["label"],
                action="client.created",
                target_type="client",
                target_id=str(row["id"]),
                details={"name": row["name"]},
            )
            conn.commit()
            return {**row, "id": str(row["id"])}

    def update_client(self, client_id: str, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any] | None:
        fields = []
        params: list[Any] = []
        for k in ("name", "contact_name", "contact_email", "notes", "status"):
            if data.get(k) is not None:
                fields.append(f"{k} = %s")
                params.append(data[k].strip() if isinstance(data[k], str) else data[k])
        if not fields:
            with self.pool.connection() as conn, conn.cursor() as cur:
                cur.execute("SELECT * FROM public.business_clients WHERE id = %s", (client_id,))
                row = cur.fetchone()
                return {**row, "id": str(row["id"])} if row else None
        if data.get("status") == "suspended":
            fields.append("suspended_at = COALESCE(suspended_at, now())")
        elif data.get("status") is not None:
            fields.append("suspended_at = NULL")
        fields.append("updated_at = now()")
        params.append(client_id)
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute(f"UPDATE public.business_clients SET {', '.join(fields)} WHERE id = %s RETURNING *", params)
            row = cur.fetchone()
            if not row:
                return None
            self._append_audit(
                cur,
                actor_type="admin",
                actor_id=actor["id"],
                actor_label=actor["label"],
                action="client.updated",
                target_type="client",
                target_id=str(row["id"]),
                details={"status": row["status"], "name": row["name"]},
            )
            conn.commit()
            return {**row, "id": str(row["id"])}

    def list_packs(self) -> list[dict[str, Any]]:
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM public.technology_packs ORDER BY name ASC")
            packs = cur.fetchall()
            cur.execute("SELECT * FROM public.pack_capabilities ORDER BY name ASC")
            caps = cur.fetchall()
        by_pack: dict[str, list[dict[str, Any]]] = {}
        for c in caps:
            pid = str(c["pack_id"])
            by_pack.setdefault(pid, []).append({**c, "id": str(c["id"]), "pack_id": pid})
        return [{**p, "id": str(p["id"]), "capabilities": by_pack.get(str(p["id"]), [])} for p in packs]

    def create_pack(self, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any]:
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.technology_packs (slug, name, description)
                VALUES (%s, %s, %s)
                RETURNING *
                """,
                (data["slug"], data["name"].strip(), data.get("description", "").strip()),
            )
            row = cur.fetchone()
            self._append_audit(
                cur,
                actor_type="admin",
                actor_id=actor["id"],
                actor_label=actor["label"],
                action="pack.created",
                target_type="pack",
                target_id=str(row["id"]),
                details={"slug": row["slug"]},
            )
            conn.commit()
            return {**row, "id": str(row["id"]), "capabilities": []}

    def update_pack(self, pack_id: str, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any] | None:
        fields = []
        params: list[Any] = []
        for k in ("name", "description", "is_active"):
            if data.get(k) is not None:
                fields.append(f"{k} = %s")
                params.append(data[k].strip() if isinstance(data[k], str) else data[k])
        with self.pool.connection() as conn, conn.cursor() as cur:
            if fields:
                cur.execute(f"UPDATE public.technology_packs SET {', '.join(fields)} WHERE id = %s RETURNING *", [*params, pack_id])
            else:
                cur.execute("SELECT * FROM public.technology_packs WHERE id = %s", (pack_id,))
            row = cur.fetchone()
            if not row:
                return None
            if fields:
                self._append_audit(
                    cur,
                    actor_type="admin",
                    actor_id=actor["id"],
                    actor_label=actor["label"],
                    action="pack.updated",
                    target_type="pack",
                    target_id=str(row["id"]),
                    details={"is_active": row["is_active"]},
                )
                conn.commit()
            cur.execute("SELECT * FROM public.pack_capabilities WHERE pack_id = %s ORDER BY name ASC", (pack_id,))
            caps = [{**c, "id": str(c["id"]), "pack_id": str(c["pack_id"])} for c in cur.fetchall()]
            return {**row, "id": str(row["id"]), "capabilities": caps}

    def create_capability(self, pack_id: str, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any] | None:
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM public.technology_packs WHERE id = %s", (pack_id,))
            if not cur.fetchone():
                return None
            cur.execute(
                """
                INSERT INTO public.pack_capabilities (pack_id, slug, name, description)
                VALUES (%s, %s, %s, %s)
                RETURNING *
                """,
                (pack_id, data["slug"], data["name"].strip(), data.get("description", "").strip()),
            )
            row = cur.fetchone()
            self._append_audit(
                cur,
                actor_type="admin",
                actor_id=actor["id"],
                actor_label=actor["label"],
                action="capability.created",
                target_type="capability",
                target_id=str(row["id"]),
                details={"slug": row["slug"], "pack_id": pack_id},
            )
            conn.commit()
            return {**row, "id": str(row["id"]), "pack_id": str(row["pack_id"])}

    def update_capability(self, cap_id: str, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any] | None:
        fields = []
        params: list[Any] = []
        for k in ("name", "description", "is_active"):
            if data.get(k) is not None:
                fields.append(f"{k} = %s")
                params.append(data[k].strip() if isinstance(data[k], str) else data[k])
        with self.pool.connection() as conn, conn.cursor() as cur:
            if fields:
                cur.execute(f"UPDATE public.pack_capabilities SET {', '.join(fields)} WHERE id = %s RETURNING *", [*params, cap_id])
            else:
                cur.execute("SELECT * FROM public.pack_capabilities WHERE id = %s", (cap_id,))
            row = cur.fetchone()
            if not row:
                return None
            if fields:
                self._append_audit(
                    cur,
                    actor_type="admin",
                    actor_id=actor["id"],
                    actor_label=actor["label"],
                    action="capability.updated",
                    target_type="capability",
                    target_id=str(row["id"]),
                    details={"is_active": row["is_active"]},
                )
                conn.commit()
            return {**row, "id": str(row["id"]), "pack_id": str(row["pack_id"])}

    def _hydrate_codes(self, cur: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not rows:
            return []
        now = _utcnow()
        code_ids = [r["id"] for r in rows]
        cur.execute(
            """
            SELECT acc.code_id, c.*
            FROM public.access_code_capabilities acc
            JOIN public.pack_capabilities c ON c.id = acc.capability_id
            WHERE acc.code_id = ANY(%s)
            ORDER BY c.name ASC
            """,
            (code_ids,),
        )
        caps_by_code: dict[str, list[dict[str, Any]]] = {}
        for row in cur.fetchall():
            cid = str(row["code_id"])
            caps_by_code.setdefault(cid, []).append(
                {
                    "id": str(row["id"]),
                    "pack_id": str(row["pack_id"]),
                    "slug": row["slug"],
                    "name": row["name"],
                    "description": row["description"],
                    "is_active": row["is_active"],
                    "created_at": row["created_at"],
                }
            )
        out = []
        for r in rows:
            rid = str(r["id"])
            out.append(
                {
                    "id": rid,
                    "client_id": str(r["client_id"]),
                    "client_name": r["client_name"],
                    "code_prefix": r["code_prefix"],
                    "release_profile": r.get("release_profile", "default"),
                    "license_days": r.get("license_days"),
                    "deployment_model": r.get("deployment_model", "local-docker"),
                    "max_installations": r["max_installations"],
                    "used_installations": r["used_installations"],
                    "status": _code_status(r, now),
                    "expires_at": r["expires_at"],
                    "revoked_at": r["revoked_at"],
                    "revoked_reason": r["revoked_reason"],
                    "created_by": r["created_by"],
                    "created_at": r["created_at"],
                    "capabilities": caps_by_code.get(rid, []),
                }
            )
        return out

    def list_codes(self, search: str = "", status: str = "", client_id: str = "") -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if client_id:
            clauses.append("ac.client_id = %s")
            params.append(client_id)
        if search.strip():
            q = f"%{search.strip()}%"
            clauses.append("(bc.name ILIKE %s OR ac.code_prefix ILIKE %s)")
            params.extend([q, q])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT ac.*, bc.name AS client_name
                FROM public.access_codes ac
                JOIN public.business_clients bc ON bc.id = ac.client_id
                {where}
                ORDER BY ac.created_at DESC
                """,
                params,
            )
            items = self._hydrate_codes(cur, cur.fetchall())
        if status:
            items = [i for i in items if i["status"] == status]
        return items

    def create_code(self, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any]:
        cap_ids = list(dict.fromkeys(data["capability_ids"]))
        if not cap_ids:
            raise ValueError("Select at least one capability.")
        raw_code = generate_access_code()
        code_hash = hash_access_code(raw_code, self.pepper)
        expires_at = _utcnow() + timedelta(days=data["expires_in_days"])

        try:
            return self._create_code(data, actor, cap_ids, raw_code, code_hash, expires_at)
        except UniqueViolation:
            raise DuplicateRequestError(DUPLICATE_REQUEST_MESSAGE) from None

    def _create_code(self, data: dict[str, Any], actor: dict[str, str], cap_ids: list[str], raw_code: str, code_hash: str, expires_at: datetime) -> dict[str, Any]:
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT id, name, status FROM public.business_clients WHERE id = %s", (data["client_id"],))
            client = cur.fetchone()
            if not client:
                raise ValueError("Selected business client was not found.")
            if client["status"] != "active":
                raise ValueError("Cannot generate an access code for a suspended business client.")

            cur.execute(
                "SELECT pc.id FROM public.pack_capabilities pc JOIN public.technology_packs tp ON tp.id = pc.pack_id WHERE pc.id = ANY(%s::uuid[]) AND pc.is_active = true AND tp.is_active = true",
                (cap_ids,),
            )
            found_caps = {str(r["id"]) for r in cur.fetchall()}
            if len(found_caps) != len(cap_ids):
                raise ValueError("One or more selected capabilities are invalid or inactive.")

            cur.execute(
                """
                INSERT INTO public.access_codes
                  (client_id, code_prefix, code_hash, max_installations, expires_at, created_by, release_profile, request_id, license_days, deployment_model)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (data["client_id"], raw_code[:10], code_hash, data["max_installations"], expires_at, actor["label"], data.get("release_profile", "default"), data.get("request_id"),
                 data.get("license_days"), data.get("deployment_model", "local-docker")),
            )
            row = cur.fetchone()
            for cid in cap_ids:
                cur.execute(
                    "INSERT INTO public.access_code_capabilities (code_id, capability_id) VALUES (%s, %s)",
                    (row["id"], cid),
                )
            self._append_audit(
                cur,
                actor_type="admin",
                actor_id=actor["id"],
                actor_label=actor["label"],
                action="code.generated",
                target_type="access_code",
                target_id=str(row["id"]),
                details={
                    "client_id": str(row["client_id"]),
                    "code_prefix": row["code_prefix"],
                    "max_installations": row["max_installations"],
                    "license_days": row["license_days"],
                    "deployment_model": row["deployment_model"],
                    "capability_count": len(cap_ids),
                },
            )
            conn.commit()
            hydrated = self._hydrate_codes(cur, [{**row, "client_name": client["name"]}])[0]
            return {"code": raw_code, "record": hydrated}

    def revoke_code(self, code_id: str, reason: str, actor: dict[str, str]) -> dict[str, Any] | None:
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.access_codes
                SET revoked_at = COALESCE(revoked_at, now()),
                    revoked_reason = CASE WHEN revoked_at IS NULL THEN %s ELSE revoked_reason END
                WHERE id = %s
                RETURNING *
                """,
                (reason.strip(), code_id),
            )
            row = cur.fetchone()
            if not row:
                return None
            cur.execute("SELECT name FROM public.business_clients WHERE id = %s", (row["client_id"],))
            client = cur.fetchone()
            self._append_audit(
                cur,
                actor_type="admin",
                actor_id=actor["id"],
                actor_label=actor["label"],
                action="code.revoked",
                target_type="access_code",
                target_id=str(row["id"]),
                details={"code_prefix": row["code_prefix"], "reason": row["revoked_reason"]},
            )
            conn.commit()
            return self._hydrate_codes(cur, [{**row, "client_name": client["name"] if client else ""}])[0]

    def list_installations(self, search: str = "", status: str = "", client_id: str = "") -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if client_id:
            clauses.append("i.client_id = %s")
            params.append(client_id)
        if status:
            clauses.append("i.status = %s")
            params.append(status)
        if search.strip():
            q = f"%{search.strip()}%"
            clauses.append("(bc.name ILIKE %s OR i.machine_id ILIKE %s OR i.hostname ILIKE %s)")
            params.extend([q, q, q])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT i.*, bc.name AS client_name, ac.code_prefix
                FROM public.installations i
                JOIN public.business_clients bc ON bc.id = i.client_id
                JOIN public.access_codes ac ON ac.id = i.code_id
                {where}
                ORDER BY i.activated_at DESC
                """,
                params,
            )
            return [
                {**r, "id": str(r["id"]), "code_id": str(r["code_id"]), "client_id": str(r["client_id"])}
                for r in cur.fetchall()
            ]

    def revoke_installation(self, inst_id: str, reason: str, actor: dict[str, str]) -> dict[str, Any] | None:
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.installations
                SET status = 'revoked', revoked_at = COALESCE(revoked_at, now())
                WHERE id = %s
                RETURNING *
                """,
                (inst_id,),
            )
            row = cur.fetchone()
            if not row:
                return None
            self._append_audit(
                cur,
                actor_type="admin",
                actor_id=actor["id"],
                actor_label=actor["label"],
                action="installation.revoked",
                target_type="installation",
                target_id=str(row["id"]),
                details={"machine_id": row["machine_id"], "reason": reason.strip()},
            )
            conn.commit()
            cur.execute("SELECT name FROM public.business_clients WHERE id = %s", (row["client_id"],))
            client = cur.fetchone()
            cur.execute("SELECT code_prefix FROM public.access_codes WHERE id = %s", (row["code_id"],))
            code = cur.fetchone()
            return {
                **row,
                "id": str(row["id"]),
                "code_id": str(row["code_id"]),
                "client_id": str(row["client_id"]),
                "client_name": client["name"] if client else "",
                "code_prefix": code["code_prefix"] if code else "",
            }

    def list_audit(self, search: str = "", action: str = "", limit: int = 100, offset: int = 0) -> dict[str, Any]:
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM public.audit_logs ORDER BY seq ASC")
            all_rows = cur.fetchall()
            chain = verify_audit_chain(
                [
                    {
                        "seq": r["seq"],
                        "created_at": r["created_at"].isoformat(),
                        "actor_type": r["actor_type"],
                        "actor_id": r["actor_id"],
                        "actor_label": r["actor_label"],
                        "action": r["action"],
                        "target_type": r["target_type"],
                        "target_id": r["target_id"],
                        "details": r["details"],
                        "prev_hash": r["prev_hash"],
                        "entry_hash": r["entry_hash"],
                    }
                    for r in all_rows
                ]
            )
            clauses = []
            params: list[Any] = []
            if action:
                clauses.append("action = %s")
                params.append(action)
            if search.strip():
                q = f"%{search.strip()}%"
                clauses.append("(action ILIKE %s OR actor_label ILIKE %s OR details::text ILIKE %s)")
                params.extend([q, q, q])
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            cur.execute(
                f"SELECT * FROM public.audit_logs {where} ORDER BY seq DESC LIMIT %s OFFSET %s",
                [*params, limit, offset],
            )
            entries = [{**r, "id": str(r["id"])} for r in cur.fetchall()]
            return {"chain": chain, "entries": entries}

    def activate_code(self, req: dict[str, Any], *, distribution: str | None = None) -> dict[str, Any]:
        raw_code = req.get("code", "")
        machine_id = req.get("machine_id", "").strip()
        hostname = req.get("hostname", "").strip()

        with self.pool.connection() as conn, conn.cursor() as cur:
            if not is_valid_code_format(raw_code) or not machine_id:
                self._append_audit(
                    cur,
                    actor_type="cli",
                    actor_id=machine_id or "unknown",
                    actor_label=hostname or "cli",
                    action="code.activation_denied",
                    target_type="access_code",
                    target_id="",
                    details={"reason": "malformed"},
                )
                conn.commit()
                raise PermissionError("This access code is not valid.")

            code_hash = hash_access_code(raw_code, self.pepper)
            cur.execute("SELECT * FROM public.access_codes WHERE code_hash = %s FOR UPDATE", (code_hash,))
            code_row = cur.fetchone()
            if not code_row:
                self._append_audit(
                    cur,
                    actor_type="cli",
                    actor_id=machine_id,
                    actor_label=hostname or "cli",
                    action="code.activation_denied",
                    target_type="access_code",
                    target_id="",
                    details={"reason": "unknown"},
                )
                conn.commit()
                raise PermissionError("This access code is not valid.")

            cur.execute("SELECT id, name, status FROM public.business_clients WHERE id = %s", (code_row["client_id"],))
            client = cur.fetchone()
            now = _utcnow()
            status = _code_status(code_row, now)
            cur.execute(
                "SELECT id, status, license_expires_at FROM public.installations WHERE code_id = %s AND machine_id = %s",
                (code_row["id"], machine_id),
            )
            dup = cur.fetchone()
            # A computer that is already activated can use the code again until its LICENSE ends, also when the code itself has expired or is used up.
            renewing = bool(distribution and dup and dup["status"] == "active" and status != "revoked" and license_end(dup, code_row) > now)
            if (status != "active" and not renewing) or not client or client["status"] != "active":
                reason = "client_suspended" if (client and client["status"] != "active") else status
                self._append_audit(
                    cur,
                    actor_type="cli",
                    actor_id=machine_id,
                    actor_label=hostname or "cli",
                    action="code.activation_denied",
                    target_type="access_code",
                    target_id=str(code_row["id"]),
                    details={"reason": reason, "code_prefix": code_row["code_prefix"]},
                )
                conn.commit()
                raise PermissionError("This access code is not valid.")

            if dup and not distribution:
                self._append_audit(
                    cur,
                    actor_type="cli",
                    actor_id=machine_id,
                    actor_label=hostname or "cli",
                    action="code.activation_denied",
                    target_type="access_code",
                    target_id=str(code_row["id"]),
                    details={"reason": "duplicate_machine", "code_prefix": code_row["code_prefix"]},
                )
                conn.commit()
                raise PermissionError("This access code is not valid.")

            cur.execute(
                """
                SELECT tp.slug AS pack_slug, tp.name AS pack_name,
                       pc.slug AS capability_slug, pc.name AS capability_name,
                       pc.is_active AS capability_active, tp.is_active AS pack_active
                FROM public.access_code_capabilities acc
                JOIN public.pack_capabilities pc ON pc.id = acc.capability_id
                JOIN public.technology_packs tp ON tp.id = pc.pack_id
                WHERE acc.code_id = %s
                ORDER BY tp.name ASC, pc.name ASC
                """,
                (code_row["id"],),
            )
            caps = cur.fetchall()
            if not caps or any(not cap["capability_active"] or not cap["pack_active"] for cap in caps):
                raise PermissionError("This access code is not valid.")
            if distribution:
                if dup and not renewing:
                    raise PermissionError("This access code is not valid.")
                actual = sorted(f'{cap["pack_slug"]}/{cap["capability_slug"]}' for cap in caps)
                if distribution == "commit" and actual != sorted(req.get("expected_capabilities") or []):
                    raise PermissionError("This access code is not valid.")
                if distribution == "preview" or dup:
                    return {"activation_id": str(dup["id"]) if dup else None,
                            "client": {"id": str(client["id"]), "name": client["name"]},
                            "capabilities": caps, "expires_at": license_end(dup, code_row) if dup else new_license_end(code_row, now),
                            "license_days": code_row["license_days"], "deployment_model": code_row["deployment_model"],
                            "profile": code_row.get("release_profile", "default")}

            cur.execute(
                "UPDATE public.access_codes SET used_installations = used_installations + 1 WHERE id = %s",
                (code_row["id"],),
            )
            inst_id = str(uuid.uuid4())
            license_expires_at = new_license_end(code_row, now)
            cur.execute(
                """
                INSERT INTO public.installations
                  (id, code_id, client_id, machine_id, hostname, os_info, cli_version, status, activated_at, last_seen_at, license_expires_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'active', %s, %s, %s)
                """,
                (
                    inst_id,
                    code_row["id"],
                    code_row["client_id"],
                    machine_id,
                    hostname,
                    req.get("os_info", "").strip(),
                    req.get("cli_version", "").strip(),
                    now,
                    now,
                    license_expires_at,
                ),
            )
            self._append_audit(
                cur,
                actor_type="cli",
                actor_id=machine_id,
                actor_label=hostname or machine_id,
                action="code.activated",
                target_type="installation",
                target_id=inst_id,
                details={
                    "code_id": str(code_row["id"]),
                    "code_prefix": code_row["code_prefix"],
                    "client_id": str(client["id"]),
                },
            )
            conn.commit()
            return {
                "activation_id": inst_id,
                "client": {"id": str(client["id"]), "name": client["name"]},
                "capabilities": caps,
                "profile": code_row.get("release_profile", "default"),
                "license_days": code_row["license_days"],
                "deployment_model": code_row["deployment_model"],
                "expires_at": license_expires_at,
                "distribution": {"registry_host": None, "repositories": [], "manifest_ready": False},
            }

    def distribution_grant(self, activation_id: str) -> dict[str, Any]:
        try:
            ident = uuid.UUID(activation_id)
        except ValueError:
            raise PermissionError("Inactive installation.") from None
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT i.client_id, c.id AS code_id, COALESCE(i.license_expires_at, c.expires_at) AS expires_at, c.release_profile
                FROM public.installations i
                JOIN public.access_codes c ON c.id = i.code_id
                JOIN public.business_clients b ON b.id = i.client_id
                WHERE i.id = %s AND i.status = 'active' AND b.status = 'active'
                  AND c.revoked_at IS NULL AND COALESCE(i.license_expires_at, c.expires_at) > now()
            """, (ident,))
            grant = cur.fetchone()
            if not grant:
                raise PermissionError("Inactive installation.")
            cur.execute("""
                SELECT tp.slug AS pack_slug, pc.slug AS capability_slug,
                       tp.is_active AS pack_active, pc.is_active AS capability_active
                FROM public.access_code_capabilities acc
                JOIN public.pack_capabilities pc ON pc.id = acc.capability_id
                JOIN public.technology_packs tp ON tp.id = pc.pack_id
                WHERE acc.code_id = %s
            """, (grant["code_id"],))
            caps = cur.fetchall()
            if not caps or any(not c["pack_active"] or not c["capability_active"] for c in caps):
                raise PermissionError("Inactive capability.")
            return {"client_id": str(grant["client_id"]),
                    "capabilities": sorted(f'{c["pack_slug"]}/{c["capability_slug"]}' for c in caps),
                    "expires_at": grant["expires_at"], "profile": grant["release_profile"]}

    def distribution_license(self, activation_id: str) -> dict[str, Any]:
        try:
            ident = uuid.UUID(activation_id)
        except ValueError:
            raise PermissionError("Unknown installation.") from None
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM public.installations WHERE id = %s", (ident,))
            inst = cur.fetchone()
            if not inst:
                raise PermissionError("Unknown installation.")
            cur.execute("SELECT * FROM public.access_codes WHERE id = %s", (inst["code_id"],))
            code = cur.fetchone()
            cur.execute("SELECT * FROM public.business_clients WHERE id = %s", (inst["client_id"],))
            return license_state(inst, code, cur.fetchone())

    def open_codes(self) -> list[dict[str, Any]]:
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT c.client_id, c.release_profile, array_agg(tp.slug || '/' || pc.slug ORDER BY tp.slug, pc.slug) AS capabilities
                FROM public.access_codes c
                JOIN public.access_code_capabilities acc ON acc.code_id = c.id
                JOIN public.pack_capabilities pc ON pc.id = acc.capability_id
                JOIN public.technology_packs tp ON tp.id = pc.pack_id
                WHERE c.revoked_at IS NULL AND c.expires_at > now() AND c.used_installations < c.max_installations
                GROUP BY c.id
            """)
            return [{"client_id": str(r["client_id"]), "capabilities": r["capabilities"], "profile": r["release_profile"]} for r in cur.fetchall()]

    def save_distribution_backup(self, seq: int, data: str) -> bool:
        """False when a newer copy is stored: an emptied license server must not push out the good copy. LookupError when migration 0006 was not run."""
        try:
            with self.pool.connection() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.license_server_backups (seq, data)
                    SELECT %(seq)s, %(data)s
                    WHERE NOT EXISTS (SELECT 1 FROM public.license_server_backups WHERE seq > %(seq)s)
                    ON CONFLICT (seq) DO UPDATE SET data = EXCLUDED.data, created_at = now()
                    """,
                    {"seq": seq, "data": data},
                )
                saved = cur.rowcount == 1
                if saved:
                    cur.execute(
                        "DELETE FROM public.license_server_backups WHERE seq NOT IN (SELECT seq FROM public.license_server_backups ORDER BY seq DESC LIMIT %s)",
                        (BACKUPS_KEPT,),
                    )
                return saved
        except UndefinedTable:
            raise LookupError("license_server_backups") from None

    def latest_distribution_backup(self) -> dict[str, Any] | None:
        try:
            with self.pool.connection() as conn, conn.cursor() as cur:
                cur.execute("SELECT seq, data FROM public.license_server_backups ORDER BY seq DESC LIMIT 1")
                row = cur.fetchone()
                return {"seq": row["seq"], "data": row["data"]} if row else None
        except UndefinedTable:
            raise LookupError("license_server_backups") from None

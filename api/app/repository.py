from __future__ import annotations

import uuid
from threading import RLock
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

from .security import (
    compute_audit_hash,
    generate_access_code,
    hash_access_code,
    is_valid_code_format,
    validate_pepper,
    verify_audit_chain,
)


class DuplicateRequestError(Exception):
    """An issuance request id was already used; the earlier code exists and must be found in the code list."""


DUPLICATE_REQUEST_MESSAGE = (
    "This issuance request already created a code. Find it in the code list; revoke and reissue if necessary."
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _code_status(row: dict[str, Any], now: datetime) -> str:
    if row["revoked_at"] is not None:
        return "revoked"
    if row["expires_at"] <= now:
        return "expired"
    if row["used_installations"] >= row["max_installations"]:
        return "exhausted"
    return "active"


REVOKE_GRACE_DAYS = 7


def new_license_end(code: dict[str, Any], now: datetime) -> datetime:
    """The end of a license that starts now. A code from before license lengths existed ends its licenses with itself."""
    days = code.get("license_days")
    return now + timedelta(days=days) if days else code["expires_at"]


def license_end(installation: dict[str, Any], code: dict[str, Any]) -> datetime:
    return installation.get("license_expires_at") or code["expires_at"]


def license_state(installation: dict[str, Any], code: dict[str, Any], client: dict[str, Any]) -> dict[str, Any]:
    """Until when an installation may renew its license: its end date, or seven days after the first of: installation revoked, code revoked, client suspended."""
    stops = [installation["revoked_at"], code["revoked_at"], client.get("suspended_at")]
    first = min((s for s in stops if s is not None), default=None)
    end = license_end(installation, code)
    if first is not None:
        end = min(end, first + timedelta(days=REVOKE_GRACE_DAYS))
    return {"client_id": str(client["id"]), "expires_at": end, "revoked": first is not None}


class Repository(Protocol):
    def ping(self) -> bool:
        return True

    def get_dashboard(self) -> dict[str, Any]: ...
    def ping(self) -> bool: ...
    def list_clients(self, search: str = "", status: str = "") -> list[dict[str, Any]]: ...
    def create_client(self, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any]: ...
    def update_client(self, client_id: str, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any] | None: ...
    def list_packs(self) -> list[dict[str, Any]]: ...
    def create_pack(self, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any]: ...
    def update_pack(self, pack_id: str, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any] | None: ...
    def create_capability(self, pack_id: str, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any] | None: ...
    def update_capability(self, cap_id: str, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any] | None: ...
    def list_codes(self, search: str = "", status: str = "", client_id: str = "") -> list[dict[str, Any]]: ...
    def create_code(self, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any]: ...
    def revoke_code(self, code_id: str, reason: str, actor: dict[str, str]) -> dict[str, Any] | None: ...
    def list_installations(self, search: str = "", status: str = "", client_id: str = "") -> list[dict[str, Any]]: ...
    def revoke_installation(self, inst_id: str, reason: str, actor: dict[str, str]) -> dict[str, Any] | None: ...
    def list_audit(self, search: str = "", action: str = "", limit: int = 100, offset: int = 0) -> dict[str, Any]: ...
    def activate_code(self, req: dict[str, Any], *, distribution: str | None = None) -> dict[str, Any]: ...
    def distribution_grant(self, activation_id: str) -> dict[str, Any]: ...
    def distribution_license(self, activation_id: str) -> dict[str, Any]: ...
    def open_codes(self) -> list[dict[str, Any]]: ...
    def save_distribution_backup(self, seq: int, data: str) -> bool: ...
    def latest_distribution_backup(self) -> dict[str, Any] | None: ...


#: How many copies of the license server's records are kept.
BACKUPS_KEPT = 30


class InMemoryRepository:
    """Thread-safe/deterministic in-memory repository for unit & API tests."""

    def __init__(self, pepper: str, *, seed_packs: bool = True, clock=utcnow) -> None:
        validate_pepper(pepper)
        self.pepper = pepper
        self.clock = clock
        self.clients: dict[str, dict[str, Any]] = {}
        self.packs: dict[str, dict[str, Any]] = {}
        self.capabilities: dict[str, dict[str, Any]] = {}
        self.codes: dict[str, dict[str, Any]] = {}
        self._code_lock = RLock()
        self.code_caps: dict[str, list[str]] = {}
        self.installations: dict[str, dict[str, Any]] = {}
        self.audit_logs: list[dict[str, Any]] = []
        self.backups: dict[int, str] = {}
        if seed_packs:
            self._seed_default_packs()

    def _seed_default_packs(self) -> None:
        sys_actor = {"id": "system", "label": "system"}
        cam = self.create_pack({"slug": "camunda", "name": "Camunda", "description": "Camunda 7 & 8 automation."}, sys_actor)
        tmp = self.create_pack({"slug": "temporal", "name": "Temporal", "description": "Temporal durable workflows and AI agents."}, sys_actor)
        kog = self.create_pack({"slug": "kogito", "name": "Kogito", "description": "Apache KIE Kogito automation."}, sys_actor)
        self.create_capability(cam["id"], {"slug": "camunda7-e2e", "name": "BRD to Camunda 7", "description": ""}, sys_actor)
        self.create_capability(cam["id"], {"slug": "camunda8-e2e", "name": "BRD to Camunda 8", "description": ""}, sys_actor)
        self.create_capability(cam["id"], {"slug": "camunda-c7-to-c8", "name": "Camunda 7 to Camunda 8", "description": ""}, sys_actor)
        self.create_capability(cam["id"], {"slug": "pega-to-camunda8", "name": "Pega to Camunda 8", "description": ""}, sys_actor)
        self.create_capability(tmp["id"], {"slug": "temporal-e2e", "name": "BRD to Temporal", "description": ""}, sys_actor)
        self.create_capability(kog["id"], {"slug": "kogito-e2e", "name": "BRD to Kogito", "description": ""}, sys_actor)

    def _append_audit(
        self,
        *,
        actor_type: str,
        actor_id: str,
        actor_label: str,
        action: str,
        target_type: str,
        target_id: str,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = self.clock()
        seq = len(self.audit_logs) + 1
        prev_hash = self.audit_logs[-1]["entry_hash"] if self.audit_logs else "0" * 64
        safe_details = details or {}
        entry_hash = compute_audit_hash(
            seq=seq,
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
        entry = {
            "id": str(uuid.uuid4()),
            "seq": seq,
            "actor_type": actor_type,
            "actor_id": actor_id,
            "actor_label": actor_label,
            "action": action,
            "target_type": target_type,
            "target_id": target_id,
            "details": safe_details,
            "prev_hash": prev_hash,
            "entry_hash": entry_hash,
            "created_at": now,
        }
        self.audit_logs.append(entry)
        return entry

    def ping(self) -> bool:
        return True

    def get_dashboard(self) -> dict[str, Any]:
        now = self.clock()
        return {
            "active_clients": sum(1 for c in self.clients.values() if c["status"] == "active"),
            "suspended_clients": sum(1 for c in self.clients.values() if c["status"] == "suspended"),
            "active_packs": sum(1 for p in self.packs.values() if p["is_active"]),
            "active_capabilities": sum(1 for c in self.capabilities.values() if c["is_active"]),
            "active_codes": sum(1 for c in self.codes.values() if _code_status(c, now) == "active"),
            "active_installations": sum(1 for i in self.installations.values() if i["status"] == "active"),
            "recent_audit": list(reversed(self.audit_logs[-10:])),
        }

    def list_clients(self, search: str = "", status: str = "") -> list[dict[str, Any]]:
        q = search.strip().lower()
        rows = list(self.clients.values())
        if status:
            rows = [r for r in rows if r["status"] == status]
        if q:
            rows = [
                r for r in rows
                if q in r["name"].lower() or q in r["contact_name"].lower() or q in r["contact_email"].lower()
            ]
        return sorted(rows, key=lambda r: r["created_at"], reverse=True)

    def create_client(self, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any]:
        now = self.clock()
        row = {
            "id": str(uuid.uuid4()),
            "name": data["name"].strip(),
            "contact_name": data.get("contact_name", "").strip(),
            "contact_email": data.get("contact_email", "").strip(),
            "notes": data.get("notes", "").strip(),
            "status": "active",
            "created_at": now,
            "updated_at": now,
        }
        self.clients[row["id"]] = row
        self._append_audit(
            actor_type="admin",
            actor_id=actor["id"],
            actor_label=actor["label"],
            action="client.created",
            target_type="client",
            target_id=row["id"],
            details={"name": row["name"]},
        )
        return row

    def update_client(self, client_id: str, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any] | None:
        row = self.clients.get(client_id)
        if not row:
            return None
        for k in ("name", "contact_name", "contact_email", "notes", "status"):
            if data.get(k) is not None:
                row[k] = data[k].strip() if isinstance(data[k], str) else data[k]
        row["updated_at"] = self.clock()
        if row["status"] != "suspended":
            row["suspended_at"] = None
        elif not row.get("suspended_at"):
            row["suspended_at"] = row["updated_at"]
        self._append_audit(
            actor_type="admin",
            actor_id=actor["id"],
            actor_label=actor["label"],
            action="client.updated",
            target_type="client",
            target_id=client_id,
            details={"status": row["status"], "name": row["name"]},
        )
        return row

    def list_packs(self) -> list[dict[str, Any]]:
        out = []
        for p in sorted(self.packs.values(), key=lambda x: x["name"].lower()):
            caps = [c for c in self.capabilities.values() if c["pack_id"] == p["id"]]
            caps.sort(key=lambda x: x["name"].lower())
            out.append({**p, "capabilities": caps})
        return out

    def create_pack(self, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any]:
        if any(p["slug"] == data["slug"] for p in self.packs.values()):
            raise ValueError(f"Pack slug '{data['slug']}' already exists.")
        now = self.clock()
        row = {
            "id": str(uuid.uuid4()),
            "slug": data["slug"],
            "name": data["name"].strip(),
            "description": data.get("description", "").strip(),
            "is_active": True,
            "created_at": now,
        }
        self.packs[row["id"]] = row
        self._append_audit(
            actor_type="system" if actor["id"] == "system" else "admin",
            actor_id=actor["id"],
            actor_label=actor["label"],
            action="pack.created",
            target_type="pack",
            target_id=row["id"],
            details={"slug": row["slug"]},
        )
        return {**row, "capabilities": []}

    def update_pack(self, pack_id: str, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any] | None:
        row = self.packs.get(pack_id)
        if not row:
            return None
        for k in ("name", "description", "is_active"):
            if data.get(k) is not None:
                row[k] = data[k].strip() if isinstance(data[k], str) else data[k]
        self._append_audit(
            actor_type="admin",
            actor_id=actor["id"],
            actor_label=actor["label"],
            action="pack.updated",
            target_type="pack",
            target_id=pack_id,
            details={"is_active": row["is_active"]},
        )
        caps = [c for c in self.capabilities.values() if c["pack_id"] == pack_id]
        return {**row, "capabilities": caps}

    def create_capability(self, pack_id: str, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any] | None:
        if pack_id not in self.packs:
            return None
        if any(c["slug"] == data["slug"] for c in self.capabilities.values()):
            raise ValueError(f"Capability slug '{data['slug']}' already exists.")
        now = self.clock()
        row = {
            "id": str(uuid.uuid4()),
            "pack_id": pack_id,
            "slug": data["slug"],
            "name": data["name"].strip(),
            "description": data.get("description", "").strip(),
            "is_active": True,
            "created_at": now,
        }
        self.capabilities[row["id"]] = row
        self._append_audit(
            actor_type="system" if actor["id"] == "system" else "admin",
            actor_id=actor["id"],
            actor_label=actor["label"],
            action="capability.created",
            target_type="capability",
            target_id=row["id"],
            details={"slug": row["slug"], "pack_id": pack_id},
        )
        return row

    def update_capability(self, cap_id: str, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any] | None:
        row = self.capabilities.get(cap_id)
        if not row:
            return None
        for k in ("name", "description", "is_active"):
            if data.get(k) is not None:
                row[k] = data[k].strip() if isinstance(data[k], str) else data[k]
        self._append_audit(
            actor_type="admin",
            actor_id=actor["id"],
            actor_label=actor["label"],
            action="capability.updated",
            target_type="capability",
            target_id=cap_id,
            details={"is_active": row["is_active"]},
        )
        return row

    def _format_code(self, row: dict[str, Any], now: datetime) -> dict[str, Any]:
        client = self.clients.get(row["client_id"], {})
        cap_ids = self.code_caps.get(row["id"], [])
        caps = [self.capabilities[cid] for cid in cap_ids if cid in self.capabilities]
        return {
            "id": row["id"],
            "client_id": row["client_id"],
            "client_name": client.get("name", "Unknown Client"),
            "code_prefix": row["code_prefix"],
            "release_profile": row.get("release_profile", "default"),
            "license_days": row.get("license_days"),
            "deployment_model": row.get("deployment_model", "local-docker"),
            "max_installations": row["max_installations"],
            "used_installations": row["used_installations"],
            "status": _code_status(row, now),
            "expires_at": row["expires_at"],
            "revoked_at": row["revoked_at"],
            "revoked_reason": row["revoked_reason"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
            "capabilities": caps,
        }

    def list_codes(self, search: str = "", status: str = "", client_id: str = "") -> list[dict[str, Any]]:
        now = self.clock()
        q = search.strip().lower()
        out = [self._format_code(r, now) for r in self.codes.values()]
        if client_id:
            out = [r for r in out if r["client_id"] == client_id]
        if status:
            out = [r for r in out if r["status"] == status]
        if q:
            out = [r for r in out if q in r["client_name"].lower() or q in r["code_prefix"].lower()]
        return sorted(out, key=lambda r: r["created_at"], reverse=True)

    def create_code(self, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any]:
        with self._code_lock:
            return self._create_code(data, actor)

    def _create_code(self, data: dict[str, Any], actor: dict[str, str]) -> dict[str, Any]:
        request_id = data.get("request_id")
        if request_id and any(row.get("request_id") == request_id for row in self.codes.values()):
            raise DuplicateRequestError(DUPLICATE_REQUEST_MESSAGE)
        client = self.clients.get(data["client_id"])
        if not client:
            raise ValueError("Selected business client was not found.")
        if client["status"] != "active":
            raise ValueError("Cannot generate an access code for a suspended business client.")
        cap_ids = list(dict.fromkeys(data["capability_ids"]))
        if not cap_ids:
            raise ValueError("Select at least one capability.")
        for cid in cap_ids:
            cap = self.capabilities.get(cid)
            if not cap or not cap["is_active"] or not self.packs.get(cap["pack_id"], {}).get("is_active"):
                raise ValueError("One or more selected capabilities are invalid or inactive.")
        raw_code = generate_access_code()
        now = self.clock()
        row = {
            "id": str(uuid.uuid4()),
            "client_id": data["client_id"],
            "code_prefix": raw_code[:10],
            "code_hash": hash_access_code(raw_code, self.pepper),
            "release_profile": data.get("release_profile", "default"),
            "license_days": data.get("license_days"),
            "deployment_model": data.get("deployment_model", "local-docker"),
            "request_id": request_id,
            "max_installations": data["max_installations"],
            "used_installations": 0,
            "expires_at": now + timedelta(days=data["expires_in_days"]),
            "revoked_at": None,
            "revoked_reason": "",
            "created_by": actor["label"],
            "created_at": now,
        }
        self.codes[row["id"]] = row
        self.code_caps[row["id"]] = cap_ids
        self._append_audit(
            actor_type="admin",
            actor_id=actor["id"],
            actor_label=actor["label"],
            action="code.generated",
            target_type="access_code",
            target_id=row["id"],
            details={
                "client_id": row["client_id"],
                "code_prefix": row["code_prefix"],
                "max_installations": row["max_installations"],
                "license_days": row["license_days"],
                "deployment_model": row["deployment_model"],
                "capability_count": len(cap_ids),
            },
        )
        return {"code": raw_code, "record": self._format_code(row, now)}

    def revoke_code(self, code_id: str, reason: str, actor: dict[str, str]) -> dict[str, Any] | None:
        row = self.codes.get(code_id)
        if not row:
            return None
        now = self.clock()
        if row["revoked_at"] is None:
            row["revoked_at"] = now
            row["revoked_reason"] = reason.strip()
            self._append_audit(
                actor_type="admin",
                actor_id=actor["id"],
                actor_label=actor["label"],
                action="code.revoked",
                target_type="access_code",
                target_id=code_id,
                details={"code_prefix": row["code_prefix"], "reason": row["revoked_reason"]},
            )
        return self._format_code(row, now)

    def list_installations(self, search: str = "", status: str = "", client_id: str = "") -> list[dict[str, Any]]:
        q = search.strip().lower()
        out = []
        for inst in self.installations.values():
            client = self.clients.get(inst["client_id"], {})
            code = self.codes.get(inst["code_id"], {})
            item = {
                **inst,
                "client_name": client.get("name", "Unknown Client"),
                "code_prefix": code.get("code_prefix", ""),
            }
            out.append(item)
        if client_id:
            out = [i for i in out if i["client_id"] == client_id]
        if status:
            out = [i for i in out if i["status"] == status]
        if q:
            out = [
                i for i in out
                if q in i["client_name"].lower() or q in i["machine_id"].lower() or q in i["hostname"].lower()
            ]
        return sorted(out, key=lambda i: i["activated_at"], reverse=True)

    def revoke_installation(self, inst_id: str, reason: str, actor: dict[str, str]) -> dict[str, Any] | None:
        inst = self.installations.get(inst_id)
        if not inst:
            return None
        now = self.clock()
        if inst["status"] != "revoked":
            inst["status"] = "revoked"
            inst["revoked_at"] = now
            self._append_audit(
                actor_type="admin",
                actor_id=actor["id"],
                actor_label=actor["label"],
                action="installation.revoked",
                target_type="installation",
                target_id=inst_id,
                details={"machine_id": inst["machine_id"], "reason": reason.strip()},
            )
        client = self.clients.get(inst["client_id"], {})
        code = self.codes.get(inst["code_id"], {})
        return {**inst, "client_name": client.get("name", "Unknown Client"), "code_prefix": code.get("code_prefix", "")}

    def list_audit(self, search: str = "", action: str = "", limit: int = 100, offset: int = 0) -> dict[str, Any]:
        chain_entries = [
            {
                "seq": e["seq"],
                "created_at": e["created_at"].isoformat(),
                "actor_type": e["actor_type"],
                "actor_id": e["actor_id"],
                "actor_label": e["actor_label"],
                "action": e["action"],
                "target_type": e["target_type"],
                "target_id": e["target_id"],
                "details": e["details"],
                "prev_hash": e["prev_hash"],
                "entry_hash": e["entry_hash"],
            }
            for e in self.audit_logs
        ]
        chain = verify_audit_chain(chain_entries)
        rows = list(reversed(self.audit_logs))
        if action:
            rows = [r for r in rows if r["action"] == action]
        if search:
            q = search.strip().lower()
            rows = [
                r for r in rows
                if q in r["action"].lower() or q in r["actor_label"].lower() or q in str(r["details"]).lower()
            ]
        return {"chain": chain, "entries": rows[offset : offset + limit]}

    def activate_code(self, req: dict[str, Any], *, distribution: str | None = None) -> dict[str, Any]:
        with self._code_lock:
            return self._activate_code(req, distribution=distribution)

    def _activate_code(self, req: dict[str, Any], *, distribution: str | None = None) -> dict[str, Any]:
        raw_code = req.get("code", "")
        machine_id = req.get("machine_id", "").strip()
        if not is_valid_code_format(raw_code) or not machine_id:
            self._append_audit(
                actor_type="cli",
                actor_id=machine_id or "unknown",
                actor_label=req.get("hostname", "") or "cli",
                action="code.activation_denied",
                target_type="access_code",
                target_id="",
                details={"reason": "malformed"},
            )
            raise PermissionError("This access code is not valid.")

        h = hash_access_code(raw_code, self.pepper)
        code_row = next((c for c in self.codes.values() if c["code_hash"] == h), None)
        if not code_row:
            self._append_audit(
                actor_type="cli",
                actor_id=machine_id,
                actor_label=req.get("hostname", "") or "cli",
                action="code.activation_denied",
                target_type="access_code",
                target_id="",
                details={"reason": "unknown"},
            )
            raise PermissionError("This access code is not valid.")

        now = self.clock()
        client = self.clients.get(code_row["client_id"])
        status = _code_status(code_row, now)
        dup = next(
            (i for i in self.installations.values() if i["code_id"] == code_row["id"] and i["machine_id"] == machine_id),
            None,
        )
        # A computer that is already activated can use the code again until its LICENSE ends, also when the code itself has expired or is used up.
        renewing = bool(distribution and dup and dup["status"] == "active" and status != "revoked" and license_end(dup, code_row) > now)
        if (status != "active" and not renewing) or not client or client["status"] != "active":
            reason = "client_suspended" if (client and client["status"] != "active") else status
            self._append_audit(
                actor_type="cli",
                actor_id=machine_id,
                actor_label=req.get("hostname", "") or "cli",
                action="code.activation_denied",
                target_type="access_code",
                target_id=code_row["id"],
                details={"reason": reason, "code_prefix": code_row["code_prefix"]},
            )
            raise PermissionError("This access code is not valid.")

        # Prevent duplicate redemption by same machine_id
        if dup and not distribution:
            self._append_audit(
                actor_type="cli",
                actor_id=machine_id,
                actor_label=req.get("hostname", "") or "cli",
                action="code.activation_denied",
                target_type="access_code",
                target_id=code_row["id"],
                details={"reason": "duplicate_machine", "code_prefix": code_row["code_prefix"]},
            )
            raise PermissionError("This access code is not valid.")

        caps = []
        for cid in self.code_caps.get(code_row["id"], []):
            cap = self.capabilities.get(cid)
            if not cap or not cap["is_active"]:
                raise PermissionError("This access code is not valid.")
            pack = self.packs.get(cap["pack_id"])
            if not pack or not pack["is_active"]:
                raise PermissionError("This access code is not valid.")
            caps.append({
                "pack_slug": pack["slug"],
                "pack_name": pack["name"],
                "capability_slug": cap["slug"],
                "capability_name": cap["name"],
            })

        if not caps:
            raise PermissionError("This access code is not valid.")

        if distribution:
            if dup and not renewing:
                raise PermissionError("This access code is not valid.")
            actual = sorted(f'{cap["pack_slug"]}/{cap["capability_slug"]}' for cap in caps)
            if distribution == "commit" and actual != sorted(req.get("expected_capabilities") or []):
                raise PermissionError("This access code is not valid.")
            if distribution == "preview" or dup:
                return {"activation_id": dup["id"] if dup else None, "client": {"id": client["id"], "name": client["name"]},
                        "capabilities": caps, "expires_at": license_end(dup, code_row) if dup else new_license_end(code_row, now),
                        "license_days": code_row.get("license_days"), "deployment_model": code_row.get("deployment_model", "local-docker"),
                        "profile": code_row.get("release_profile", "default")}

        code_row["used_installations"] += 1
        inst = {
            "id": str(uuid.uuid4()),
            "code_id": code_row["id"],
            "client_id": code_row["client_id"],
            "machine_id": machine_id,
            "hostname": req.get("hostname", "").strip(),
            "os_info": req.get("os_info", "").strip(),
            "cli_version": req.get("cli_version", "").strip(),
            "status": "active",
            "activated_at": now,
            "last_seen_at": now,
            "revoked_at": None,
            "license_expires_at": new_license_end(code_row, now),
        }
        self.installations[inst["id"]] = inst

        self._append_audit(
            actor_type="cli",
            actor_id=machine_id,
            actor_label=inst["hostname"] or machine_id,
            action="code.activated",
            target_type="installation",
            target_id=inst["id"],
            details={"code_id": code_row["id"], "code_prefix": code_row["code_prefix"], "client_id": client["id"]},
        )
        return {
            "activation_id": inst["id"],
            "client": {"id": client["id"], "name": client["name"]},
            "capabilities": caps,
            "profile": code_row.get("release_profile", "default"),
            "license_days": code_row.get("license_days"),
            "deployment_model": code_row.get("deployment_model", "local-docker"),
            "expires_at": inst["license_expires_at"],
            "distribution": {"registry_host": None, "repositories": [], "manifest_ready": False},
        }

    def distribution_grant(self, activation_id: str) -> dict[str, Any]:
        inst = self.installations.get(activation_id)
        if not inst or inst["status"] != "active":
            raise PermissionError("Inactive installation.")
        code = self.codes.get(inst["code_id"])
        client = self.clients.get(inst["client_id"])
        if not code or code["revoked_at"] is not None or license_end(inst, code) <= self.clock() or not client or client["status"] != "active":
            raise PermissionError("Inactive installation.")
        capabilities = []
        for cid in self.code_caps.get(code["id"], []):
            cap = self.capabilities.get(cid)
            pack = self.packs.get(cap["pack_id"]) if cap else None
            if not cap or not cap["is_active"] or not pack or not pack["is_active"]:
                raise PermissionError("Inactive capability.")
            capabilities.append(f'{pack["slug"]}/{cap["slug"]}')
        if not capabilities:
            raise PermissionError("Inactive capability.")
        return {"client_id": client["id"], "capabilities": sorted(capabilities), "expires_at": license_end(inst, code), "profile": code.get("release_profile", "default")}

    def distribution_license(self, activation_id: str) -> dict[str, Any]:
        inst = self.installations.get(activation_id)
        if not inst:
            raise PermissionError("Unknown installation.")
        return license_state(inst, self.codes[inst["code_id"]], self.clients[inst["client_id"]])

    def open_codes(self) -> list[dict[str, Any]]:
        now = self.clock()
        out = []
        for code in self.codes.values():
            if _code_status(code, now) != "active":
                continue
            caps = [self.capabilities[cid] for cid in self.code_caps.get(code["id"], [])]
            out.append({
                "client_id": code["client_id"],
                "capabilities": sorted(f'{self.packs[c["pack_id"]]["slug"]}/{c["slug"]}' for c in caps),
                "profile": code.get("release_profile", "default"),
            })
        return out

    def save_distribution_backup(self, seq: int, data: str) -> bool:
        if self.backups and seq < max(self.backups):
            return False
        self.backups[seq] = data
        for old in sorted(self.backups)[:-BACKUPS_KEPT]:
            del self.backups[old]
        return True

    def latest_distribution_backup(self) -> dict[str, Any] | None:
        return {"seq": max(self.backups), "data": self.backups[max(self.backups)]} if self.backups else None

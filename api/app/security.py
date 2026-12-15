from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from dataclasses import dataclass
from typing import Any

CODE_FORMAT_RE = re.compile(r"^ork_[A-Za-z0-9_-]{43}$")


def validate_pepper(pepper: str) -> None:
    if not isinstance(pepper, str) or len(pepper) < 32:
        raise ValueError("ACCESS_CODE_PEPPER must be at least 32 characters long.")


def generate_access_code() -> str:
    """Generate a 256-bit random access code prefixed with 'ork_'."""
    raw = secrets.token_bytes(32)
    token = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    return f"ork_{token}"


def is_valid_code_format(code: str) -> bool:
    return isinstance(code, str) and bool(CODE_FORMAT_RE.match(code))


def hash_access_code(code: str, pepper: str) -> str:
    """Compute keyed HMAC-SHA256 hex digest of an access code."""
    validate_pepper(pepper)
    return hmac.new(pepper.encode("utf-8"), code.encode("utf-8"), hashlib.sha256).hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_audit_hash(
    *,
    seq: int,
    created_at: str,
    actor_type: str,
    actor_id: str,
    actor_label: str,
    action: str,
    target_type: str,
    target_id: str,
    details: dict[str, Any],
    prev_hash: str,
) -> str:
    payload = {
        "seq": seq,
        "created_at": created_at,
        "actor_type": actor_type,
        "actor_id": actor_id,
        "actor_label": actor_label,
        "action": action,
        "target_type": target_type,
        "target_id": target_id,
        "details": details,
        "prev_hash": prev_hash,
    }
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def verify_audit_chain(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Verify sequential hash chain integrity across ordered audit entries."""
    prev = "0" * 64
    checked = 0
    for entry in sorted(entries, key=lambda e: e["seq"]):
        checked += 1
        expected = compute_audit_hash(
            seq=entry["seq"],
            created_at=entry["created_at"],
            actor_type=entry["actor_type"],
            actor_id=entry["actor_id"],
            actor_label=entry["actor_label"],
            action=entry["action"],
            target_type=entry["target_type"],
            target_id=entry["target_id"],
            details=entry["details"],
            prev_hash=prev,
        )
        if entry["prev_hash"] != prev or entry["seq"] != checked or entry["entry_hash"] != expected:
            return {"ok": False, "checked": checked, "broken_at": entry["seq"]}
        prev = entry["entry_hash"]
    return {"ok": True, "checked": checked, "broken_at": None}


@dataclass
class _Window:
    start: float
    count: int


@dataclass
class _FailState:
    count: int
    locked_until: float


class RateLimiter:
    """In-memory fixed-window rate limiter with failure lockout."""

    def __init__(
        self,
        *,
        limit: int = 10,
        window_seconds: int = 60,
        fail_limit: int = 5,
        lock_seconds: int = 900,
        clock=time.time,
    ) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self.fail_limit = fail_limit
        self.lock_seconds = lock_seconds
        self.clock = clock
        self._hits: dict[str, _Window] = {}
        self._fails: dict[str, _FailState] = {}

    def allow(self, key: str) -> bool:
        now = self.clock()
        fail = self._fails.get(key)
        if fail and fail.locked_until > now:
            return False
        win = self._hits.get(key)
        if not win or (win.start + self.window_seconds) <= now:
            self._hits[key] = _Window(start=now, count=1)
            return True
        win.count += 1
        return win.count <= self.limit

    def record_failure(self, key: str) -> None:
        now = self.clock()
        fail = self._fails.get(key) or _FailState(count=0, locked_until=0.0)
        fail.count += 1
        if fail.count >= self.fail_limit:
            fail.locked_until = now + self.lock_seconds
            fail.count = 0
        self._fails[key] = fail

    def record_success(self, key: str) -> None:
        self._fails.pop(key, None)


def verify_supabase_jwt(token: str, *, supabase_url: str, jwt_secret: str) -> dict[str, Any]:
    """Verify a Supabase Auth JWT using HS256 secret or JWKS endpoint."""
    import jwt  # PyJWT

    if not token:
        raise ValueError("Missing bearer token.")

    unverified_header = jwt.get_unverified_header(token)
    alg = unverified_header.get("alg", "")

    if alg == "HS256":
        if not jwt_secret:
            raise ValueError("SUPABASE_JWT_SECRET is not configured.")
        return jwt.decode(
            token,
            jwt_secret,
            algorithms=["HS256"],
            audience="authenticated",
        )

    if alg in ("RS256", "ES256") and supabase_url:
        jwks_url = f"{supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
        jwk_client = jwt.PyJWKClient(jwks_url)
        signing_key = jwk_client.get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=[alg],
            audience="authenticated",
        )

    raise ValueError("Unsupported token algorithm or missing Supabase configuration.")

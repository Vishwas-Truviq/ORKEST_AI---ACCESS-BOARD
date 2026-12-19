from __future__ import annotations

import logging

from fastapi import Depends, HTTPException, Request, status

from .config import Settings, get_settings
from .repository import Repository
from .schemas import AdminUser
from .security import RateLimiter, opaque_id, verify_supabase_jwt

log = logging.getLogger("orkest.board")


def get_repo(request: Request) -> Repository:
    return request.app.state.repo


def get_limiter(request: Request) -> RateLimiter:
    return request.app.state.rate_limiter


def require_admin(request: Request, settings: Settings = Depends(get_settings)) -> AdminUser:
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    token = auth[7:].strip()
    try:
        claims = verify_supabase_jwt(
            token,
            supabase_url=settings.supabase_url,
            jwt_secret=settings.supabase_jwt_secret,
        )
    except Exception as exc:
        log.warning("admin.denied reason=invalid_session kind=%s", type(exc).__name__)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session.") from exc

    email = claims.get("email")
    sub = claims.get("sub")
    app_meta = claims.get("app_metadata")
    role = app_meta.get("role") if isinstance(app_meta, dict) else None
    if not isinstance(sub, str) or not sub.strip():
        raise HTTPException(status_code=401, detail="Invalid session.")
    if not isinstance(email, str) or not email.strip():
        raise HTTPException(status_code=403, detail="Administrator access required.")
    email = email.strip().lower()
    allowed_emails = settings.admin_email_set
    if role != "admin" or (allowed_emails and email not in allowed_emails):
        log.warning("admin.denied reason=not_authorized subject=%s", opaque_id(sub, settings.access_code_pepper))
        raise HTTPException(status_code=403, detail="Administrator access required.")
    return AdminUser(id=sub, email=email)

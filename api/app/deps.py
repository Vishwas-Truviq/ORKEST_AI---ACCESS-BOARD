from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status

from .config import Settings, get_settings
from .repository import Repository
from .schemas import AdminUser
from .security import RateLimiter, verify_supabase_jwt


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
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Invalid session: {exc}") from exc

    email = str(claims.get("email", "")).lower()
    sub = str(claims.get("sub", ""))
    app_meta = claims.get("app_metadata") or {}
    role = str(app_meta.get("role", "")).lower()

    allowed_emails = settings.admin_email_set
    if allowed_emails and email not in allowed_emails and role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator access required.")
    if not allowed_emails and role and role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator access required.")

    return AdminUser(id=sub or email or "admin", email=email or "admin")

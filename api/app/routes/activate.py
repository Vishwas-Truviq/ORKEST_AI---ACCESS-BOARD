from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status

from ..config import Settings, get_settings
from ..deps import get_limiter, get_repo
from ..repository import Repository
from ..schemas import ActivateRequest, ActivateResponse
from ..security import RateLimiter

router = APIRouter(prefix="/api/v1", tags=["activation"])


def _client_ip(request: Request, trust_proxy: bool) -> str:
    if trust_proxy:
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post("/activate", response_model=ActivateResponse)
def activate(
    body: ActivateRequest,
    request: Request,
    repo: Repository = Depends(get_repo),
    limiter: RateLimiter = Depends(get_limiter),
    settings: Settings = Depends(get_settings),
) -> dict:
    ip = _client_ip(request, settings.trust_proxy)
    if not limiter.allow(ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many activation attempts. Please wait and try again.",
            headers={"Retry-After": "60"},
        )
    try:
        result = repo.activate_code(body.model_dump())
    except PermissionError as exc:
        limiter.record_failure(ip)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    limiter.record_success(ip)
    return result

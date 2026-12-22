from __future__ import annotations

import hmac
import ipaddress
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status

from ..config import Settings, get_settings
from ..deps import get_limiter, get_repo
from ..repository import Repository
from ..schemas import ActivateRequest, ActivateResponse, DistributionBackup, DistributionRequest, DistributionGrantRequest
from ..security import RateLimiter, opaque_id

router = APIRouter(prefix="/api/v1", tags=["activation"])
log = logging.getLogger("orkest.board")


def _client_ip(request: Request, trust_proxy: bool, trusted_proxy_ips: str = "") -> str:
    peer = request.client.host if request.client else "unknown"
    trusted = {item.strip() for item in trusted_proxy_ips.split(",") if item.strip()}
    if trust_proxy and peer in trusted:
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        try:
            return str(ipaddress.ip_address(forwarded))
        except ValueError:
            pass
    return peer


@router.post("/activate", response_model=ActivateResponse)
def activate(
    body: ActivateRequest,
    request: Request,
    repo: Repository = Depends(get_repo),
    limiter: RateLimiter = Depends(get_limiter),
    settings: Settings = Depends(get_settings),
) -> dict:
    if settings.distribution_service_token:
        raise HTTPException(409, "Use the Orkest distribution manager to activate this code.")
    ip = _client_ip(request, settings.trust_proxy, settings.trusted_proxy_ips)
    who = opaque_id(ip, settings.access_code_pepper)
    if not limiter.allow(ip):
        log.warning("activation.rate_limited client=%s", who)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many activation attempts. Please wait and try again.",
            headers={"Retry-After": "60"},
        )
    try:
        result = repo.activate_code(body.model_dump())
    except PermissionError as exc:
        limiter.record_failure(ip)
        log.info("activation.denied client=%s", who)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    limiter.record_success(ip)
    log.info("activation.ok client=%s activation=%s", who, result.get("activation_id"))
    return result


def require_distribution_service(request: Request, settings: Settings = Depends(get_settings)) -> None:
    token = settings.distribution_service_token
    if len(token) < 32 or not hmac.compare_digest(request.headers.get("authorization", "").encode(), ("Bearer " + token).encode()):
        raise HTTPException(403, "Distribution service authentication required.")


@router.post("/internal/distribution/preview", dependencies=[Depends(require_distribution_service)])
def distribution_preview(body: DistributionRequest, repo: Repository = Depends(get_repo)) -> dict:
    try:
        return repo.activate_code(body.model_dump(), distribution="preview")
    except PermissionError:
        raise HTTPException(403, "This access code is not valid.") from None


@router.post("/internal/distribution/commit", dependencies=[Depends(require_distribution_service)])
def distribution_commit(body: DistributionRequest, repo: Repository = Depends(get_repo)) -> dict:
    if not body.expected_capabilities:
        raise HTTPException(400, "Expected capabilities are required.")
    try:
        return repo.activate_code(body.model_dump(), distribution="commit")
    except PermissionError:
        raise HTTPException(403, "This access code is not valid.") from None


@router.post("/internal/distribution/license", dependencies=[Depends(require_distribution_service)])
def distribution_license(body: DistributionGrantRequest, repo: Repository = Depends(get_repo)) -> dict:
    """Until when this installation's license may be renewed; a revoked one gets seven more days."""
    try:
        return repo.distribution_license(body.activation_id)
    except PermissionError:
        raise HTTPException(403, "This installation is not known.") from None


@router.post("/internal/distribution/open-codes", dependencies=[Depends(require_distribution_service)])
def distribution_open_codes(repo: Repository = Depends(get_repo)) -> dict:
    """Codes that can still activate a computer: their images must stay on the vendor's server."""
    return {"codes": repo.open_codes()}


@router.post("/internal/distribution/grant", dependencies=[Depends(require_distribution_service)])
def distribution_grant(body: DistributionGrantRequest, repo: Repository = Depends(get_repo)) -> dict:
    try:
        return repo.distribution_grant(body.activation_id)
    except PermissionError:
        raise HTTPException(403, "This installation is not authorized.") from None


@router.post("/internal/distribution/backup", dependencies=[Depends(require_distribution_service)])
def distribution_backup(body: DistributionBackup, repo: Repository = Depends(get_repo)) -> dict:
    """Keeps a copy of the license server's own records (no usable code or key is in them). An older copy never replaces a newer one."""
    try:
        saved = repo.save_distribution_backup(body.seq, body.data)
    except LookupError:
        raise HTTPException(503, "Backups are not set up: run migration 0006.") from None
    if not saved:
        raise HTTPException(409, "A newer backup is already stored.")
    return {"saved": True}


@router.post("/internal/distribution/backup-latest", dependencies=[Depends(require_distribution_service)])
def distribution_backup_latest(repo: Repository = Depends(get_repo)) -> dict:
    try:
        return repo.latest_distribution_backup() or {"seq": 0, "data": None}
    except LookupError:
        raise HTTPException(503, "Backups are not set up: run migration 0006.") from None

from __future__ import annotations

import re

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

from ..deps import get_repo, require_admin
from ..config import Settings, get_settings
from ..distribution import build_status, distribution_options, release_profiles, selected_capabilities, start_release_build, wake_license_server
from ..repository import DuplicateRequestError, Repository
from ..schemas import (
    AccessCodeCreated,
    AccessCodeCreate,
    AccessCodeOut,
    AdminUser,
    AuditListOut,
    BuildReleaseRequest,
    CapabilityCreate,
    CapabilityOut,
    CapabilityUpdate,
    ClientCreate,
    ClientOut,
    ClientUpdate,
    DashboardOut,
    InstallationOut,
    PackCreate,
    PackOut,
    PackUpdate,
    RevokeRequest,
)

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


def _actor(user: AdminUser) -> dict[str, str]:
    return {"id": user.id, "label": user.email}


@router.get("/dashboard", response_model=DashboardOut)
def get_dashboard(
    background: BackgroundTasks,
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
    settings: Settings = Depends(get_settings),
) -> dict:
    # An operator has just opened the board: the build server starts to wake up now, so it is ready when an order is made.
    background.add_task(wake_license_server, settings)
    return repo.get_dashboard()


@router.get("/distribution/awake")
def distribution_awake(
    user: AdminUser = Depends(require_admin),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Wakes the build server and says whether it answers. The console asks again until it does."""
    return {"awake": not settings.distribution_service_token or wake_license_server(settings)}


@router.get("/clients", response_model=list[ClientOut])
def list_clients(
    search: str = Query(default=""),
    status_filter: str = Query(default="", alias="status"),
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
) -> list[dict]:
    return repo.list_clients(search=search, status=status_filter)


@router.post("/clients", response_model=ClientOut, status_code=status.HTTP_201_CREATED)
def create_client(
    body: ClientCreate,
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
) -> dict:
    return repo.create_client(body.model_dump(), _actor(user))


@router.patch("/clients/{client_id}", response_model=ClientOut)
def update_client(
    client_id: str,
    body: ClientUpdate,
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
) -> dict:
    updated = repo.update_client(client_id, body.model_dump(exclude_unset=True), _actor(user))
    if not updated:
        raise HTTPException(status_code=404, detail="Business client not found.")
    return updated


@router.get("/packs", response_model=list[PackOut])
def list_packs(
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
) -> list[dict]:
    return repo.list_packs()


@router.post("/packs", response_model=PackOut, status_code=status.HTTP_201_CREATED)
def create_pack(
    body: PackCreate,
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
) -> dict:
    try:
        return repo.create_pack(body.model_dump(), _actor(user))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/packs/{pack_id}", response_model=PackOut)
def update_pack(
    pack_id: str,
    body: PackUpdate,
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
) -> dict:
    updated = repo.update_pack(pack_id, body.model_dump(exclude_unset=True), _actor(user))
    if not updated:
        raise HTTPException(status_code=404, detail="Technology pack not found.")
    return updated


@router.post("/packs/{pack_id}/capabilities", response_model=CapabilityOut, status_code=status.HTTP_201_CREATED)
def create_capability(
    pack_id: str,
    body: CapabilityCreate,
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
) -> dict:
    try:
        created = repo.create_capability(pack_id, body.model_dump(), _actor(user))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not created:
        raise HTTPException(status_code=404, detail="Technology pack not found.")
    return created


@router.patch("/capabilities/{cap_id}", response_model=CapabilityOut)
def update_capability(
    cap_id: str,
    body: CapabilityUpdate,
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
) -> dict:
    updated = repo.update_capability(cap_id, body.model_dump(exclude_unset=True), _actor(user))
    if not updated:
        raise HTTPException(status_code=404, detail="Capability not found.")
    return updated


@router.get("/codes", response_model=list[AccessCodeOut])
def list_codes(
    search: str = Query(default=""),
    status_filter: str = Query(default="", alias="status"),
    client_id: str = Query(default=""),
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
) -> list[dict]:
    return repo.list_codes(search=search, status=status_filter, client_id=client_id)


@router.get("/distribution/options")
def list_distribution_options(
    user: AdminUser = Depends(require_admin),
    settings: Settings = Depends(get_settings),
) -> dict:
    if not settings.distribution_service_token:
        return {"configured": False}
    try:
        return {"configured": True, **distribution_options(settings)}
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/distribution/profiles")
def list_distribution_profiles(
    body: AccessCodeCreate,
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
    settings: Settings = Depends(get_settings),
) -> dict:
    if not settings.distribution_service_token:
        return {"configured": False, "profiles": []}
    try:
        return {"configured": True, "profiles": release_profiles(settings, selected_capabilities(repo, body.capability_ids), body.client_id)}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/distribution/builds")
def trigger_distribution_build(
    body: BuildReleaseRequest,
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
    settings: Settings = Depends(get_settings),
) -> dict:
    if not settings.distribution_service_token:
        raise HTTPException(503, "Distribution service is not configured.")
    try:
        return start_release_build(settings, {
            "client_id": body.client_id,
            "capabilities": selected_capabilities(repo, body.capability_ids),
            "providers": body.providers.model_dump(),
            "deployment_model": body.deployment_model,
            "rebuild": body.rebuild,
        })
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/distribution/builds/{build_id}")
def read_distribution_build(
    build_id: str,
    user: AdminUser = Depends(require_admin),
    settings: Settings = Depends(get_settings),
) -> dict:
    if not settings.distribution_service_token:
        raise HTTPException(503, "Distribution service is not configured.")
    if not re.fullmatch(r"b[0-9a-f]{16}", build_id):
        raise HTTPException(400, "Invalid build identifier.")
    try:
        return build_status(settings, build_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/codes", response_model=AccessCodeCreated, status_code=status.HTTP_201_CREATED)
def create_code(
    body: AccessCodeCreate,
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        if settings.distribution_service_token:
            profiles = release_profiles(settings, selected_capabilities(repo, body.capability_ids), body.client_id)
            if not any(p["profile"] == body.release_profile and p.get("deploymentModel", "local-docker") == body.deployment_model for p in profiles):
                raise ValueError("This client has no ready image for the selected technologies and options. Build it first.")
        return repo.create_code(body.model_dump(), _actor(user))
    except DuplicateRequestError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/codes/{code_id}/revoke", response_model=AccessCodeOut)
def revoke_code(
    code_id: str,
    body: RevokeRequest,
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
) -> dict:
    revoked = repo.revoke_code(code_id, body.reason, _actor(user))
    if not revoked:
        raise HTTPException(status_code=404, detail="Access code not found.")
    return revoked


@router.get("/installations", response_model=list[InstallationOut])
def list_installations(
    search: str = Query(default=""),
    status_filter: str = Query(default="", alias="status"),
    client_id: str = Query(default=""),
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
) -> list[dict]:
    return repo.list_installations(search=search, status=status_filter, client_id=client_id)


@router.post("/installations/{inst_id}/revoke", response_model=InstallationOut)
def revoke_installation(
    inst_id: str,
    body: RevokeRequest,
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
) -> dict:
    revoked = repo.revoke_installation(inst_id, body.reason, _actor(user))
    if not revoked:
        raise HTTPException(status_code=404, detail="Installation not found.")
    return revoked


@router.get("/audit", response_model=AuditListOut)
def list_audit(
    search: str = Query(default=""),
    action: str = Query(default=""),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: AdminUser = Depends(require_admin),
    repo: Repository = Depends(get_repo),
) -> dict:
    return repo.list_audit(search=search, action=action, limit=limit, offset=offset)

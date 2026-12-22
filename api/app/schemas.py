from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


class AdminUser(BaseModel):
    id: str
    email: str


class ClientCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    contact_name: str = Field(default="", max_length=120)
    contact_email: str = Field(default="", max_length=160)
    notes: str = Field(default="", max_length=1000)


class ClientUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    contact_name: str | None = Field(default=None, max_length=120)
    contact_email: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=1000)
    status: Literal["active", "suspended"] | None = None


class ClientOut(BaseModel):
    id: str
    name: str
    contact_name: str
    contact_email: str
    notes: str
    status: Literal["active", "suspended"]
    created_at: datetime
    updated_at: datetime


class CapabilityCreate(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,80}$")
    name: str = Field(min_length=1, max_length=140)
    description: str = Field(default="", max_length=500)


class CapabilityUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=140)
    description: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None


class CapabilityOut(BaseModel):
    id: str
    pack_id: str
    slug: str
    name: str
    description: str
    is_active: bool
    created_at: datetime


class PackCreate(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,60}$")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)


class PackUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None


class PackOut(BaseModel):
    id: str
    slug: str
    name: str
    description: str
    is_active: bool
    created_at: datetime
    capabilities: list[CapabilityOut] = Field(default_factory=list)


class AccessCodeCreate(BaseModel):
    client_id: str
    capability_ids: list[str] = Field(min_length=1)
    release_profile: str = Field(default="default", min_length=1, max_length=160)
    request_id: str | None = Field(default=None, pattern=r"^[0-9a-fA-F-]{36}$")
    max_installations: int = Field(default=1, ge=1, le=1000)
    # How long the code can be used to activate a computer, and how long each activated computer is licensed. They are not the same.
    expires_in_days: int = Field(default=30, ge=1, le=1095)
    license_days: int = Field(default=365, ge=1, le=1095)
    deployment_model: str = Field(default="local-docker", pattern=r"^[a-z0-9][a-z0-9-]{0,40}$")


class AccessCodeOut(BaseModel):
    id: str
    client_id: str
    client_name: str
    code_prefix: str
    release_profile: str = "default"
    license_days: int | None = None
    deployment_model: str = "local-docker"
    max_installations: int
    used_installations: int
    status: Literal["active", "revoked", "expired", "exhausted"]
    expires_at: datetime
    revoked_at: datetime | None
    revoked_reason: str
    created_by: str
    created_at: datetime
    capabilities: list[CapabilityOut] = Field(default_factory=list)


class AccessCodeCreated(BaseModel):
    code: str
    record: AccessCodeOut
    notice: str = "This access code is shown once. Copy it now and send it to the client securely."


class RevokeRequest(BaseModel):
    reason: str = Field(default="", max_length=300)


class InstallationOut(BaseModel):
    id: str
    code_id: str
    code_prefix: str
    client_id: str
    client_name: str
    machine_id: str
    hostname: str
    os_info: str
    cli_version: str
    status: Literal["active", "revoked"]
    activated_at: datetime
    last_seen_at: datetime
    revoked_at: datetime | None
    license_expires_at: datetime | None = None


class AuditEntryOut(BaseModel):
    id: str
    seq: int
    actor_type: Literal["admin", "cli", "system"]
    actor_id: str
    actor_label: str
    action: str
    target_type: str
    target_id: str
    details: dict[str, Any]
    prev_hash: str
    entry_hash: str
    created_at: datetime


class AuditListOut(BaseModel):
    chain: dict[str, Any]
    entries: list[AuditEntryOut]


class DashboardOut(BaseModel):
    active_clients: int
    suspended_clients: int
    active_packs: int
    active_capabilities: int
    active_codes: int
    active_installations: int
    recent_audit: list[AuditEntryOut]


class ActivateRequest(BaseModel):
    code: str = Field(min_length=10, max_length=128)
    machine_id: str = Field(min_length=1, max_length=160)
    cli_version: str = Field(default="", max_length=40)
    os_info: str = Field(default="", max_length=80)
    hostname: str = Field(default="", max_length=120)


class ActivatedCapability(BaseModel):
    pack_slug: str
    pack_name: str
    capability_slug: str
    capability_name: str


class DistributionShape(BaseModel):
    registry_host: str | None = None
    repositories: list[str] = Field(default_factory=list)
    manifest_ready: bool = False


class ActivateResponse(BaseModel):
    activation_id: str
    client: dict[str, str]
    capabilities: list[ActivatedCapability]
    expires_at: datetime
    distribution: DistributionShape

class DistributionRequest(ActivateRequest):
    expected_capabilities: list[str] | None = None


class DistributionGrantRequest(BaseModel):
    activation_id: str = Field(min_length=1, max_length=80)


class DistributionBackup(BaseModel):
    """`seq` is the number of the last audit entry in it; `data` is gzipped JSON in base64."""

    seq: int = Field(ge=1)
    data: str = Field(min_length=1, max_length=8_000_000, pattern=r"^[A-Za-z0-9+/]+={0,2}$")


class ProviderChoice(BaseModel):
    auth: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,47}$")
    memory: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,47}$")
    secrets: str = Field(default="openbao", pattern=r"^[a-z0-9][a-z0-9-]{0,47}$")


class BuildReleaseRequest(BaseModel):
    client_id: str = Field(min_length=1, max_length=64)
    capability_ids: list[str] = Field(min_length=1)
    providers: ProviderChoice
    deployment_model: str = Field(default="local-docker", pattern=r"^[a-z0-9][a-z0-9-]{0,40}$")
    rebuild: bool = False

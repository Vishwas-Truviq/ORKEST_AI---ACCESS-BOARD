"""Vendor release catalog. The customer never receives the service credential."""
from __future__ import annotations

import json
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

from .config import Settings
from .repository import Repository


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def selected_capabilities(repo: Repository, ids: list[str]) -> list[str]:
    selected = set(ids)
    capabilities = {
        cap["id"]: f'{pack["slug"]}/{cap["slug"]}'
        for pack in repo.list_packs() if pack["is_active"]
        for cap in pack["capabilities"] if cap["is_active"]
    }
    if not selected or not selected <= capabilities.keys():
        raise ValueError("One or more selected capabilities are unavailable.")
    return sorted(capabilities[id] for id in selected)


def release_profiles(settings: Settings, capabilities: list[str]) -> list[dict]:
    url = urlsplit(settings.distribution_service_url)
    local = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")
    if not (url.scheme == "https" or local) or not url.hostname or url.username or url.password or len(settings.distribution_service_token) < 32:
        raise RuntimeError("Distribution service is not configured.")
    request = Request(
        f"{url.scheme}://{url.netloc}/internal/distribution/profiles",
        data=json.dumps({"capabilities": capabilities}).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + settings.distribution_service_token},
        method="POST",
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=10) as response:
            data = json.loads(response.read(1024 * 1024))
        if not isinstance(data.get("profiles"), list):
            raise ValueError("Invalid release catalog.")
        return data["profiles"]
    except (OSError, ValueError):
        raise RuntimeError("Distribution release catalog is unavailable.") from None


def _distribution_base(settings: Settings) -> str:
    url = urlsplit(settings.distribution_service_url)
    local = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")
    if not (url.scheme == "https" or local) or not url.hostname or url.username or url.password or len(settings.distribution_service_token) < 32:
        raise RuntimeError("Distribution service is not configured.")
    return f"{url.scheme}://{url.netloc}"


def start_release_build(settings: Settings, capabilities: list[str]) -> dict:
    base = _distribution_base(settings)
    request = Request(
        f"{base}/internal/distribution/builds",
        data=json.dumps({"capabilities": capabilities}).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + settings.distribution_service_token},
        method="POST",
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=15) as response:
            data = json.loads(response.read(1024 * 1024))
        if not isinstance(data.get("edition"), str) or not isinstance(data.get("state"), str):
            raise ValueError("Invalid build response.")
        return data
    except (OSError, ValueError):
        raise RuntimeError("Release builder is unavailable.") from None


def get_release_build(settings: Settings, edition: str) -> dict:
    base = _distribution_base(settings)
    request = Request(
        f"{base}/internal/distribution/builds/{edition}",
        headers={"Authorization": "Bearer " + settings.distribution_service_token},
        method="GET",
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=10) as response:
            data = json.loads(response.read(1024 * 1024))
        if not isinstance(data.get("edition"), str) or not isinstance(data.get("state"), str):
            raise ValueError("Invalid build status response.")
        return data
    except (OSError, ValueError):
        raise RuntimeError("Release builder is unavailable.") from None

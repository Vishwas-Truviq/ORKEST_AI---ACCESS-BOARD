"""Vendor release catalog. The customer never receives the service credential."""
from __future__ import annotations

import json
from http.client import HTTPException
from urllib.parse import urlsplit
from urllib.error import HTTPError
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


def _distribution_base(settings: Settings) -> str:
    url = urlsplit(settings.distribution_service_url)
    local = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")
    if not (url.scheme == "https" or local) or not url.hostname or url.username or url.password or len(settings.distribution_service_token) < 32:
        raise RuntimeError("Distribution service is not configured.")
    return f"{url.scheme}://{url.netloc}"


def wake_license_server(settings: Settings, timeout: float = 50) -> bool:
    """
    One harmless `GET /healthz` to the license server. InstaBox sleeps when nobody uses it and a request wakes it, so this is called when an operator
    opens the board, not on a timer. True when the server answered. It never raises: a sleeping machine must not make the board look broken.
    """
    try:
        # No service token is sent: /healthz is public. The timeout is long because the request that wakes the machine waits for it.
        with build_opener(NoRedirect()).open(f"{_distribution_base(settings)}/healthz", timeout=timeout) as response:
            return response.status == 200
    except (RuntimeError, OSError, ValueError, HTTPException):
        return False


def _call(settings: Settings, method: str, path: str, body: dict | None = None) -> dict:
    """One call to the license server. A refusal it explains (400, 404) becomes a ValueError with that text; anything else a RuntimeError."""
    request = Request(
        f"{_distribution_base(settings)}/internal/distribution/{path}",
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + settings.distribution_service_token},
        method=method,
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=20) as response:
            data = json.loads(response.read(1024 * 1024))
        if not isinstance(data, dict):
            raise ValueError("not an object")
        return data
    except HTTPError as exc:
        try:
            text = json.loads(exc.read(64 * 1024)).get("error")
        except (OSError, ValueError, AttributeError):
            text = None
        if exc.code in (400, 404) and isinstance(text, str):
            raise ValueError(text) from None
        if exc.code in (409, 503) and not isinstance(text, str):
            raise RuntimeError("The build server is waking up. Try again in a minute.") from None  # InstaBox's own answer, not the license server's
        raise RuntimeError(text if exc.code == 503 and isinstance(text, str) else "The license server refused the request.") from None
    except (OSError, ValueError):
        raise RuntimeError("The license server does not answer. Try again in a minute.") from None


def release_profiles(settings: Settings, capabilities: list[str], client_id: str) -> list[dict]:
    """The ready images that were built for this client and these technologies."""
    data = _call(settings, "POST", "profiles", {"capabilities": capabilities, "client_id": client_id})
    if not isinstance(data.get("profiles"), list):
        raise RuntimeError("The license server gave an answer that cannot be read.")
    return data["profiles"]


def distribution_options(settings: Settings) -> dict:
    """What can be chosen for a client (sign-in, memory, secret store, deployment), and where the customer downloads the command line program."""
    data = _call(settings, "GET", "options")
    cli = data.pop("cli", None) or {}
    data["cli_download_url"] = _distribution_base(settings) + cli["path"] if cli.get("available") else None
    return data


def _job(data: dict) -> dict:
    if not isinstance(data.get("edition"), str) or not isinstance(data.get("state"), str):
        raise RuntimeError("The license server gave an answer that cannot be read.")
    return data


def start_release_build(settings: Settings, order: dict) -> dict:
    return _job(_call(settings, "POST", "builds", order))


def build_status(settings: Settings, build_id: str) -> dict:
    return _job(_call(settings, "GET", f"builds/{build_id}"))

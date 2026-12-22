"""Vendor release catalog. The customer never receives the service credential."""
from __future__ import annotations

import json
import logging
import threading
import time
from http.client import HTTPException
from urllib.parse import urlsplit
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPRedirectHandler

from .config import Settings
from .repository import Repository

logger = logging.getLogger(__name__)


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


class KeepAwake:
    """
    One harmless `GET /healthz` to the license server (InstaBox), so that the machine does not go to sleep. The uptime monitor calls the board's /health
    every 5 minutes and that starts this. /health is public, so it does at most one ping at a time and one a minute, however often it is called.
    """

    def __init__(self, min_gap_seconds: float = 60, timeout: float = 45):
        self._gap, self._timeout = min_gap_seconds, timeout
        self._busy = threading.Lock()
        self._last = float("-inf")

    def ping(self, settings: Settings) -> bool:
        """True when the server answered. It never raises: a sleeping InstaBox must not make the board look broken."""
        if not self._busy.acquire(blocking=False):
            return False
        try:
            if time.monotonic() - self._last < self._gap:
                return False
            self._last = time.monotonic()
            # No service token is sent: /healthz is public. The timeout is long because the request that wakes the machine waits for it.
            with build_opener(NoRedirect()).open(f"{_distribution_base(settings)}/healthz", timeout=self._timeout) as response:
                return response.status == 200
        except RuntimeError:
            return False  # no license server is configured
        except (OSError, ValueError, HTTPException) as exc:
            logger.warning("keep-awake: the license server did not answer (%s)", type(exc).__name__)
            return False
        finally:
            self._busy.release()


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

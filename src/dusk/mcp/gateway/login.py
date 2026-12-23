"""Logins for servers that ask for one (OAuth). Each project has its own for each server.

The SDK runs the login in the browser, saves its tokens in <DUSK_HOME>/mcp/oauth.sqlite3, which only
the user can read, and renews them. They are saved for the server's exact address, so an entry that
changes to another address does not send them there.
"""

from __future__ import annotations

import asyncio
import ipaddress
from collections.abc import Coroutine, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from mcp.client.oauth import (
    AuthorizationFailedError,
    AuthorizationRequiredError,
    Challenge,
    FileOAuthStore,
    OAuthApp,
    OAuthError,
    OAuthUnavailableError,
    PreRegistrationRequiredError,
    UserAuth,
    authorize_in_browser,
)

from dusk.common.errors import DuskError
from dusk.constants import get_home
from dusk.mcp.gateway.manifest import McpServerSpec

# Services show this name when they ask the user to allow the login.
_APP_NAME = "Dusk"


class LoginNeeded(DuskError):
    """The user has to log in, or log in again. `challenge` is how the server asked for it."""

    def __init__(self, message: str, challenge: Challenge | None = None) -> None:
        super().__init__(message)
        self.challenge = challenge


def can_log_in(spec: McpServerSpec) -> bool:
    """Whether Dusk logs in if this server asks for it: not if the entry already has credentials."""
    if not spec.url or any(name.lower() == "authorization" for name in spec.headers):
        return False
    address = urlsplit(spec.url)
    return address.scheme == "https" or _is_this_computer(address.hostname or "")


def saved_login(project: str, spec: McpServerSpec) -> UserAuth:
    """Adds the login to requests, if there is one. Never opens a browser. `spec` has its secrets."""
    app = OAuthApp(_APP_NAME, store=FileOAuthStore(_folder(), encryption_key=None))
    return app.auth(spec.url, user_id=project, account=spec.name)


async def log_in(project: str, spec: McpServerSpec, challenge: Challenge | None, scopes: Sequence[str] = ()) -> None:
    """Open the browser and wait until the user has allowed the login. Replaces an earlier login."""
    if scopes:
        params = {**(challenge.params if challenge else {}), "error": "insufficient_scope", "scope": " ".join(scopes)}
        challenge = Challenge(server_url=spec.url, params=params)
    try:
        await authorize_in_browser(saved_login(project, spec), challenge)
    except OAuthError as error:
        raise DuskError(f"cannot log in to {spec.name}: {explain(error)}") from error


async def log_out(project: str, spec: McpServerSpec) -> bool:
    """Delete the login. Returns whether the service cancelled it too; not every service can."""
    return await saved_login(project, spec).delete_tokens()


def login_state(project: str, spec: McpServerSpec) -> str:
    """"authorized", "expired" or "not_authorized", from what is saved. Connects to nothing."""
    if not (_folder() / "oauth.sqlite3").exists():
        return "not_authorized"
    # In a thread, because the caller may be running in an event loop.
    with ThreadPoolExecutor(1) as thread:
        return thread.submit(asyncio.run, _state(project, spec)).result()


async def _state(project: str, spec: McpServerSpec) -> str:
    return (await saved_login(project, spec).status()).state


def explain(error: OAuthError) -> str:
    if isinstance(error, AuthorizationRequiredError):
        return "it needs you to log in"
    if isinstance(error, PreRegistrationRequiredError):
        return (
            "Dusk cannot get a login for it, because it does not let apps register themselves. "
            "If it accepts an API key or access token, put that in `headers`."
        )
    if isinstance(error, AuthorizationFailedError):
        return f"the login was not completed ({error})"
    if isinstance(error, OAuthUnavailableError):
        return f"its login service cannot be used right now ({error})"
    return f"Dusk cannot log in to it ({error}). Check its `url`, `headers` and secrets."


def _folder() -> Path:
    return get_home() / "mcp"


def _is_this_computer(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def run_login(login: Coroutine[Any, Any, None]) -> None:
    try:
        asyncio.run(login)
    except KeyboardInterrupt:
        raise DuskError("login cancelled") from None

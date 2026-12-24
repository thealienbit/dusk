"""Keeps other websites away from Dusk.

Dusk has no login and only listens on this computer. But the user's own browser can reach it, and
so can any website open in that browser. Dusk can open terminals, so it must only listen to its
own pages. `Guard` stands in front of every route and stops these attacks:

- Cross-site requests: a website sends a request to Dusk's API.
- DNS rebinding: a website points its own domain at 127.0.0.1, so that Dusk seems part of it.
- Clickjacking: a website shows Dusk in an invisible frame, and gets the user to click in it.

Programs that are not browsers are let through. They could run commands without Dusk anyway.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

NOT_LOCAL = (
    "Dusk only answers on localhost. Open it at 127.0.0.1 or localhost, "
    "through an SSH tunnel if it runs on another computer."
)
NOT_DUSK = "Only Dusk's own pages can do this"


class Guard:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        refusal = _refusal(scope)
        if refusal and scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": 1008})
            return

        async def send_unframed(message: Message) -> None:
            if message["type"] == "http.response.start":
                # Added to any policy the route sets itself. The browser applies both.
                MutableHeaders(scope=message).append("Content-Security-Policy", "frame-ancestors 'self'")
            await send(message)

        app = JSONResponse({"detail": refusal}, status_code=403) if refusal else self.app
        await app(scope, receive, send_unframed)


def _refusal(scope: Scope) -> str | None:
    """Why a request is refused, or None if it may pass."""
    headers = Headers(scope=scope)
    host = headers.get("host", "")
    if not _is_local(host):
        return NOT_LOCAL

    # Browsers set both headers themselves, so a website cannot fake them. They leave out
    # Sec-Fetch-Site for WebSockets, and old browsers do not know it.
    site = headers.get("sec-fetch-site")
    if site and scope["type"] == "http":
        # "none" is an address the user typed, or a bookmark
        allowed = site in ("same-origin", "none") or _is_link_to_a_page(scope, headers)
    else:
        origin = headers.get("origin")
        allowed = origin is None or _address(origin) == host.lower()
    return None if allowed else NOT_DUSK


def _is_link_to_a_page(scope: Scope, headers: Headers) -> bool:
    """Other sites may link to Dusk's pages. Under /api/, opening an address can already do something."""
    return (
        scope["method"] == "GET"
        and headers.get("sec-fetch-mode") == "navigate"
        and headers.get("sec-fetch-dest") == "document"
        and not scope["path"].startswith("/api/")
    )


def _is_local(host: str) -> bool:
    try:
        return urlsplit(f"//{host}").hostname in _LOCAL_HOSTS
    except ValueError:
        return False


def _address(origin: str) -> str | None:
    """The host and port of an origin."""
    try:
        return urlsplit(origin).netloc.lower()
    except ValueError:
        return None

"""Other websites that are open in the user's browser must not reach Dusk."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.ui.app import create_app
from dusk.ui.guard import NOT_DUSK, NOT_LOCAL

HOST = "127.0.0.1:4173"  # set in conftest.py
LINK = {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}

# What a browser sends along for a page that is not Dusk's
OTHER_PAGES = [
    {"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
    {"Origin": "http://127.0.0.1:3000", "Sec-Fetch-Site": "same-site"},  # another local port
    {"Sec-Fetch-Site": "cross-site"},  # an image or a script, for example
    # Browsers that do not send Sec-Fetch-Site
    {"Origin": "https://evil.example"},
    {"Origin": "http://127.0.0.1:3000"},
    {"Origin": "http://127.0.0.1.evil.example"},
    {"Origin": "http://[broken"},
    {"Origin": "null"},
]


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "home"))
    registry = Registry()
    init_project(registry, name="demo", init_git=False, auto_detect_source=False)
    return create_app(registry=registry)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize("headers", OTHER_PAGES)
def test_other_pages_are_refused(client: TestClient, headers: dict[str, str]) -> None:
    reply = client.get("/api/health", headers=headers)
    assert (reply.status_code, reply.json()) == (403, {"detail": NOT_DUSK})


def test_no_route_skips_the_guard(client: TestClient, app: FastAPI) -> None:
    # First a route that does no harm if the guard is broken
    assert client.get("/api/health", headers=OTHER_PAGES[0]).status_code == 403

    routes = [(method, path) for path, methods in app.openapi()["paths"].items() for method in methods]
    assert len(routes) > 50 and ("post", "/api/projects/{slug}/mcp/servers") in routes
    for method, path in [*routes, ("get", "/"), ("get", "/assets/x.js"), ("get", "/static/index.html")]:
        address = re.sub(r"{\w+}", "x", path)
        for headers, reason in ((OTHER_PAGES[0], NOT_DUSK), ({"Host": "evil.example"}, NOT_LOCAL)):
            reply = client.request(method, address, headers=headers)
            assert (reply.status_code, reply.json()) == (403, {"detail": reason}), f"{method} {path}"


@pytest.mark.parametrize("host", ["evil.example", "evil.example:4173", "127.0.0.1.evil.example", "[broken", ""])
def test_a_domain_that_points_to_this_computer_is_refused(client: TestClient, host: str) -> None:
    # To the browser, a page on that domain and Dusk are the same site
    headers = {"Host": host, "Origin": f"http://{host}", "Sec-Fetch-Site": "same-origin"}
    reply = client.get("/api/projects", headers=headers)
    assert (reply.status_code, reply.json()) == (403, {"detail": NOT_LOCAL})


@pytest.mark.parametrize(
    "headers",
    [
        {},  # not a browser, such as the desktop app's health check
        {"Sec-Fetch-Site": "same-origin", "Origin": f"http://{HOST}"},
        {"Sec-Fetch-Site": "none", **LINK},  # a typed address
        {"Origin": f"http://{HOST}"},
        {"Host": "localhost:5173", "Origin": "http://localhost:5173"},  # a tunnel or the dev server
        {"Host": "[::1]:4173", "Origin": "http://[::1]:4173"},
        {"Host": "LocalHost"},
    ],
)
def test_dusk_itself_is_let_through(client: TestClient, headers: dict[str, str]) -> None:
    assert client.get("/api/health", headers=headers).status_code == 200
    assert client.put("/api/settings/appearance", json={"theme": "dark"}, headers=headers).status_code == 200


def test_other_sites_can_link_to_pages_but_not_to_the_api(client: TestClient) -> None:
    link = {"Sec-Fetch-Site": "cross-site", **LINK}
    assert client.get("/projects/demo", headers=link).status_code == 200
    assert client.get("/api/health", headers=link).status_code == 403
    assert client.post("/projects/demo", headers=link).status_code == 403
    in_a_frame = {**link, "Sec-Fetch-Dest": "iframe"}
    assert client.get("/projects/demo", headers=in_a_frame).status_code == 403


def test_only_dusk_can_frame_its_pages(client: TestClient) -> None:
    for reply in (client.get("/"), client.get("/api/health"), client.get("/", headers=OTHER_PAGES[0])):
        assert reply.headers["content-security-policy"] == "frame-ancestors 'self'"


def test_only_dusks_own_page_can_connect_to_a_terminal(client: TestClient) -> None:
    created = client.post("/api/projects/demo/terminals", json={"preset": "shell", "cwd": "vault"})
    address = f"/api/projects/demo/terminals/{created.json()['session']['id']}/ws"

    def connects(headers: dict[str, str]) -> bool:
        try:
            with client.websocket_connect(address, headers=headers):
                return True
        except WebSocketDisconnect as refused:
            assert refused.code == 1008
            return False

    assert connects({"Origin": f"http://{HOST}"})
    assert connects({})  # not a browser
    for origin in ("https://evil.example", "http://127.0.0.1:3000", "null"):
        assert not connects({"Origin": origin})
    assert not connects({"Host": "evil.example", "Origin": "http://evil.example"})

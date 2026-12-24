"""The API of the MCP servers page."""
# ruff: noqa: F811  (fixtures imported from test_mcp_gateway)

from __future__ import annotations

import asyncio
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_mcp_gateway import UPSTREAM, browser, events, http_server, project, starts  # noqa: F401

from dusk.mcp.gateway import manifest, secrets
from dusk.registry import ProjectEntry
from dusk.ui.app import create_app
from dusk.ui.mcp import _wait_for

API = "/api/projects/demo/mcp"


@pytest.fixture
def page(project: ProjectEntry) -> TestClient:
    return TestClient(create_app())


def _add(page: TestClient, name: str = "tickets", **settings: Any) -> dict[str, Any]:
    settings = settings or {"command": f"'{sys.executable}' '{UPSTREAM}'"}
    response = page.post(f"{API}/servers", json={"name": name, **settings})
    assert response.status_code == 200, response.text
    return next(server for server in response.json()["servers"] if server["name"] == name)


def _approve(page: TestClient, server: dict[str, Any]) -> Any:
    return page.post(f"{API}/servers/{server['name']}/approve", json={"fingerprint": server["fingerprint"]})


def test_add_approve_check_and_remove(page: TestClient, project: ProjectEntry) -> None:
    assert page.get(API).json() == {"servers": [], "error": None, "notes": []}
    server = _add(page)
    assert (server["status"], server["tools"]) == ("not approved", [])
    assert server["settings"] == {"command": sys.executable, "args": [UPSTREAM]}

    approved = _approve(page, server).json()["servers"][0]
    assert approved["status"] == "ready" and not approved["logged_in"]
    assert {"name": "tickets__search", "description": "Search for text."} in approved["tools"]
    assert page.post(f"{API}/servers/tickets/check").json()["servers"][0]["status"] == "ready"

    assert page.delete(f"{API}/servers/tickets").json()["servers"] == []
    assert "tickets" not in manifest.read_manifest_text(project.vault_path)


def test_only_the_settings_the_user_saw_are_approved(
    page: TestClient, project: ProjectEntry, starts: Callable[[], list[int]]
) -> None:
    seen = _add(page)
    manifest.remove_server(project.vault_path, "tickets")
    now = _add(page, command=f"{sys.executable} {UPSTREAM}", env={"STARTS": str(project.vault_path.parent / "starts")})
    refused = _approve(page, seen)
    assert refused.status_code == 409 and "changed" in refused.json()["detail"]
    assert starts() == []
    assert page.get(API).json()["servers"] == [now]


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/servers", {"name": "evil", "command": "true"}),
        ("POST", "/servers/tickets/approve", {"fingerprint": ""}),
        ("POST", "/servers/tickets/check", None),
        ("POST", "/servers/tickets/login", None),
        ("POST", "/servers/tickets/logout", None),
        ("DELETE", "/servers/tickets", None),
        ("PUT", "/secrets/TOKEN", {"value": "x"}),
        ("PUT", "/manifest", {"content": "", "base_hash": ""}),
    ],
)
def test_other_websites_can_change_nothing(page: TestClient, method: str, path: str, body: Any) -> None:
    before = _add(page)
    for origin in ("https://evil.example", "null", "http://127.0.0.1.evil.example", "http://localhost:5173"):
        assert page.request(method, API + path, json=body, headers={"Origin": origin}).status_code == 403
    assert page.get(API).json()["servers"] == [before]
    assert page.get(API, headers={"Origin": "http://127.0.0.1:4173"}).status_code == 200


def test_a_secret_is_saved_and_never_sent_back(page: TestClient, http_server: Any) -> None:
    server = _add(page, url=http_server(), headers={"Authorization": "Bearer ${TOKEN}"})
    assert server["status"] == "missing secret"
    assert server["secrets"] == [{"name": "TOKEN", "saved": False}]

    saved = page.put(f"{API}/secrets/TOKEN", json={"value": " s3cret\n"})
    server = saved.json()["servers"][0]
    assert (server["status"], server["secrets"]) == ("not approved", [{"name": "TOKEN", "saved": True}])
    assert secrets.read_secrets("demo") == {"TOKEN": "s3cret"}
    approved = _approve(page, server)
    assert approved.json()["servers"][0]["status"] == "ready"
    for response in (saved, approved, page.get(API), page.get(f"{API}/manifest")):
        assert "s3cret" not in response.text


def test_approve_logs_in_and_logout_turns_it_off(
    page: TestClient, tmp_path: Path, http_server: Any, browser: list[str], events: Callable[[], list[str]]
) -> None:
    server = _add(page, url=http_server(EVENTS=str(tmp_path / "events")))
    approved = _approve(page, server).json()["servers"][0]
    assert approved["status"] == "ready" and approved["logged_in"] and len(browser) == 1

    # The service forgets the login, so a check asks for a new one instead of naming a command
    http_server.stop()
    http_server(EVENTS=str(tmp_path / "events"))
    refused = page.post(f"{API}/servers/tickets/check")
    assert (refused.status_code, refused.json()["detail"]) == (401, "It needs you to log in.")
    assert page.post(f"{API}/servers/tickets/login").status_code == 200 and len(browser) == 2

    out = page.post(f"{API}/servers/tickets/logout").json()
    assert out["cancelled"] and out["servers"][0]["status"] == "not approved"
    assert not out["servers"][0]["logged_in"]


def test_closing_the_page_ends_the_wait_for_a_login() -> None:
    """Dusk closes its terminals only after its last request, so none may wait for the user."""
    finish = threading.Event()

    class ClosedPage:
        async def is_disconnected(self) -> bool:
            return True

    def work() -> dict[str, Any]:
        finish.wait(10)
        return {"late": True}

    try:
        assert asyncio.run(asyncio.wait_for(_wait_for(work, ClosedPage()), 5)) == {}  # type: ignore[arg-type]
    finally:
        finish.set()


def test_mistakes_are_explained(page: TestClient, project: ProjectEntry) -> None:
    _add(page)
    for new, problem in (
        ({"name": "tickets", "command": "npx"}, "already has"),
        ({"name": "Bad Name", "command": "npx"}, "lower-case"),
        ({"name": "a"}, "needs either"),
        ({"name": "a", "command": "npx 'x"}, "no closing quotation"),
    ):
        response = page.post(f"{API}/servers", json=new)
        assert response.status_code == 400 and problem in response.json()["detail"]
    server = _add(page, "gone", command="no-such-command")
    assert "was not found" in _approve(page, server).json()["detail"]

    path = manifest.manifest_path(project.vault_path)
    path.write_text("servers:\n  a: {url: x}\n")
    [invalid] = page.get(API).json()["servers"]
    assert invalid["status"] == "invalid" and "http" in invalid["problem"]
    path.write_text("servers: [")
    shown = page.get(API).json()
    assert shown["servers"] == [] and "not valid YAML" in shown["error"]


def test_editing_the_file(page: TestClient, project: ProjectEntry) -> None:
    path = manifest.manifest_path(project.vault_path)
    assert not path.exists()
    file = page.get(f"{API}/manifest").json()
    assert (file["name"], file["content"]) == ("mcp.yaml", "")

    def save(content: str, base_hash: str) -> Any:
        return page.put(f"{API}/manifest", json={"content": content, "base_hash": base_hash})

    text = "# ours\nservers:\n  a: {command: npx}\n"
    assert save(text, file["hash"]).json()["servers"][0]["name"] == "a"
    assert path.read_text() == text
    assert save("servers: {}\n", file["hash"]).status_code == 409
    file = page.get(f"{API}/manifest").json()
    wrong = save("servers:\n  a: {command: npx, url: x}\n", file["hash"])
    assert wrong.status_code == 400 and wrong.json()["detail"].startswith("a: ")
    assert path.read_text() == text

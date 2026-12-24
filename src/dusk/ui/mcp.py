"""The API of the MCP servers page. It does what the `dusk mcp` commands do.

Most functions are not async, so FastAPI runs each in a thread. The two that can wait minutes for
the user to log in use `_wait_for`.
"""

from __future__ import annotations

import asyncio
import shlex
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import Future
from contextlib import contextmanager
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from dusk.common.errors import DuskError
from dusk.common.files import content_hash
from dusk.mcp.gateway import manifest, secrets, servers
from dusk.mcp.gateway.login import LoginNeeded
from dusk.mcp.gateway.servers import Checked, ProjectServer
from dusk.registry import ProjectEntry
from dusk.runtime.state import StaleFileError, check_unchanged


class NewServer(BaseModel):
    name: str
    url: str = ""
    headers: dict[str, str] = {}
    # As it would be typed in a terminal
    command: str = ""
    env: dict[str, str] = {}


class Approval(BaseModel):
    # Of the settings the user was shown
    fingerprint: str


class SecretValue(BaseModel):
    value: str


class ManifestText(BaseModel):
    content: str
    base_hash: str


def mcp_router(get_project: Callable[[str], ProjectEntry]) -> APIRouter:
    router = APIRouter(prefix="/api/projects/{slug}/mcp")

    @router.get("")
    def list_servers(slug: str) -> dict[str, Any]:
        return _servers(get_project(slug))

    @router.post("/servers")
    def add_server(slug: str, new: NewServer) -> dict[str, Any]:
        entry = get_project(slug)
        with _errors():
            try:
                command, *args = shlex.split(new.command) or [""]
            except ValueError as error:
                raise DuskError(f"the command cannot be read: {str(error).lower()}") from error
            settings = {**new.model_dump(exclude={"name"}), "command": command, "args": args}
            servers.add_server(entry, manifest.parse_server(new.name.strip(), settings))
        return _servers(entry)

    @router.delete("/servers/{name}")
    def remove_server(slug: str, name: str) -> dict[str, Any]:
        entry = get_project(slug)
        with _errors():
            servers.remove_server(entry, name)
        return _servers(entry)

    @router.post("/servers/{name}/approve")
    async def approve(slug: str, name: str, approval: Approval, request: Request) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            entry = get_project(slug)
            with _errors():
                spec = servers.find_server(entry, name)
                if spec.fingerprint != approval.fingerprint:
                    raise StaleFileError(f"The settings of {name} changed, so they were not approved.")
                checked = servers.approve(entry, spec)
            return _servers(entry, checked)

        return await _wait_for(work, request)

    @router.post("/servers/{name}/check")
    def check(slug: str, name: str) -> dict[str, Any]:
        entry = get_project(slug)
        with _errors():
            checked = servers.check(entry, name)
        return _servers(entry, checked)

    @router.post("/servers/{name}/login")
    async def log_in(slug: str, name: str, request: Request) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            entry = get_project(slug)
            with _errors():
                checked = servers.log_in(entry, name)
            return _servers(entry, checked)

        return await _wait_for(work, request)

    @router.post("/servers/{name}/logout")
    def log_out(slug: str, name: str) -> dict[str, Any]:
        entry = get_project(slug)
        with _errors():
            cancelled = servers.log_out(entry, name)
        return {**_servers(entry), "cancelled": cancelled}

    @router.put("/secrets/{name}")
    def set_secret(slug: str, name: str, secret: SecretValue) -> dict[str, Any]:
        entry = get_project(slug)
        with _errors():
            secrets.set_secret(entry.slug, name, secret.value.strip())
        return _servers(entry)

    @router.get("/manifest")
    def read_manifest(slug: str) -> dict[str, str]:
        entry = get_project(slug)
        path = manifest.manifest_path(entry.vault_path)
        with _errors():
            content = manifest.read_manifest_text(entry.vault_path)
        return {"name": path.name, "path": str(path), "content": content, "hash": content_hash(content)}

    @router.put("/manifest")
    def write_manifest(slug: str, edited: ManifestText) -> dict[str, Any]:
        entry = get_project(slug)
        with _errors():
            check_unchanged(manifest.manifest_path(entry.vault_path), edited.base_hash)
            manifest.write_manifest_text(entry.vault_path, edited.content)
        return _servers(entry)

    return router


async def _wait_for(work: Callable[[], dict[str, Any]], request: Request) -> dict[str, Any]:
    """Run `work` in a thread that cannot keep Dusk from stopping.

    If the page is closed, the work goes on but this request ends. Dusk only closes its terminals
    after its last request, so quitting the app during a login would otherwise cut them off.
    """
    result: Future[dict[str, Any]] = Future()

    def run() -> None:
        try:
            result.set_result(work())
        except BaseException as error:
            result.set_exception(error)

    threading.Thread(target=run, daemon=True).start()
    while not result.done():
        await asyncio.sleep(0.1)
        if await request.is_disconnected():
            return {}
    return result.result()


@contextmanager
def _errors() -> Iterator[None]:
    """Turn Dusk's errors into responses the page can tell apart."""
    try:
        yield
    except StaleFileError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except LoginNeeded as error:
        # Its own message names the terminal command. The page offers a button instead.
        raise HTTPException(status_code=401, detail="It needs you to log in.") from error
    except DuskError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


def _servers(entry: ProjectEntry, checked: Checked | None = None) -> dict[str, Any]:
    """What the page shows. Every change answers with it, so the page never shows an old state."""
    shown: dict[str, Any] = {"servers": [], "error": None, "notes": checked.notes if checked else []}
    try:
        known = secrets.read_secrets(entry.slug)
        shown["servers"] = [_server(server, known) for server in servers.list_servers(entry)]
    except DuskError as error:
        # Not a failed request: the page can still open the file to fix it.
        shown["error"] = str(error)
    return shown


def _server(server: ProjectServer, known: dict[str, str]) -> dict[str, Any]:
    spec = server.spec
    return {
        "name": server.name,
        "status": server.status,
        "problem": server.todo[:1].upper() + server.todo[1:] if server.status == "invalid" else "",
        # As written in the file: with ${NAME}, never the value behind it
        "settings": spec.settings() if spec else {},
        "fingerprint": spec.fingerprint if spec else "",
        "secrets": [{"name": name, "saved": name in known} for name in spec.secret_names] if spec else [],
        "tools": [
            {"name": name, "description": str(tool.get("description") or "")} for name, tool in server.tools.items()
        ],
        "logged_in": server.logged_in,
    }

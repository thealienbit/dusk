"""A project's MCP servers: their state, and adding, approving, checking and removing them."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from dusk.common.errors import DuskError
from dusk.mcp.gateway import manifest, secrets
from dusk.mcp.gateway.manifest import McpServerSpec
from dusk.registry import ProjectEntry

if TYPE_CHECKING:
    from dusk.mcp.gateway.store import ServerTools

Status = Literal["ready", "not approved", "changed", "missing secret", "invalid"]

# Agents show the tool as mcp__dusk__<server>__<tool>, and some models refuse longer names.
_LONGEST_NAME = 64 - len("mcp__dusk__")
_TOOL_NAME = re.compile(r"[A-Za-z0-9_./-]+")
_SOUNDS_SECRET = re.compile(r"auth|token|key|secret|password", re.IGNORECASE)


@dataclass(frozen=True)
class ProjectServer:
    """One entry of `_meta/mcp.yaml`, and whether agents get its tools."""

    name: str
    status: Status
    # What the user has to do, unless the server is ready
    todo: str = ""
    spec: McpServerSpec | None = None
    # The tools agents get, as the server describes them, by the name agents see
    tools: dict[str, dict[str, Any]] = field(default_factory=dict)
    instructions: str = ""


@dataclass(frozen=True)
class Checked:
    """What connecting to a server showed."""

    tools: list[str]
    notes: list[str]


def list_servers(entry: ProjectEntry) -> list[ProjectServer]:
    """Every server the project lists. Connects to none of them."""
    listed = manifest.load_manifest(entry.vault_path)
    servers = [
        ProjectServer(name, "invalid", f"fix it in {manifest.MANIFEST_REL_PATH}: {problem}")
        for name, problem in listed.errors.items()
    ]
    if not listed.servers:
        return servers
    # Imported here so projects without MCP servers do not pay for loading SQLAlchemy.
    from dusk.mcp.gateway import store

    approvals = store.load_approvals(entry.slug)
    known = secrets.read_secrets(entry.slug)
    for name, spec in listed.servers.items():
        approval = approvals.get(name)
        missing = _missing_secrets(spec, known)
        if missing:
            todo = " and ".join(f"`dusk mcp secret {secret} -p {entry.slug}`" for secret in missing)
            servers.append(ProjectServer(name, "missing secret", f"run {todo}", spec))
        elif approval is None or approval.fingerprint != spec.fingerprint:
            status: Status = "changed" if approval else "not approved"
            todo = f"run `dusk mcp approve {name} -p {entry.slug}`"
            servers.append(ProjectServer(name, status, todo, spec))
        else:
            tools, _ = visible_tools(spec, approval.offers.tools)
            servers.append(ProjectServer(name, "ready", "", spec, tools, approval.offers.instructions))
    return servers


def visible_tools(
    spec: McpServerSpec, tools: list[dict[str, Any]]
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """The tools agents get, by the name they see, and notes about any that were left out."""
    visible: dict[str, dict[str, Any]] = {}
    notes = []
    for tool in tools:
        name = str(tool["name"])
        shown = f"{spec.name}__{name}"
        if name in spec.hide:
            continue
        if not _TOOL_NAME.fullmatch(name):
            notes.append(f"left out {name!r}: agents cannot use a tool with that name")
        elif len(shown) > _LONGEST_NAME:
            notes.append(f"left out {name}: {shown} is too long for some agents. A shorter server name helps.")
        else:
            visible[shown] = tool
    offered = {tool["name"] for tool in tools}
    notes += [f"`hide` lists {name!r}, which the server does not have" for name in spec.hide if name not in offered]
    return visible, notes


def add_server(entry: ProjectEntry, spec: McpServerSpec) -> list[str]:
    """Add a server to `_meta/mcp.yaml`. Returns warnings. It still needs approval."""
    manifest.add_server(entry.vault_path, spec)
    return [
        f"{name} is written in {manifest.MANIFEST_REL_PATH}, which is shared through git. If it is "
        "a secret, write ${NAME} there instead and save the value with `dusk mcp secret NAME`."
        for name, value in [*spec.headers.items(), *spec.env.items()]
        if _SOUNDS_SECRET.search(name) and "${" not in value
    ]


def remove_server(entry: ProjectEntry, name: str) -> None:
    from dusk.mcp.gateway import store

    manifest.remove_server(entry.vault_path, name)
    store.remove_approval(entry.slug, name)


def find_server(entry: ProjectEntry, name: str) -> McpServerSpec:
    listed = manifest.load_manifest(entry.vault_path)
    if name in listed.errors:
        raise DuskError(f"{name}: {listed.errors[name]}")
    if name not in listed.servers:
        names = ", ".join(listed.servers) or "none"
        raise DuskError(f"{manifest.MANIFEST_REL_PATH} has no server named {name!r} (it has: {names})")
    return listed.servers[name]


def approve(entry: ProjectEntry, spec: McpServerSpec) -> Checked:
    """Connect to a server and, if that works, let agents in this project use it.

    Takes the settings the user saw, so an edit made meanwhile is not approved with them.
    """
    from dusk.mcp.gateway import store

    offers = _connect(entry, spec)
    store.save_approval(entry.slug, spec.name, spec.fingerprint, offers)
    tools, notes = visible_tools(spec, offers.tools)
    return Checked(list(tools), notes)


def check(entry: ProjectEntry, name: str) -> Checked:
    """Connect to an approved server and save its current tools."""
    from dusk.mcp.gateway import store

    spec = find_server(entry, name)
    approval = store.load_approvals(entry.slug).get(name)
    if approval is None or approval.fingerprint != spec.fingerprint:
        raise DuskError(f"{name} is not approved; run `dusk mcp approve {name} -p {entry.slug}`")
    offers = _connect(entry, spec)
    store.update_tools(entry.slug, name, spec.fingerprint, offers)
    tools, notes = visible_tools(spec, offers.tools)
    before, _ = visible_tools(spec, approval.offers.tools)
    if new := [tool for tool in tools if tool not in before]:
        notes.append(f"new since the last check: {', '.join(new)}")
    if gone := [tool for tool in before if tool not in tools]:
        notes.append(f"gone since the last check: {', '.join(gone)}")
    return Checked(list(tools), notes)


def _connect(entry: ProjectEntry, spec: McpServerSpec) -> ServerTools:
    from dusk.mcp.gateway.connection import read_offers

    known = secrets.read_secrets(entry.slug)
    if missing := _missing_secrets(spec, known):
        commands = "\n".join(f"  dusk mcp secret {name} -p {entry.slug}" for name in missing)
        raise DuskError(f"{spec.name} needs a secret that is not saved yet. Run:\n{commands}")
    return asyncio.run(read_offers(spec, known))


def _missing_secrets(spec: McpServerSpec, known: dict[str, str]) -> list[str]:
    return [name for name in spec.secret_names if name not in known]

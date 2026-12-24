"""A project's MCP servers: their state, and adding, approving, logging in, checking and removing."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from dusk.common.errors import DuskError
from dusk.mcp.gateway import manifest, secrets
from dusk.mcp.gateway.manifest import McpServerSpec
from dusk.registry import ProjectEntry

if TYPE_CHECKING:
    from dusk.mcp.gateway.store import Approval, ServerTools

# With "login needed", agents still see the tools: calls work again as soon as the user logs in.
Status = Literal["ready", "login needed", "not approved", "changed", "missing secret", "invalid"]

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
    # Whether a login is saved for it, even one that expired
    logged_in: bool = False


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
    status: Status
    for name, spec in listed.servers.items():
        approval = approvals.get(name)
        missing = _missing_secrets(spec, known)
        login = _login_state(entry, spec, known)
        logged_in = login != "not_authorized"
        if missing:
            todo = " and ".join(f"`dusk mcp secret {secret} -p {entry.slug}`" for secret in missing)
            servers.append(ProjectServer(name, "missing secret", f"run {todo}", spec))
        elif approval is None or approval.fingerprint != spec.fingerprint:
            status = "changed" if approval else "not approved"
            todo = f"run `dusk mcp approve {name} -p {entry.slug}`"
            servers.append(ProjectServer(name, status, todo, spec, logged_in=logged_in))
        else:
            tools, _ = visible_tools(spec, approval.offers.tools)
            status, todo = "ready", ""
            if login == "expired":
                status, todo = "login needed", f"run `dusk mcp login {name} -p {entry.slug}`"
            instructions = approval.offers.instructions
            servers.append(ProjectServer(name, status, todo, spec, tools, instructions, logged_in))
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

    spec = manifest.load_manifest(entry.vault_path).servers.get(name)
    manifest.remove_server(entry.vault_path, name)
    store.remove_approval(entry.slug, name)
    known = secrets.read_secrets(entry.slug)
    if spec is not None and _login_state(entry, spec, known) != "not_authorized":
        from dusk.mcp.gateway.login import log_out

        asyncio.run(log_out(entry.slug, spec.with_secrets(known)))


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

    If the server asks for a login, this opens the browser and waits for the user.
    Takes the settings the user saw, so an edit made meanwhile is not approved with them.
    """
    from dusk.mcp.gateway import store
    from dusk.mcp.gateway.login import LoginNeeded, log_in, run_login

    try:
        offers = _connect(entry, spec)
    except LoginNeeded as needed:
        run_login(log_in(entry.slug, spec.with_secrets(secrets.read_secrets(entry.slug)), needed.challenge))
        offers = _connect(entry, spec)
    store.save_approval(entry.slug, spec.name, spec.fingerprint, offers)
    tools, notes = visible_tools(spec, offers.tools)
    return Checked(list(tools), notes)


def check(entry: ProjectEntry, name: str) -> Checked:
    """Connect to an approved server and save its current tools."""
    from dusk.mcp.gateway import store

    spec, approval = _approved(entry, name)
    offers = _connect(entry, spec)
    store.update_tools(entry.slug, name, spec.fingerprint, offers)
    tools, notes = visible_tools(spec, offers.tools)
    before, _ = visible_tools(spec, approval.offers.tools)
    if new := [tool for tool in tools if tool not in before]:
        notes.append(f"new since the last check: {', '.join(new)}")
    if gone := [tool for tool in before if tool not in tools]:
        notes.append(f"gone since the last check: {', '.join(gone)}")
    return Checked(list(tools), notes)


def log_in(entry: ProjectEntry, name: str, scopes: Sequence[str] = ()) -> Checked:
    """Log in to an approved server again: the login expired, needs more scopes, or is to change account."""
    from dusk.mcp.gateway import login

    spec, _ = _approved(entry, name)
    challenge = None
    try:
        _connect(entry, spec)
    except login.LoginNeeded as needed:
        challenge = needed.challenge
    else:
        if _login_state(entry, spec, secrets.read_secrets(entry.slug)) == "not_authorized":
            raise DuskError(f"{name} works without a login")
    filled = spec.with_secrets(secrets.read_secrets(entry.slug))
    login.run_login(login.log_in(entry.slug, filled, challenge, scopes))
    return check(entry, name)


def log_out(entry: ProjectEntry, name: str) -> bool:
    """Delete a server's login and withdraw its approval. Returns whether the service cancelled it too."""
    from dusk.mcp.gateway import login, store

    spec = find_server(entry, name)
    known = secrets.read_secrets(entry.slug)
    if _login_state(entry, spec, known) == "not_authorized":
        raise DuskError(f"{name} has no saved login")
    store.remove_approval(entry.slug, name)
    return asyncio.run(login.log_out(entry.slug, spec.with_secrets(known)))


def _approved(entry: ProjectEntry, name: str) -> tuple[McpServerSpec, Approval]:
    from dusk.mcp.gateway import store

    spec = find_server(entry, name)
    approval = store.load_approvals(entry.slug).get(name)
    if approval is None or approval.fingerprint != spec.fingerprint:
        raise DuskError(f"{name} is not approved; run `dusk mcp approve {name} -p {entry.slug}`")
    return spec, approval


def _login_state(entry: ProjectEntry, spec: McpServerSpec, known: dict[str, str]) -> str:
    if not spec.url or _missing_secrets(spec, known):
        return "not_authorized"
    from dusk.mcp.gateway import login

    filled = spec.with_secrets(known)
    return login.login_state(entry.slug, filled) if login.can_log_in(filled) else "not_authorized"


def _connect(entry: ProjectEntry, spec: McpServerSpec) -> ServerTools:
    from dusk.mcp.gateway.connection import read_offers

    known = secrets.read_secrets(entry.slug)
    if missing := _missing_secrets(spec, known):
        commands = "\n".join(f"  dusk mcp secret {name} -p {entry.slug}" for name in missing)
        raise DuskError(f"{spec.name} needs a secret that is not saved yet. Run:\n{commands}")
    return asyncio.run(read_offers(entry.slug, spec, known))


def _missing_secrets(spec: McpServerSpec, known: dict[str, str]) -> list[str]:
    return [name for name in spec.secret_names if name not in known]

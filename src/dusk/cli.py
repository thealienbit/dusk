"""Unified CLI entrypoint for Dusk."""

from __future__ import annotations

import argparse
import getpass
import json
import shlex
import shutil
import sys
import time
import webbrowser
from pathlib import Path
from typing import TYPE_CHECKING

from dusk.common.errors import DuskError
from dusk.common.git import SourceSpec
from dusk.constants import APP_NAME, DEFAULT_UI_HOST, DEFAULT_UI_PORT
from dusk.desktop import install, is_installed, open_app
from dusk.excalidraw.runner import (
    build_diagrams,
    check_diagrams,
    discover_diagrams,
    render_diagram,
)
from dusk.registry import ProjectEntry, Registry
from dusk.runtime import (
    MANIFEST_REL_PATH,
    init_shared_envs,
    list_shared_envs,
    load_manifest,
    read_service_logs,
    runtime_down,
    runtime_externals,
    runtime_restart,
    runtime_status,
    runtime_stop,
    runtime_switch,
    runtime_up,
    service_log_path,
    shared_env_path,
    validate_manifest,
)
from dusk.scaffold import add_area, init_project
from dusk.upgrade import run_upgrade, version_text
from dusk.vault.audit import audit as run_audit
from dusk.vault.git_sync import configure_vault_git, pull_vault, push_vault, vault_git_status

if TYPE_CHECKING:
    from dusk.mcp.gateway.servers import Checked


def _parse_sources(values: list[str]) -> dict[str, Path]:
    sources: dict[str, Path] = {}
    for value in values:
        name, sep, raw_path = value.partition("=")
        if not sep or not name.strip() or not raw_path.strip():
            raise DuskError(f"--source must be NAME=PATH, got {value!r}")
        sources[name.strip()] = Path(raw_path.strip()).expanduser().resolve()
    return sources


def _cmd_init(args: argparse.Namespace) -> int:
    registry = Registry()
    sources = _parse_sources(args.source)
    result = init_project(
        registry=registry,
        name=args.name,
        vault_path=Path(args.vault_path) if args.vault_path else None,
        sources=sources,
        areas=args.area or None,
        init_git=not args.no_git,
        auto_detect_source=not args.no_auto_source,
    )
    entry = result.project
    action = "Attached existing vault" if result.attached else "Initialized new vault"
    print(f"{action}: {entry.slug} ({entry.name})")
    print(f"  Vault path: {entry.vault_path}")
    if entry.sources:
        print("  Sources:")
        for repo, path in sorted(entry.sources.items()):
            print(f"    - {repo}: {path}")
    else:
        print("  Sources: (none — add with `dusk projects add-source`)")
    if result.git_initialized:
        print("  Git: initialized repository (branch: main)")
    return 0


def _cmd_projects(args: argparse.Namespace) -> int:
    registry = Registry()
    sub = args.projects_cmd
    if sub == "list":
        entries = registry.list_projects()
        if args.format == "json":
            print(json.dumps([e.public_dict() for e in entries], indent=2))
            return 0
        if not entries:
            print("No projects registered yet. Run `dusk init` to create one.")
            return 0
        for e in entries:
            status = "" if e.vault_path.is_dir() else " [MISSING]"
            src_summary = ", ".join(sorted(e.sources)) or "no sources"
            print(f"- {e.slug} ({e.name}){status}")
            print(f"    vault:   {e.vault_path}")
            print(f"    sources: {src_summary}")
        return 0

    if sub == "info":
        entry = registry.get(args.project)
        print(json.dumps(entry.public_dict(), indent=2))
        return 0

    if sub == "add-source":
        sources = _parse_sources([args.source])
        repo_name, repo_path = next(iter(sources.items()))
        entry = registry.add_source(
            args.project,
            repo_name,
            repo_path,
            branch=args.branch,
            remote=args.remote,
        )
        print(
            f"Added source {repo_name}={repo_path} (tracking {args.remote}/{args.branch}) "
            f"to project {entry.slug}"
        )
        return 0

    if sub == "set-branch":
        entry = registry.set_source_branch(
            args.project, args.name, args.branch, remote=args.remote
        )
        spec = entry.source_configs[args.name]
        print(f"Updated source {args.name!r} on {entry.slug}: tracking {spec.remote}/{spec.branch}")
        return 0

    if sub == "remove-source":
        entry = registry.remove_source(args.project, args.name)
        print(f"Removed source {args.name!r} from project {entry.slug}")
        return 0

    if sub == "add-area":
        entry = registry.get(args.project)
        areas = add_area(entry.vault_path, args.area)
        print(f"Updated systems areas for {entry.slug}: {', '.join(areas)}")
        return 0

    if sub == "remove":
        # Removing a project forgets its services' processes, so Dusk could no longer stop them.
        from dusk.runtime.processes import running_services

        slug = registry.get(args.project).slug
        running = running_services(slug)
        if running:
            raise DuskError(
                f"Services of '{slug}' are still running: {', '.join(running)}. "
                f"Stop them first with `dusk run down -p {slug}`."
            )
        entry = registry.remove(args.project)
        print(f"Unregistered project {entry.slug} (vault at {entry.vault_path})")
        if args.delete_files and entry.vault_path.exists():
            shutil.rmtree(entry.vault_path)
            print(f"Deleted vault directory {entry.vault_path}")
        return 0

    return 1


def _cmd_mcp(args: argparse.Namespace) -> int:
    if args.mcp_cmd == "config":
        snippet = {
            "mcpServers": {
                APP_NAME: {
                    "type": "stdio",
                    "command": APP_NAME,
                    "args": ["mcp"],
                }
            }
        }
        print("# Register once at user level (Claude Code):")
        print(f"claude mcp add {APP_NAME} -s user -- {APP_NAME} mcp\n")
        print("# Or add to your MCP client JSON config:")
        print(json.dumps(snippet, indent=2))
        return 0

    from dusk.mcp.server import DuskSession, build_server

    session = DuskSession(initial_project=args.project)
    build_server(session, project=_mcp_project(session.registry, args.project)).run()
    return 0


def _mcp_project(registry: Registry, project: str | None) -> ProjectEntry | None:
    """The project agents start on, with its MCP servers: the given one, or the one they work in."""
    try:
        return registry.get(project) if project else registry.match_path(Path.cwd())
    except Exception:
        return None  # Dusk's own tools report an unreadable database when they need it


def _cmd_mcp_servers(args: argparse.Namespace) -> int:
    from dusk.mcp.gateway import manifest, secrets, servers

    entry = _resolve_project_entry(args.project)
    if args.mcp_cmd == "list":
        listed = servers.list_servers(entry)
        if args.format == "json":
            rows = [
                {"name": s.name, "status": s.status, "todo": s.todo, "tools": list(s.tools)} for s in listed
            ]
            print(json.dumps(rows, indent=2))
            return 0
        if not listed:
            print(f"Project {entry.slug} has no MCP servers. Add one with `dusk mcp add`.")
        for server in listed:
            detail = server.todo or f"{len(server.tools)} tools"
            print(f"- {server.name}: {server.status} ({detail})")
        return 0

    if args.mcp_cmd == "add":
        command, *command_args = shlex.split(args.server_command) if args.server_command else [""]
        spec = manifest.parse_server(
            args.name,
            {
                "url": args.url,
                "headers": _parse_pairs(args.header, ":", "--header must be 'NAME: VALUE'"),
                "command": command,
                "args": command_args,
                "env": _parse_pairs(args.env, "=", "--env must be NAME=VALUE"),
                "hide": args.hide,
            },
        )
        for warning in servers.add_server(entry, spec):
            print(f"warning: {warning}", file=sys.stderr)
        print(f"Added {spec.name} to {manifest.manifest_path(entry.vault_path)}. Next:")
        known = secrets.read_secrets(entry.slug)
        for name in spec.secret_names:
            if name not in known:
                print(f"  dusk mcp secret {name} -p {entry.slug}")
        print(f"  dusk mcp approve {spec.name} -p {entry.slug}")
        return 0

    if args.mcp_cmd == "approve":
        spec = servers.find_server(entry, args.name)
        # As JSON, so control characters in a pulled file cannot hide part of it.
        print(f"{spec.name} in project {entry.slug}:")
        for name, value in spec.settings().items():
            print(f"  {name}: {json.dumps(value)}", flush=True)
        if not args.yes:
            action = "Run this command" if spec.command else "Connect to this address"
            if not sys.stdin.isatty():
                raise DuskError("nobody is here to confirm this; check the settings above and add --yes")
            if input(f"{action} and give agents in this project its tools? [y/N] ").strip().lower() != "y":
                print("Not approved.")
                return 1
        _print_checked(spec.name, servers.approve(entry, spec))
        print("Agent sessions that are already open get these tools after a restart.")
        return 0

    if args.mcp_cmd == "login":
        _print_checked(args.name, servers.log_in(entry, args.name, args.scope.split()))
        return 0

    if args.mcp_cmd == "logout":
        cancelled = servers.log_out(entry, args.name)
        print(f"Logged out of {args.name}. To use it again, run `dusk mcp approve {args.name} -p {entry.slug}`.")
        if not cancelled:
            print("The service did not confirm the logout. You can also remove Dusk in your account settings there.")
        return 0

    if args.mcp_cmd == "check":
        names = [args.name] if args.name else [s.name for s in servers.list_servers(entry)]
        failed = False
        for name in names:
            try:
                _print_checked(name, servers.check(entry, name))
            except DuskError as error:
                print(f"{name}: {error}", file=sys.stderr)
                failed = True
        return 1 if failed else 0

    if args.mcp_cmd == "remove":
        servers.remove_server(entry, args.name)
        print(f"Removed {args.name} from project {entry.slug}")
        return 0

    if args.mcp_cmd == "secret":
        path = secrets.secrets_path(entry.slug)
        if args.remove:
            secrets.remove_secret(entry.slug, args.name)
            print(f"Removed {args.name} from {path}")
            return 0
        if sys.stdin.isatty():
            value = getpass.getpass(f"{args.name} (hidden): ")
        else:
            value = sys.stdin.read()
        secrets.set_secret(entry.slug, args.name, value.strip())
        print(f"Saved {args.name} in {path}")
        return 0
    return 1


def _parse_pairs(values: list[str], separator: str, problem: str) -> dict[str, str]:
    pairs = {}
    for text in values:
        name, found, value = text.partition(separator)
        if not found or not name.strip():
            raise DuskError(f"{problem}, got {text!r}")
        pairs[name.strip()] = value.strip()
    return pairs


def _print_checked(name: str, checked: Checked) -> None:
    print(f"{name}: works, {len(checked.tools)} tools")
    for tool in checked.tools:
        print(f"  {tool}")
    for note in checked.notes:
        print(f"  note: {note}")


def _cmd_audit(args: argparse.Namespace) -> int:
    registry = Registry()
    roots: dict[str, Path | SourceSpec]
    if args.docs_root:
        docs_root = Path(args.docs_root).expanduser().resolve()
        roots = dict(_parse_sources(args.source))
    else:
        entry = _resolve_project_entry(args.project)
        docs_root = entry.vault_path
        roots = dict(entry.source_configs)
        for name, path in _parse_sources(args.source).items():
            roots[name] = SourceSpec(path=path, branch="main", remote="origin")

    findings = run_audit(
        docs_root,
        roots=roots,
        only_sources=set(args.only_source),
        graph_only=args.graph_only,
        write=args.write,
        full=args.full,
        fetch=args.fetch,
    )
    if args.format == "json":
        print(json.dumps([f.to_dict() for f in findings], indent=2))
    elif findings:
        print("# Documentation audit")
        for f in findings:
            print(f"- **{f.level.upper()}** `{f.page}`: {f.message}")
    else:
        print("# Documentation audit\n\nNo findings.")
    has_errors = any(f.level == "error" for f in findings)
    has_drift = any(f.level == "drift" for f in findings)
    return 1 if has_errors or (has_drift and not args.write) else 0


def _resolve_project_entry(project: str | None) -> ProjectEntry:
    registry = Registry()
    if project:
        return registry.get(project)
    matched = registry.match_path(Path.cwd())
    if matched is None:
        raise DuskError("specify a project slug or run inside a registered project directory")
    return matched


def _resolve_project_vault(project: str | None) -> Path:
    return _resolve_project_entry(project).vault_path


def _cmd_git(args: argparse.Namespace) -> int:
    entry = _resolve_project_entry(args.project)
    if args.git_cmd == "status":
        status = vault_git_status(entry.vault_path)
        if args.format == "json":
            print(json.dumps(status, indent=2))
            return 0
        print(f"Vault git status for {entry.slug} ({entry.vault_path})")
        print(f"  Branch:  {status['branch']}")
        print(f"  Remote:  {status['remote_name']} -> {status['remote_url'] or '(not configured)'}")
        print(f"  Hook:    {'installed (push gated)' if status['hook_installed'] else 'not installed'}")
        print(f"  HEAD:    {status['head_commit'] or '(no commits yet)'}")
        if status["changed_files"]:
            print(f"  Changes: {len(status['changed_files'])} file(s)")
            for item in status["changed_files"]:
                print(f"    {item['status']:>2} {item['path']}")
        else:
            print("  Changes: clean")
        return 0

    if args.git_cmd == "config":
        updated = configure_vault_git(
            entry.vault_path,
            remote_url=args.remote_url,
            branch=args.branch,
            user_name=args.user_name,
            user_email=args.user_email,
        )
        print(json.dumps(updated, indent=2))
        return 0

    return 1


def _cmd_pull(args: argparse.Namespace) -> int:
    entry = _resolve_project_entry(args.project)
    result = pull_vault(entry.vault_path, rebase=not args.no_rebase)
    print(f"Pulled {entry.slug} ({result['remote']}/{result['branch']} @ {result['head_commit']})")
    if result["output"]:
        print(result["output"])
    return 0


def _cmd_push(args: argparse.Namespace) -> int:
    entry = _resolve_project_entry(args.project)
    result = push_vault(entry, message=args.message, fetch_sources=args.fetch)
    if result.get("blocked_by_audit"):
        print(f"error: {result['message']}", file=sys.stderr)
        for f in result.get("findings", []):
            print(f"  - [{f['level'].upper()}] {f['page']}: {f['message']}", file=sys.stderr)
        return 1
    print(
        f"Pushed {entry.slug} to {result['remote']}/{result['branch']} "
        f"(commit {result['commit']})"
    )
    return 0


def _cmd_diagram(args: argparse.Namespace) -> int:
    vault_root = _resolve_project_vault(args.project)
    sub = args.diagram_cmd
    if sub == "list":
        print(json.dumps(discover_diagrams(vault_root), indent=2))
        return 0
    if sub == "check":
        result = check_diagrams(vault_root, name=args.name, modules=args.modules or None)
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    if sub == "build":
        result = build_diagrams(vault_root, name=args.name)
        print(json.dumps(result, indent=2))
        return 0
    if sub == "render":
        result = render_diagram(
            vault_root,
            target=args.target,
            out_path=Path(args.out) if args.out else None,
            width=args.width,
            height=args.height,
        )
        print(json.dumps(result, indent=2))
        return 0
    return 1


def _cmd_db(args: argparse.Namespace) -> int:
    # Imported here so other commands do not pay for loading SQLAlchemy.
    from dusk.db import db_path
    from dusk.db import upgrade as db_upgrade

    path = db_path()
    if args.db_cmd == "status":
        st = db_upgrade.status(path)
        if args.format == "json":
            print(json.dumps(st, indent=2))
            return 0
        print(f"Database: {st['path']}{'' if st['exists'] else ' (not created yet)'}")
        print(f"At migration: {st['current'] or '-'}    Latest: {st['head']}")
        if st["adopt_at"]:
            print(
                f"Created by phase 1 of Dusk, before migrations were recorded. Its first use "
                f"marks it as at {st['adopt_at']} without changing its tables."
            )
        if st["unrecognised"]:
            print("It has tables Dusk does not recognise and no migration record; Dusk will not use it.")
        if not st["known"]:
            print("This database was upgraded by a newer version of Dusk.")
        for line in st["pending"]:
            print(f"  pending {line}")
        if not st["pending"] and st["known"] and not st["unrecognised"]:
            print("Up to date.")
        return 0
    if args.db_cmd == "upgrade":
        before = db_upgrade.status(path)["current"]
        head = db_upgrade.ensure_ready(path)
        print(f"{path}: {'up to date at' if before == head else f'upgraded from {before or chr(45)} to'} {head}")
        return 0
    if args.db_cmd == "revision":
        return _db_revision(args.message, autogenerate=args.autogenerate)
    return 1


def _db_revision(message: str, *, autogenerate: bool) -> int:
    """Write a new migration file into the source checkout (for Dusk developers)."""
    import tempfile

    from alembic import command

    from dusk.db import upgrade as db_upgrade
    from dusk.db.engine import get_engine

    head = db_upgrade.head_revision()
    next_id = f"{int(head) + 1:04d}"
    with tempfile.TemporaryDirectory() as scratch:
        # Autogenerate compares the models with a scratch database at the latest migration.
        engine = get_engine(Path(scratch) / "scratch.db")
        with engine.connect() as conn:
            config = db_upgrade.alembic_config(conn)
            command.upgrade(config, "head")
            conn.commit()
            script = command.revision(
                config, message=message, autogenerate=autogenerate, rev_id=next_id
            )
    paths = [s.path for s in (script if isinstance(script, list) else [script]) if s]
    for written in paths:
        print(f"Wrote {written}")
    return 0


# The largest message the web UI accepts. VS Code sends a whole file in one message, and uvicorn's
# 16 MB would drop the connection. The desktop app and Dusk's own runtime.yaml pass the same value.
WS_MAX_SIZE = 256 * 1024 * 1024


def _cmd_ui(args: argparse.Namespace) -> int:
    import uvicorn

    from dusk.ui.app import create_app

    url = f"http://{args.host}:{args.port}"
    print(f"Starting Dusk web UI at {url}")
    if sys.platform == "darwin" and not is_installed():
        print("Tip: run `dusk app` to install the desktop app.")
    if args.open:
        webbrowser.open(url)
    uvicorn.run(
        create_app(), host=args.host, port=args.port, log_level="warning", ws_max_size=WS_MAX_SIZE
    )
    return 0


def _parse_kv_pairs(values: list[str], flag_name: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for value in values:
        key, sep, val = value.partition("=")
        if not sep or not key.strip() or not val.strip():
            raise DuskError(f"{flag_name} must be KEY=VALUE, got {value!r}")
        out[key.strip()] = val.strip()
    return out


def _print_runtime_status(st: dict[str, object]) -> None:
    print(f"Runtime status for {st['project']} ({st['manifest_path']})")
    if not st["configured"]:
        print(f"  No {MANIFEST_REL_PATH} found yet. Ask your agent or create one to configure services.")
        return
    if st["errors"]:
        print("  Manifest errors:")
        for err in st["errors"]:  # type: ignore[union-attr]
            print(f"    - {err}")
    infra = st["infra"]  # type: ignore[assignment]
    if infra:
        print("\n  Infra:")
        for row in infra:  # type: ignore[union-attr]
            port_s = f":{row['port']}" if row.get("port") else "-"
            print(f"    {row['name']:<16} {row['state']:<10} {port_s}")
    services = st["services"]  # type: ignore[assignment]
    if services:
        print("\n  Services:")
        for row in services:  # type: ignore[union-attr]
            port_s = f":{row['port']}" if row.get("port") else "-"
            pid_s = f"pid {row['pid']}" if row.get("pid") else "-"
            wt_s = ""
            if row.get("worktree_name"):
                branch = row.get("branch") or "?"
                dirty = row.get("uncommitted") or 0
                wt_s = f"{row['worktree_name']} ({branch}, {dirty} dirty)"
            print(f"    {row['name']:<16} {row['state']:<10} {port_s:<8} {pid_s:<11} {wt_s}")
            if row.get("external"):
                print(f"      {row['external']['reason']}")
    envs = st["shared_envs"]  # type: ignore[assignment]
    if envs:
        print("\n  Shared Envs:")
        for env_row in envs:  # type: ignore[union-attr]
            mark = "ready" if env_row["exists"] else "MISSING"
            print(f"    {env_row['name']:<20} {mark:<18} {env_row['path']}")
    for warn in st["warnings"]:  # type: ignore[union-attr]
        print(f"\n  WARN: {warn}")


def _reason_suffix(row: dict[str, object]) -> str:
    reason = str(row.get("reason") or "").removeprefix(f"{row['name']} ")
    return " — " + reason.replace("\n", "\n        ") if reason else ""


def _ask_to_replace(
    entry: ProjectEntry,
    services: list[str] | None,
    *,
    replace_all: bool,
    before_restart: bool = False,
    include_group: bool = False,
    include_deps: bool = False,
) -> tuple[dict[str, list[dict[str, object]]], bool]:
    """Ask about processes Dusk did not start that are in the way of these services.

    Returns the processes the user agreed to stop, per service, and whether a required service is
    blocked by one nobody could be asked about.
    """
    agreed: dict[str, list[dict[str, object]]] = {}
    unanswered = False
    rows = runtime_externals(
        entry, services, before_restart=before_restart, include_group=include_group, include_deps=include_deps
    )
    for row in rows:
        name = row["service"]
        if not row["stoppable"]:
            unanswered = unanswered or not row["optional"]
        elif replace_all:
            agreed[name] = row["processes"]
        elif sys.stdin.isatty():
            if row["port"]:
                print(f"Port {row['port']} is needed by {name}, but Dusk didn't start what is using it:")
            else:
                print(f"{name} is already running, but Dusk didn't start it:")
            for proc in row["processes"]:
                print(f"  pid {proc['pid']}  {proc['command']}")
            try:
                answer = input(f"Stop it and start {name}? [y/N] ")
            except EOFError:
                answer = ""
            if answer.strip().lower() in ("y", "yes"):
                agreed[name] = row["processes"]
        else:
            unanswered = unanswered or not row["optional"]
            print(f"{name}: pass --replace-external to stop the process in its way", file=sys.stderr)
    return agreed, unanswered


def _cmd_run(args: argparse.Namespace) -> int:
    entry = _resolve_project_entry(args.project)
    sub = args.run_cmd

    if sub == "status":
        st = runtime_status(entry)
        if args.format == "json":
            print(json.dumps(st, indent=2))
        else:
            _print_runtime_status(st)
        return 0

    if sub == "validate":
        manifest = load_manifest(entry.vault_path)
        if manifest is None:
            print(f"No {MANIFEST_REL_PATH} found in {entry.vault_path}", file=sys.stderr)
            return 1
        errors = validate_manifest(entry, manifest)
        if errors:
            for err in errors:
                print(f"error: {err}", file=sys.stderr)
            return 1
        print(
            f"Valid manifest: {manifest.path} "
            f"({len(manifest.infra)} infra, {len(manifest.services)} services, "
            f"{len(manifest.shared_envs)} shared envs)"
        )
        return 0

    if sub == "up":
        overrides = _parse_kv_pairs(args.worktree, "--worktree")
        if args.no_deps and not args.service:
            raise DuskError("--no-deps only makes sense with --service")
        with_deps = not args.no_deps
        replace, unanswered = _ask_to_replace(
            entry, args.service or None, replace_all=args.replace_external, include_deps=with_deps
        )
        res = runtime_up(
            entry,
            services=args.service or None,
            worktree_overrides=overrides or None,
            start_infra=not args.no_infra,
            with_deps=with_deps,
            replace=replace,
        )
        for row in res["infra"]:
            print(f"[infra] {row['name']}: {row['action']}{_reason_suffix(row)}")
        for row in res["services"]:
            running = row["action"] in ("started", "already_running")
            extra = f" (pid {row['pid']})" if running and row.get("pid") else ""
            reason = _reason_suffix(row)
            print(f"[svc]   {row['name']}: {row['action']}{extra}{reason}")
        for warn in res["warnings"]:
            print(f"WARN: {warn}", file=sys.stderr)
        return 1 if unanswered or not res["ok"] else 0

    if sub == "down":
        res = runtime_down(entry, include_infra=args.infra)
        for row in res["services"]:
            print(f"[svc]   {row['name']}: {row['action']}")
            if row["action"] != "stopped":
                for note in row["notes"]:
                    print(f"          {note}")
        for row in res["infra"]:
            print(f"[infra] {row['name']}: {row['action']}")
            for note in row.get("notes", []):
                print(f"          {note}")
        return 0 if res["ok"] else 1

    if sub == "switch":
        replace, _ = _ask_to_replace(
            entry,
            [args.service],
            replace_all=args.replace_external,
            before_restart=True,
            include_group=args.group,
        )
        res = runtime_switch(
            entry,
            args.service,
            args.worktree,
            include_group=args.group,
            replace=replace,
        )
        print(f"Switched to worktree: {res['worktree']}")
        for row in res["switched"]:
            print(f"  - {row['name']}: {row['action']} (pid {row.get('pid')}){_reason_suffix(row)}")
        for warn in res["status"]["warnings"]:
            print(f"WARN: {warn}", file=sys.stderr)
        return 0

    if sub == "restart":
        replace, _ = _ask_to_replace(
            entry, [args.service], replace_all=args.replace_external, before_restart=True
        )
        res = runtime_restart(entry, args.service, replace=replace)
        st = res["start"]
        print(f"Restarted {args.service}: {st['action']} (pid {st.get('pid')}){_reason_suffix(st)}")
        return 0

    if sub == "stop":
        res = runtime_stop(entry, args.service)
        print(f"Stopped {args.service}")
        for note in res["stop"].get("notes", []):
            print(f"  - {note}")
        return 0

    if sub == "logs":
        svc = args.service or "infra"
        data = read_service_logs(entry, svc, lines=args.lines, search=args.search)
        if not data["exists"]:
            print(f"No log file yet at {data['path']}")
            if not args.follow:
                return 0
        elif data["text"]:
            print(data["text"])
        if args.follow:
            log_path = service_log_path(entry.slug, svc)
            pos = log_path.stat().st_size if log_path.is_file() else 0
            try:
                while True:
                    if log_path.is_file():
                        size = log_path.stat().st_size
                        if size < pos:
                            pos = 0
                        if size > pos:
                            with log_path.open("r", encoding="utf-8", errors="replace") as fh:
                                fh.seek(pos)
                                chunk = fh.read()
                                pos = fh.tell()
                            if chunk:
                                sys.stdout.write(chunk)
                                sys.stdout.flush()
                    time.sleep(0.4)
            except KeyboardInterrupt:
                return 0
        return 0

    if sub == "env":
        action = args.env_action
        if action == "init":
            created = init_shared_envs(entry)
            for item in created:
                src = f" (from {item['copied_from']})" if item.get("copied_from") else ""
                print(f"  {item['name']:<20} {item['status']:<10} {item['path']}{src}")
            return 0
        if action == "path":
            if not args.name:
                raise DuskError("pass an env filename: `dusk run env path <name>`")
            print(shared_env_path(entry.slug, args.name))
            return 0
        rows = list_shared_envs(entry)
        if not rows:
            print("No shared env files declared or created yet.")
            return 0
        for row in rows:
            mark = "ready" if row["exists"] else "MISSING"
            print(f"  {row['name']:<20} {mark:<18} {row['path']}")
        return 0

    return 1


def _cmd_app(args: argparse.Namespace) -> int:
    app = install()
    if not args.no_open:
        open_app(app, args.url)
    return 0


def _cmd_upgrade(args: argparse.Namespace) -> int:
    return run_upgrade()


class _VersionAction(argparse.Action):
    """Print the version. Finding the commit can run git, so it only happens when asked for."""

    def __call__(self, parser, namespace, values, option_string=None) -> None:
        print(version_text())
        parser.exit()


class _UpgradeAction(argparse.Action):
    """`dusk --upgrade`, the same as `dusk upgrade`."""

    def __call__(self, parser, namespace, values, option_string=None) -> None:
        parser.exit(run_upgrade())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=APP_NAME,
        description="Multi-project documentation vault CLI, MCP server, auditor, and localhost browser.",
    )
    parser.add_argument("--version", action=_VersionAction, nargs=0, help="Show the version and commit")
    parser.add_argument("--upgrade", action=_UpgradeAction, nargs=0, help="Same as `dusk upgrade`")
    sub = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = sub.add_parser("init", help="Create a new project vault or attach an existing one")
    p_init.add_argument("name", nargs="?", help="Project name/slug (defaults to current folder or git repo)")
    p_init.add_argument("--vault-path", help="Custom vault directory (attaches if existing, else creates)")
    p_init.add_argument("--source", action="append", default=[], metavar="NAME=PATH", help="Register a source repository")
    p_init.add_argument("--area", action="append", default=[], help="Initial systems/<area> folder(s)")
    p_init.add_argument("--no-git", action="store_true", help="Do not run git init on a new vault")
    p_init.add_argument("--no-auto-source", action="store_true", help="Do not auto-register cwd git repo")
    p_init.set_defaults(func=_cmd_init)

    # projects
    p_proj = sub.add_parser("projects", help="Manage registered project vaults")
    psub = p_proj.add_subparsers(dest="projects_cmd", required=True)

    p_plist = psub.add_parser("list", help="List all registered projects")
    p_plist.add_argument("--format", choices=("text", "json"), default="text")
    p_plist.set_defaults(func=_cmd_projects)

    p_pinfo = psub.add_parser("info", help="Show details for one project")
    p_pinfo.add_argument("project")
    p_pinfo.set_defaults(func=_cmd_projects)

    p_padd = psub.add_parser("add-source", help="Register a source repo checkout on a project")
    p_padd.add_argument("project")
    p_padd.add_argument("source", metavar="NAME=PATH")
    p_padd.add_argument("--branch", default="main", help="Branch to track for shared docs (default: main)")
    p_padd.add_argument("--remote", default="origin", help="Git remote name (default: origin)")
    p_padd.set_defaults(func=_cmd_projects)

    p_pbr = psub.add_parser("set-branch", help="Set the tracked branch for a registered source repo")
    p_pbr.add_argument("project")
    p_pbr.add_argument("name", help="Source repository slug")
    p_pbr.add_argument("branch", help="Branch name (e.g. main, develop)")
    p_pbr.add_argument("--remote", help="Optional git remote name (default: keep existing)")
    p_pbr.set_defaults(func=_cmd_projects)

    p_prm = psub.add_parser("remove-source", help="Unregister a source repo from a project")
    p_prm.add_argument("project")
    p_prm.add_argument("name")
    p_prm.set_defaults(func=_cmd_projects)

    p_parea = psub.add_parser("add-area", help="Add a systems/<area> folder to a project vault")
    p_parea.add_argument("project")
    p_parea.add_argument("area")
    p_parea.set_defaults(func=_cmd_projects)

    p_pdel = psub.add_parser("remove", help="Unregister a project from Dusk")
    p_pdel.add_argument("project")
    p_pdel.add_argument("--delete-files", action="store_true", help="Also delete the vault directory on disk")
    p_pdel.set_defaults(func=_cmd_projects)

    # mcp
    p_mcp = sub.add_parser("mcp", help="Run the MCP server, or manage a project's own MCP servers")
    p_mcp.add_argument("--project", help="Optional initial active project slug")
    mcp_sub = p_mcp.add_subparsers(dest="mcp_cmd")
    p_mcp_cfg = mcp_sub.add_parser("config", help="Print user-level MCP registration commands/JSON")
    p_mcp_cfg.set_defaults(func=_cmd_mcp)
    p_mcp.set_defaults(func=_cmd_mcp)

    def mcp_command(name: str, help: str) -> argparse.ArgumentParser:
        command = mcp_sub.add_parser(name, help=help)
        # SUPPRESS keeps the value of `dusk mcp --project X list`, which a default would replace
        command.add_argument(
            "-p", "--project", default=argparse.SUPPRESS, help="Project slug (defaults to cwd project)"
        )
        command.set_defaults(func=_cmd_mcp_servers)
        return command

    p_ml = mcp_command("list", "Show the project's own MCP servers and whether agents get their tools")
    p_ml.add_argument("--format", choices=("text", "json"), default="text")

    p_ma = mcp_command("add", "Add an MCP server to the project's _meta/mcp.yaml")
    p_ma.add_argument("name", help="Short name; its tools become <name>__<tool>")
    p_ma.add_argument("--url", default="", help="Address of a server to connect to")
    p_ma.add_argument(
        "--header", action="append", default=[], metavar="'NAME: VALUE'",
        help="Header to send with --url. Write secrets as ${NAME}, in single quotes",
    )
    p_ma.add_argument(
        "--command", dest="server_command", default="", help="Command that starts a server, in quotes"
    )
    p_ma.add_argument(
        "--env", action="append", default=[], metavar="NAME=VALUE",
        help="Variable to set for --command. Write secrets as ${NAME}, in single quotes",
    )
    p_ma.add_argument("--hide", action="append", default=[], metavar="TOOL", help="Tool agents must not get")

    p_mp = mcp_command("approve", "Connect to a server and let agents in the project use its tools")
    p_mp.add_argument("name")
    p_mp.add_argument("-y", "--yes", action="store_true", help="Do not ask for confirmation")

    p_mli = mcp_command("login", "Log in to a server again, in the browser. The first login is part of approve")
    p_mli.add_argument("name")
    p_mli.add_argument("--scope", default="", help="Extra permissions to ask for, separated by spaces")

    p_mlo = mcp_command("logout", "Delete the login of a server. Its tools are off until you approve it again")
    p_mlo.add_argument("name")

    p_mk = mcp_command("check", "Connect to approved servers and update their saved tool lists")
    p_mk.add_argument("name", nargs="?", help="Only this server")

    p_mr = mcp_command("remove", "Remove a server from the project's _meta/mcp.yaml")
    p_mr.add_argument("name")

    p_ms = mcp_command("secret", "Save the value of a ${NAME} used in _meta/mcp.yaml, on this computer only")
    p_ms.add_argument("name")
    p_ms.add_argument("--remove", action="store_true", help="Delete the saved value")

    # audit
    p_audit = sub.add_parser("audit", help="Run deterministic graph and source drift checks")
    p_audit.add_argument("project", nargs="?", help="Registered project slug (optional if inside a registered repo)")
    p_audit.add_argument("--docs-root", help="Standalone vault path (bypasses registry)")
    p_audit.add_argument("--source", action="append", default=[], metavar="NAME=PATH")
    p_audit.add_argument("--only-source", action="append", default=[])
    p_audit.add_argument("--graph-only", action="store_true")
    p_audit.add_argument("--full", action="store_true")
    p_audit.add_argument("--write", action="store_true")
    p_audit.add_argument("--fetch", action="store_true", help="Fetch tracked remote branches before auditing")
    p_audit.add_argument("--format", choices=("markdown", "json"), default="markdown")
    p_audit.set_defaults(func=_cmd_audit)

    # git
    p_git = sub.add_parser("git", help="Configure and inspect the vault's own git repository")
    gsub = p_git.add_subparsers(dest="git_cmd", required=True)

    p_gstat = gsub.add_parser("status", help="Show vault git status, remote, branch, and hook state")
    p_gstat.add_argument("project", nargs="?")
    p_gstat.add_argument("--format", choices=("text", "json"), default="text")
    p_gstat.set_defaults(func=_cmd_git)

    p_gcfg = gsub.add_parser("config", help="Configure vault git remote URL, branch, and author")
    p_gcfg.add_argument("project", nargs="?")
    p_gcfg.add_argument("--remote-url", help="Git remote URL for origin (empty string removes)")
    p_gcfg.add_argument("--branch", help="Vault git branch (e.g. main)")
    p_gcfg.add_argument("--user-name", help="Repo-local git user.name")
    p_gcfg.add_argument("--user-email", help="Repo-local git user.email")
    p_gcfg.set_defaults(func=_cmd_git)

    # pull / push
    p_pull = sub.add_parser("pull", help="Pull shared documentation updates for a project vault")
    p_pull.add_argument("project", nargs="?")
    p_pull.add_argument("--no-rebase", action="store_true", help="Use fast-forward merge instead of rebase")
    p_pull.set_defaults(func=_cmd_pull)

    p_push = sub.add_parser(
        "push", help="Run the mandatory audit gate, commit shared docs, and push the vault"
    )
    p_push.add_argument("project", nargs="?")
    p_push.add_argument("-m", "--message", help="Commit message for pending documentation changes")
    p_push.add_argument("--fetch", action="store_true", help="Fetch source repos before running the audit gate")
    p_push.set_defaults(func=_cmd_push)

    # diagram
    p_diag = sub.add_parser("diagram", help="Manage and render Excalidraw diagram modules")
    dsub = p_diag.add_subparsers(dest="diagram_cmd", required=True)

    p_dl = dsub.add_parser("list", help="List configured drawings and modules")
    p_dl.add_argument("project", nargs="?")
    p_dl.set_defaults(func=_cmd_diagram)

    p_dc = dsub.add_parser("check", help="Find overlaps, arrows through boxes, and text or boxes that stick out")
    p_dc.add_argument("project", nargs="?")
    p_dc.add_argument("name", nargs="?")
    p_dc.add_argument("--modules", nargs="*")
    p_dc.set_defaults(func=_cmd_diagram)

    p_db = dsub.add_parser("build", help="Build .excalidraw.md output files")
    p_db.add_argument("project", nargs="?")
    p_db.add_argument("name", nargs="?")
    p_db.set_defaults(func=_cmd_diagram)

    p_dr = dsub.add_parser("render", help="Render a diagram or frame module to PNG")
    p_dr.add_argument("project")
    p_dr.add_argument("target")
    p_dr.add_argument("--out")
    p_dr.add_argument("--width", type=int, help="Scale the picture down to at most this width")
    p_dr.add_argument("--height", type=int, help="Scale the picture down to at most this height")
    p_dr.set_defaults(func=_cmd_diagram)

    # ui
    # db (state database)
    p_db = sub.add_parser("db", help="Check or upgrade Dusk's state database (<DUSK_HOME>/dusk.db)")
    dsub = p_db.add_subparsers(dest="db_cmd", required=True)
    p_dbs = dsub.add_parser("status", help="Show the database's migration and any pending ones")
    p_dbs.add_argument("--format", choices=("text", "json"), default="text")
    p_dbs.set_defaults(func=_cmd_db)
    p_dbu = dsub.add_parser("upgrade", help="Apply pending migrations now (Dusk also does this on first use)")
    p_dbu.set_defaults(func=_cmd_db)
    p_dbr = dsub.add_parser("revision", help="Developers: write a new migration file")
    p_dbr.add_argument("-m", "--message", required=True, help="What the migration does")
    p_dbr.add_argument("--autogenerate", action="store_true", help="Draft it from model changes")
    p_dbr.set_defaults(func=_cmd_db)

    p_ui = sub.add_parser("ui", help="Launch the localhost read-only documentation browser")
    p_ui.add_argument("--host", default=DEFAULT_UI_HOST)
    p_ui.add_argument("--port", type=int, default=DEFAULT_UI_PORT)
    p_ui.add_argument("--open", action="store_true", help="Open browser automatically")
    p_ui.set_defaults(func=_cmd_ui)

    # app
    p_app = sub.add_parser("app", help="Open the desktop app, installing or updating it first (macOS)")
    p_app.add_argument("--url", help="Show the Dusk running at this local address, in a window of its own")
    p_app.add_argument("--no-open", action="store_true", help="Install or update the app without opening it")
    p_app.set_defaults(func=_cmd_app)

    # upgrade
    p_up = sub.add_parser("upgrade", help="Upgrade Dusk to the latest version")
    p_up.set_defaults(func=_cmd_upgrade)

    # run (local runtime orchestrator)
    p_run = sub.add_parser(
        "run",
        help="Manage local project services, shared envs, logs, and per-service git worktrees",
    )
    rsub = p_run.add_subparsers(dest="run_cmd", required=True)

    p_rstat = rsub.add_parser("status", help="Show infra, services, active worktrees, and shared envs")
    p_rstat.add_argument("-p", "--project", help="Project slug (defaults to cwd project)")
    p_rstat.add_argument("--format", choices=("text", "json"), default="text")
    p_rstat.set_defaults(func=_cmd_run)

    p_rval = rsub.add_parser("validate", help="Validate _meta/runtime.yaml against project sources")
    p_rval.add_argument("-p", "--project")
    p_rval.set_defaults(func=_cmd_run)

    p_rup = rsub.add_parser("up", help="Start infra (if down) and services from _meta/runtime.yaml")
    p_rup.add_argument("-p", "--project")
    p_rup.add_argument("--service", action="append", default=[], help="Start only these services and what they depend on")
    p_rup.add_argument("--no-deps", action="store_true", help="With --service, leave out what it depends on")
    p_rup.add_argument(
        "--worktree",
        action="append",
        default=[],
        metavar="SERVICE_OR_REPO=WORKTREE",
        help="Override worktree for a service or source repo",
    )
    p_rup.add_argument("--no-infra", action="store_true", help="Skip starting infra entries")
    p_rup.set_defaults(func=_cmd_run)

    p_rdown = rsub.add_parser("down", help="Stop all managed services (and infra with --infra)")
    p_rdown.add_argument("-p", "--project")
    p_rdown.add_argument("--infra", action="store_true", help="Also stop infra entries")
    p_rdown.set_defaults(func=_cmd_run)

    p_rsw = rsub.add_parser("switch", help="Switch a service to a different git worktree and restart it")
    p_rsw.add_argument("service", help="Service name from _meta/runtime.yaml")
    p_rsw.add_argument("worktree", nargs="?", help="Branch name, worktree folder, or path (default: root)")
    p_rsw.add_argument("-p", "--project")
    p_rsw.add_argument("--group", action="store_true", help="Also switch sibling services in the same switch_group")
    p_rsw.set_defaults(func=_cmd_run)

    p_rrst = rsub.add_parser("restart", help="Restart one service on its current worktree")
    p_rrst.add_argument("service")
    p_rrst.add_argument("-p", "--project")
    p_rrst.set_defaults(func=_cmd_run)

    p_rstp = rsub.add_parser("stop", help="Stop one service")
    p_rstp.add_argument("service")
    p_rstp.add_argument("-p", "--project")
    p_rstp.set_defaults(func=_cmd_run)

    p_rlog = rsub.add_parser("logs", help="View or follow logs for a service (or 'infra')")
    p_rlog.add_argument("service", nargs="?", default="infra")
    p_rlog.add_argument("-p", "--project")
    p_rlog.add_argument("-n", "--lines", type=int, default=100)
    p_rlog.add_argument("--search", help="Filter log lines containing substring")
    p_rlog.add_argument("-f", "--follow", action="store_true", help="Follow new log output")
    p_rlog.set_defaults(func=_cmd_run)

    p_renv = rsub.add_parser("env", help="Manage local shared .env files under ~/.dusk/runtime/<project>/env/")
    p_renv.add_argument("env_action", choices=("list", "init", "path"), nargs="?", default="list")
    p_renv.add_argument("name", nargs="?", help="Shared env filename (for 'path')")
    p_renv.add_argument("-p", "--project")
    p_renv.set_defaults(func=_cmd_run)

    for parser_with_flag in (p_rup, p_rsw, p_rrst):
        parser_with_flag.add_argument(
            "--replace-external",
            action="store_true",
            help="Stop processes Dusk did not start if they are in the way, without asking",
        )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        return int(args.func(args))
    except DuskError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

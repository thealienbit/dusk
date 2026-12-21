"""Unified CLI entrypoint for Dusk."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import webbrowser
from pathlib import Path

from dusk.constants import APP_NAME, DEFAULT_UI_HOST, DEFAULT_UI_PORT, __version__
from dusk.core.audit import audit as run_audit
from dusk.core.git_sync import configure_vault_git, pull_vault, push_vault, vault_git_status
from dusk.core.vault import SourceSpec, VaultError
from dusk.excalidraw.runner import (
    build_diagrams,
    check_diagrams,
    discover_diagrams,
    render_diagram,
)
from dusk.registry import ProjectEntry, Registry
from dusk.scaffold import add_area, init_project


def _parse_sources(values: list[str]) -> dict[str, Path]:
    sources: dict[str, Path] = {}
    for value in values:
        name, sep, raw_path = value.partition("=")
        if not sep or not name.strip() or not raw_path.strip():
            raise VaultError(f"--source must be NAME=PATH, got {value!r}")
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
    build_server(session).run()
    return 0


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
        raise VaultError("specify a project slug or run inside a registered project directory")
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


def _cmd_ui(args: argparse.Namespace) -> int:
    import uvicorn

    from dusk.ui.app import create_app

    url = f"http://{args.host}:{args.port}"
    print(f"Starting Dusk web UI at {url}")
    if args.open:
        webbrowser.open(url)
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="warning")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=APP_NAME,
        description="Multi-project documentation vault CLI, MCP server, auditor, and localhost browser.",
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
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
    p_mcp = sub.add_parser("mcp", help="Run the user-level multi-project MCP stdio server")
    p_mcp.add_argument("--project", help="Optional initial active project slug")
    mcp_sub = p_mcp.add_subparsers(dest="mcp_cmd")
    p_mcp_cfg = mcp_sub.add_parser("config", help="Print user-level MCP registration commands/JSON")
    p_mcp_cfg.set_defaults(func=_cmd_mcp)
    p_mcp.set_defaults(func=_cmd_mcp)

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

    p_dc = dsub.add_parser("check", help="Validate diagram layout for overlaps and frame bounds")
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
    p_dr.add_argument("--width", type=int, default=2400)
    p_dr.add_argument("--height", type=int, default=1600)
    p_dr.set_defaults(func=_cmd_diagram)

    # ui
    p_ui = sub.add_parser("ui", help="Launch the localhost read-only documentation browser")
    p_ui.add_argument("--host", default=DEFAULT_UI_HOST)
    p_ui.add_argument("--port", type=int, default=DEFAULT_UI_PORT)
    p_ui.add_argument("--open", action="store_true", help="Open browser automatically")
    p_ui.set_defaults(func=_cmd_ui)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except VaultError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

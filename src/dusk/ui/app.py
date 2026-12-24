"""FastAPI read-only backend and static SPA server for Dusk."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import shutil
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from dusk.common.errors import DuskError
from dusk.common.text import slugify
from dusk.common.worktrees import create_repo_worktree, discover_local_git_repos, list_repo_branches
from dusk.constants import APP_NAME, __version__, get_home
from dusk.excalidraw.reader import load_excalidraw_scene, write_excalidraw_scene
from dusk.registry import ProjectEntry, Registry, SourceSpec
from dusk.runtime import (
    StaleFileError,
    active_runtime_worktrees,
    init_shared_envs,
    read_manifest_text,
    read_service_logs,
    read_shared_env_text,
    runtime_down,
    runtime_externals,
    runtime_restart,
    runtime_status as get_runtime_status,
    runtime_stop,
    runtime_switch,
    runtime_up,
    service_log_path,
    write_manifest_text,
    write_shared_env_text,
)
from dusk.scaffold import add_area, init_project
from dusk.settings import (
    detect_neovim,
    detect_vscode,
    load_appearance,
    load_settings,
    save_appearance,
    save_settings,
)
from dusk.ui.background_agents import background_agents_router
from dusk.ui.guard import Guard
from dusk.ui.mcp import mcp_router
from dusk.ui.source_code import (
    list_folder_files,
    list_repo_dir,
    list_repo_worktrees,
    read_repo_diff,
    read_repo_file,
    repo_file_line_changes,
    repo_git_changes,
    repo_revision,
    resolve_worktree_spec,
    search_repo_files,
)
from dusk.ui.terminal import (
    TerminalManager,
    delete_agent_session_record,
    detect_terminal_presets,
    rename_agent_session_record,
    vault_revision,
)
from dusk.ui.state.code import load_code_state, save_code_state
from dusk.ui.state.diagrams import load_diagrams_state, save_diagrams_state
from dusk.ui.state.docs import load_docs_state, save_docs_state
from dusk.ui.state.layout import load_layout, save_layout
from dusk.ui.state.project import load_project_state, save_project_state
from dusk.ui.state.runtime_view import load_runtime_view, save_runtime_view
from dusk.ui.vscode import (
    URL_PREFIX as VSCODE_PREFIX,
    VSCodeServer,
    WindowGone,
    WindowLoading,
    require_vscode_chosen,
    stop_leftover_servers,
)
from dusk.vault.audit import audit as run_audit
from dusk.vault.git_sync import configure_vault_git, pull_vault, push_vault, vault_git_status
from dusk.vault.parser import IGNORED_PARTS, LinkIndex, load_pages
from dusk.vault.vault import parse_text, split_text


STATIC_DIR = Path(__file__).resolve().parent / "static"


def _pick_local_folder(prompt: str = "Select repository folder") -> str | None:
    """Open a native OS directory picker on the local machine; returns path or None if cancelled."""
    if sys.platform == "darwin":
        script = f'POSIX path of (choose folder with prompt "{prompt.replace(chr(34), "")}")'
        proc = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            chosen = proc.stdout.strip().rstrip("/")
            return chosen or "/"
        # User clicked Cancel (-128)
        if "-128" in proc.stderr or "User canceled" in proc.stderr:
            return None
        raise RuntimeError(proc.stderr.strip() or "Failed to open folder picker")

    if sys.platform.startswith("linux"):
        if shutil.which("zenity"):
            proc = subprocess.run(
                ["zenity", "--file-selection", "--directory", f"--title={prompt}"],
                capture_output=True,
                text=True,
                check=False,
            )
            return proc.stdout.strip() or None if proc.returncode == 0 else None
        if shutil.which("kdialog"):
            proc = subprocess.run(
                ["kdialog", "--getexistingdirectory", str(Path.home())],
                capture_output=True,
                text=True,
                check=False,
            )
            return proc.stdout.strip() or None if proc.returncode == 0 else None

    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        chosen = filedialog.askdirectory(title=prompt)
        root.destroy()
        return chosen or None
    except Exception as error:
        raise RuntimeError(f"Native folder picker unavailable: {error}") from error


def _project_or_404(registry: Registry, slug: str) -> ProjectEntry:
    try:
        entry = registry.get(slug)
        if not entry.vault_path.is_dir():
            raise HTTPException(status_code=404, detail=f"Vault folder missing for {slug}")
        return entry
    except DuskError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


def _agreed_replacements(payload: Any) -> dict[str, list[dict[str, Any]]]:
    """The `replace` field of a runtime request: processes the user agreed to stop, per service."""
    replace = payload.get("replace") if isinstance(payload, dict) else None
    try:
        return {
            str(name): [{"pid": int(row["pid"]), "started": float(row["started"])} for row in rows]
            for name, rows in (replace or {}).items()
        }
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise HTTPException(status_code=422, detail="replace must map services to pid and started") from error


def _source_or_404(entry: ProjectEntry, repo_name: str) -> SourceSpec:
    spec = entry.source_configs.get(repo_name)
    if spec is None:
        raise HTTPException(
            status_code=404,
            detail=f"Source repository '{repo_name}' is not linked to project '{entry.slug}'",
        )
    if not spec.path.is_dir():
        raise HTTPException(
            status_code=404,
            detail=f"Source repository directory missing on disk: {spec.path}",
        )
    return spec


def _build_tree(vault_root: Path) -> list[dict[str, Any]]:
    """Build a nested folder/file tree excluding hidden system dirs."""
    zone_order = ["systems", "reference", "decisions", "work", "archive", "Excalidraw", "_meta"]

    def walk(directory: Path) -> list[dict[str, Any]]:
        dirs: list[dict[str, Any]] = []
        files: list[dict[str, Any]] = []
        for entry in sorted(directory.iterdir(), key=lambda p: p.name.lower()):
            if entry.name.startswith(".") or entry.name in IGNORED_PARTS or entry.name == "__pycache__":
                continue
            rel = entry.relative_to(vault_root).as_posix()
            if entry.is_dir():
                children = walk(entry)
                dirs.append(
                    {
                        "name": entry.name,
                        "path": rel,
                        "kind": "folder",
                        "children": children,
                    }
                )
            elif entry.suffix == ".md" or entry.suffix == ".excalidraw":
                is_excalidraw = entry.name.endswith(".excalidraw.md") or entry.suffix == ".excalidraw"
                meta: dict[str, Any] = {}
                if entry.suffix == ".md" and not is_excalidraw:
                    try:
                        meta, _ = parse_text(entry.read_text(encoding="utf-8"))
                    except OSError:
                        meta = {}
                files.append(
                    {
                        "name": entry.name,
                        "path": rel,
                        "kind": "excalidraw" if is_excalidraw else "page",
                        "type": "excalidraw" if is_excalidraw else meta.get("type"),
                        "status": meta.get("status"),
                        "updated": meta.get("updated"),
                    }
                )
        return dirs + files

    top = walk(vault_root)

    def sort_key(node: dict[str, Any]) -> tuple[int, int, str]:
        if node["kind"] == "folder":
            idx = zone_order.index(node["name"]) if node["name"] in zone_order else len(zone_order)
            return (0, idx, node["name"].lower())
        return (1, 0 if node["name"] == "Home.md" else 1, node["name"].lower())

    top.sort(key=sort_key)
    return top


def _summarize_project(entry: ProjectEntry) -> dict[str, Any]:
    base = entry.public_dict()
    if not entry.vault_path.is_dir():
        return {**base, "stats": None}

    vault = entry.open_vault()
    pages = load_pages(entry.vault_path)
    index = LinkIndex(pages)
    today = dt.date.today()

    zone_counts: dict[str, int] = {}
    active_epics = 0
    active_tasks = 0
    stale_count = 0
    excalidraw_count = 0
    unresolved_count = 0

    for page in pages:
        if page.relative_path.endswith(".excalidraw.md"):
            excalidraw_count += 1
            continue
        zone = page.relative_path.split("/")[0] if "/" in page.relative_path else "root"
        zone_counts[zone] = zone_counts.get(zone, 0) + 1
        ptype = page.frontmatter.get("type")
        status = page.frontmatter.get("status")
        if ptype == "epic" and status == "active":
            active_epics += 1
        if ptype == "task" and status == "active":
            active_tasks += 1
        if ptype in ("system", "reference"):
            try:
                updated = dt.date.fromisoformat(str(page.frontmatter.get("updated", "")))
                ttl = int(str(page.frontmatter.get("ttl_days", "")))
                if (today - updated).days > ttl:
                    stale_count += 1
            except ValueError:
                pass
        if page.relative_path == "Home.md" or zone in ("systems", "reference"):
            _, unresolved = index.targets(page)
            unresolved_count += len(unresolved)

    try:
        areas = vault.config().get("zones", {}).get("systems", {}).get("areas", [])
    except DuskError:
        areas = []

    return {
        **base,
        "areas": areas,
        "stats": {
            "total_pages": sum(zone_counts.values()),
            "zones": zone_counts,
            "active_epics": active_epics,
            "active_tasks": active_tasks,
            "stale_pages": stale_count,
            "unresolved_links": unresolved_count,
            "excalidraw_count": excalidraw_count,
        },
    }


def create_app(
    registry: Registry | None = None,
    terminal_manager: TerminalManager | None = None,
) -> FastAPI:
    reg = registry or Registry()
    terminals = terminal_manager or TerminalManager()
    vscode = VSCodeServer()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await asyncio.to_thread(stop_leftover_servers)
        try:
            yield
        finally:
            try:
                terminals.close_all()
            finally:
                await vscode.stop()

    app = FastAPI(title=f"{APP_NAME} docs vault", version=__version__, lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
    app.add_middleware(Guard)  # added last, so it runs first

    assets_dir = STATIC_DIR / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"app": APP_NAME, "version": __version__, "ok": True}

    @app.get("/api/terminals/presets")
    def api_terminal_presets() -> dict[str, Any]:
        return {"presets": detect_terminal_presets()}

    @app.get("/api/settings")
    def api_get_settings() -> dict[str, Any]:
        settings = load_settings()
        return {
            "settings": settings,
            "appearance": load_appearance(),
            "neovim": detect_neovim(settings["editor"]["neovim_binary"]),
            "vscode": detect_vscode(str(settings["editor"].get("vscode_binary") or "")),
            "dusk_home": str(get_home()),
            "version": __version__,
        }

    @app.put("/api/settings/appearance")
    def api_put_appearance(payload: Any = Body(...)) -> dict[str, Any]:
        try:
            return {"appearance": save_appearance(payload)}
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.put("/api/settings")
    def api_put_settings(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        try:
            updated = save_settings(payload)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {
            "settings": updated,
            "appearance": load_appearance(),
            "neovim": detect_neovim(updated["editor"]["neovim_binary"]),
            "vscode": detect_vscode(str(updated["editor"].get("vscode_binary") or "")),
            "dusk_home": str(get_home()),
            "version": __version__,
        }

    @app.get("/api/ui-state")
    def api_get_ui_state() -> dict[str, Any]:
        return load_layout()

    @app.put("/api/ui-state/{section}")
    def api_put_ui_state(section: str, payload: Any = Body(...)) -> dict[str, Any]:
        try:
            return save_layout(section, payload)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.post("/api/system/pick-folder")
    def api_pick_folder(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        prompt = "Select folder"
        if isinstance(payload, dict) and payload.get("prompt"):
            prompt = str(payload["prompt"])
        try:
            chosen = _pick_local_folder(prompt)
        except RuntimeError as error:
            raise HTTPException(status_code=500, detail=str(error)) from error
        return {"path": chosen, "cancelled": chosen is None}

    @app.get("/api/system/git-repos")
    async def api_discover_git_repos(refresh: bool = False) -> dict[str, Any]:
        repos = await asyncio.to_thread(discover_local_git_repos, use_cache=not refresh)
        return {"repos": repos}

    @app.get("/api/projects")
    def api_projects() -> dict[str, Any]:
        entries = reg.list_projects()
        return {"projects": [_summarize_project(e) for e in entries]}

    @app.post("/api/projects")
    def api_create_project(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        raw_name = str(payload.get("name") or "").strip()
        raw_vault_path = str(payload.get("vault_path") or "").strip()
        init_git_flag = bool(payload.get("init_git", True))
        raw_areas = payload.get("areas")
        areas = [str(a).strip() for a in raw_areas if str(a).strip()] if isinstance(raw_areas, list) else None

        sources_map: dict[str, Path] = {}
        branch_overrides: list[tuple[str, str, str]] = []
        raw_sources = payload.get("sources") or []
        if not isinstance(raw_sources, list):
            raise HTTPException(status_code=400, detail="sources must be a list")

        for item in raw_sources:
            if not isinstance(item, dict):
                continue
            src_path_raw = str(item.get("path") or "").strip()
            if not src_path_raw:
                continue
            resolved = Path(src_path_raw).expanduser().resolve()
            if not resolved.is_dir():
                raise HTTPException(status_code=400, detail=f"Source folder does not exist: {resolved}")
            src_name_raw = str(item.get("name") or "").strip() or resolved.name
            try:
                src_slug = slugify(src_name_raw)
            except DuskError as error:
                raise HTTPException(status_code=400, detail=str(error)) from error
            sources_map[src_slug] = resolved
            branch = str(item.get("branch") or "main").strip() or "main"
            remote = str(item.get("remote") or "origin").strip() or "origin"
            if branch != "main" or remote != "origin":
                branch_overrides.append((src_slug, branch, remote))

        if not raw_name:
            if sources_map:
                raw_name = next(iter(sources_map.keys()))
            elif raw_vault_path:
                raw_name = Path(raw_vault_path).expanduser().resolve().name
            else:
                raise HTTPException(status_code=400, detail="Project name is required")

        try:
            result = init_project(
                registry=reg,
                name=raw_name,
                vault_path=Path(raw_vault_path).expanduser().resolve() if raw_vault_path else None,
                sources=sources_map or None,
                areas=areas,
                init_git=init_git_flag,
                auto_detect_source=False,
            )
            entry = result.project
            for src_slug, branch, remote in branch_overrides:
                entry = reg.set_source_branch(entry.slug, src_slug, branch, remote=remote)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

        return {
            "project": _summarize_project(entry),
            "attached": result.attached,
            "git_initialized": result.git_initialized,
        }

    @app.get("/api/projects/{slug}")
    def api_project(slug: str) -> dict[str, Any]:
        """Name and linked repositories only; the dashboard adds stats, which read every page."""
        return {"project": _project_or_404(reg, slug).public_dict()}

    # A project's screen state: one GET and PUT per entity (see dusk.ui.state).
    state_entities = {
        "state": (load_project_state, save_project_state),
        "docs-state": (load_docs_state, save_docs_state),
        "code-state": (load_code_state, save_code_state),
        "runtime-view": (load_runtime_view, save_runtime_view),
        "diagrams-state": (load_diagrams_state, save_diagrams_state),
    }

    def _add_state_routes(name: str, load: Any, save: Any) -> None:
        @app.get(f"/api/projects/{{slug}}/{name}", name=f"get_project_{name}")
        def get_state(slug: str) -> dict[str, Any]:
            return load(_project_or_404(reg, slug).slug)

        @app.put(f"/api/projects/{{slug}}/{name}", name=f"put_project_{name}")
        def put_state(slug: str, payload: Any = Body(...)) -> dict[str, Any]:
            entry = _project_or_404(reg, slug)
            try:
                return save(entry.slug, payload)
            except DuskError as error:
                raise HTTPException(status_code=400, detail=str(error)) from error

    for name, (load, save) in state_entities.items():
        _add_state_routes(name, load, save)

    @app.get("/api/projects/{slug}/dashboard")
    def api_dashboard(slug: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        vault = entry.open_vault()
        today = dt.date.today()

        epics = vault.query(
            zone="work",
            page_type="epic",
            fields=["status", "owner", "updated", "parent"],
            sort="-updated",
            limit=100,
        )["rows"]
        tasks = vault.query(
            zone="work",
            page_type="task",
            where=[{"field": "status", "op": "in", "value": ["active", "blocked", "backlog"]}],
            fields=["status", "priority", "kind", "owner", "epic", "updated"],
            sort="priority",
            limit=100,
        )["rows"]

        freshness_raw = vault.query(
            where=[{"field": "type", "op": "in", "value": ["system", "reference"]}],
            fields=["type", "source_repo", "last_validated_commit", "ttl_days", "updated", "critical"],
            sort="updated",
            limit=200,
        )["rows"]
        freshness: list[dict[str, Any]] = []
        for row in freshness_raw:
            age_days = None
            is_stale = False
            try:
                updated = dt.date.fromisoformat(str(row.get("updated", "")))
                age_days = (today - updated).days
                ttl = int(str(row.get("ttl_days", "")))
                is_stale = age_days > ttl
            except ValueError:
                pass
            freshness.append({**row, "age_days": age_days, "is_stale": is_stale})

        decisions = vault.query(
            zone="decisions",
            page_type="decision",
            fields=["status", "source_repo", "created"],
            sort="-created",
            limit=20,
        )["rows"]
        handovers = vault.query(
            zone="work",
            page_type="handover",
            fields=["epic", "created"],
            sort="-created",
            limit=15,
        )["rows"]

        excalidraw_dir = entry.vault_path / "Excalidraw"
        drawings = (
            sorted(p.relative_to(entry.vault_path).as_posix() for p in excalidraw_dir.glob("*.excalidraw.md"))
            if excalidraw_dir.is_dir()
            else []
        )

        return {
            "project": _summarize_project(entry),
            "epics": epics,
            "tasks": tasks,
            "freshness": freshness,
            "decisions": decisions,
            "handovers": handovers,
            "drawings": drawings,
        }

    @app.get("/api/projects/{slug}/tree")
    def api_tree(slug: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        return {"project": entry.slug, "tree": _build_tree(entry.vault_path)}

    @app.get("/api/projects/{slug}/page")
    def api_page(slug: str, path: str = Query(..., min_length=1)) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        vault = entry.open_vault()
        try:
            file_path, relative, text = vault.read_page(path)
        except DuskError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

        is_excalidraw = relative.endswith(".excalidraw.md") or relative.endswith(".excalidraw")
        if is_excalidraw:
            return {
                "path": relative,
                "is_excalidraw": True,
                "frontmatter": parse_text(text)[0],
                "content": "",
                "links": [],
                "backlinks": [],
                "unresolved_links": [],
                "link_map": {},
            }

        data = vault.read(relative)
        pages = load_pages(entry.vault_path)
        current = next((p for p in pages if p.relative_path == relative), None)
        backlinks = vault.links(relative, direction="back", depth=1)
        backlink_paths = sorted({edge["from"] for edge in backlinks["edges"]})

        # Pre-resolve every wikilink target appearing on this page for instant UI navigation.
        link_map: dict[str, str | None] = {}
        if current is not None:
            from dusk.vault.parser import WIKILINK

            link_index = LinkIndex(pages)
            for raw_target in WIKILINK.findall(current.text):
                resolved = link_index.resolve(raw_target, current)
                link_map[raw_target.strip()] = resolved.relative_path if resolved else None

        _, body = split_text(text)
        return {
            **data,
            "content": body,
            "is_excalidraw": False,
            "backlinks": backlink_paths,
            "link_map": link_map,
            "zone": relative.split("/")[0] if "/" in relative else "root",
        }

    @app.get("/api/projects/{slug}/search")
    def api_search(
        slug: str,
        q: str = Query(..., min_length=1),
        zone: str | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        vault = entry.open_vault()
        try:
            return vault.search(q, zone=zone or None, limit=limit)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.get("/api/projects/{slug}/audit")
    def api_audit(
        slug: str,
        graph_only: bool = False,
        full: bool = False,
        fetch: bool = False,
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        findings = run_audit(
            entry.vault_path,
            roots=entry.source_configs,
            graph_only=graph_only,
            write=False,
            full=full,
            fetch=fetch,
        )
        items = [f.to_dict() for f in findings]
        return {
            "project": entry.slug,
            "graph_only": graph_only,
            "clean": len(items) == 0,
            "error_count": sum(1 for f in findings if f.level == "error"),
            "drift_count": sum(1 for f in findings if f.level == "drift"),
            "findings": items,
        }

    @app.get("/api/projects/{slug}/excalidraw")
    def api_excalidraw(slug: str, path: str = Query(..., min_length=1)) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        vault = entry.open_vault()
        try:
            file_path, relative = vault.resolve(path)
            scene = load_excalidraw_scene(file_path)
        except (DuskError, ValueError, OSError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"path": relative, "scene": scene}

    @app.put("/api/projects/{slug}/excalidraw")
    def api_save_excalidraw(
        slug: str,
        payload: dict[str, Any] = Body(...),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        vault = entry.open_vault()
        raw_path = str(payload.get("path") or "").strip()
        scene = payload.get("scene")
        if not raw_path or not isinstance(scene, dict):
            raise HTTPException(status_code=400, detail="body must include path and scene object")
        try:
            file_path, relative = vault.resolve(raw_path, must_exist=False)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        if not relative.startswith("Excalidraw/") or not (
            relative.endswith(".excalidraw.md") or relative.endswith(".excalidraw")
        ):
            raise HTTPException(
                status_code=400,
                detail="drawings may only be saved under Excalidraw/*.excalidraw.md",
            )
        write_excalidraw_scene(file_path, scene)
        return {"path": relative, "saved": True, "element_count": len(scene.get("elements") or [])}

    @app.post("/api/projects/{slug}/excalidraw")
    def api_create_excalidraw(
        slug: str,
        payload: dict[str, Any] = Body(...),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        vault = entry.open_vault()
        title = str(payload.get("name") or payload.get("title") or "").strip()
        if not title:
            raise HTTPException(status_code=400, detail="drawing name is required")
        try:
            name_slug = slugify(title)
            relative = f"Excalidraw/{name_slug}.excalidraw.md"
            file_path, relative = vault.resolve(relative, must_exist=False)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        if file_path.exists():
            raise HTTPException(status_code=409, detail=f"{relative} already exists")
        initial_scene = {
            "type": "excalidraw",
            "version": 2,
            "elements": [],
            "appState": {"viewBackgroundColor": "#ffffff"},
            "files": {},
        }
        write_excalidraw_scene(file_path, initial_scene)
        return {"path": relative, "created": True}

    @app.post("/api/projects/{slug}/sources")
    def api_add_source(
        slug: str,
        payload: dict[str, Any] = Body(...),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        raw_path = str(payload.get("path") or "").strip()
        if not raw_path:
            raise HTTPException(status_code=400, detail="repository path is required")
        resolved = Path(raw_path).expanduser().resolve()
        raw_name = str(payload.get("name") or "").strip() or resolved.name
        branch = str(payload.get("branch") or "main").strip() or "main"
        remote = str(payload.get("remote") or "origin").strip() or "origin"
        try:
            repo_name = slugify(raw_name)
            updated = reg.add_source(entry.slug, repo_name, resolved, branch=branch, remote=remote)
            areas: list[str] | None = None
            if payload.get("add_area"):
                areas = add_area(updated.vault_path, repo_name)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {
            "project": _summarize_project(updated),
            "added": {"name": repo_name, "path": str(resolved), "branch": branch, "remote": remote},
            "areas": areas,
        }

    @app.patch("/api/projects/{slug}/sources/{repo_name}")
    def api_update_source(
        slug: str,
        repo_name: str,
        payload: dict[str, Any] = Body(...),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        branch = str(payload.get("branch") or "").strip()
        remote = payload.get("remote")
        if not branch:
            raise HTTPException(status_code=400, detail="branch is required")
        try:
            updated = reg.set_source_branch(
                entry.slug,
                repo_name,
                branch,
                remote=str(remote).strip() if remote is not None else None,
            )
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": _summarize_project(updated)}

    @app.delete("/api/projects/{slug}/sources/{repo_name}")
    def api_remove_source(slug: str, repo_name: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            updated = reg.remove_source(entry.slug, repo_name)
        except DuskError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return {"project": _summarize_project(updated), "removed": repo_name}

    # --- Read-only Source Code browser & Git Diff viewer ---------------------

    @app.get("/api/projects/{slug}/worktrees")
    def api_project_worktrees(slug: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        runtime_active = active_runtime_worktrees(entry)
        repos: dict[str, list[dict[str, Any]]] = {}
        defaults: dict[str, dict[str, str]] = {}

        for repo_name, spec in entry.source_configs.items():
            wts = list_repo_worktrees(spec.path) if spec.path.is_dir() else []
            rt_path = runtime_active.get(repo_name)
            default_path: str | None = None
            reason = "source_repo"

            if rt_path and any(w["path"] == rt_path for w in wts):
                default_path = rt_path
                reason = "runtime"
            else:
                branch_matches = [w for w in wts if w.get("branch") == spec.branch]
                if branch_matches:
                    main_match = next((w for w in branch_matches if w.get("is_main")), branch_matches[0])
                    default_path = main_match["path"]
                    reason = "tracked_branch"
                elif wts:
                    main_wt = next((w for w in wts if w.get("is_main")), wts[0])
                    default_path = main_wt["path"]
                    reason = "source_repo"

            annotated: list[dict[str, Any]] = []
            for w in wts:
                item = dict(w)
                item["is_runtime_active"] = bool(rt_path and w["path"] == rt_path)
                item["is_default"] = bool(default_path and w["path"] == default_path)
                annotated.append(item)

            repos[repo_name] = annotated
            if default_path:
                defaults[repo_name] = {"path": default_path, "reason": reason}

        return {"project": entry.slug, "repos": repos, "defaults": defaults}

    @app.get("/api/projects/{slug}/sources/{repo_name}/branches")
    def api_source_branches(slug: str, repo_name: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        spec = _source_or_404(entry, repo_name)
        branches = list_repo_branches(spec.path)
        tracked = [spec.branch, f"{spec.remote}/{spec.branch}"]
        known = [*branches["local"], *branches["remote"]]
        default = next((b for b in [*tracked, *known] if b in known), None)
        return {
            "project": entry.slug,
            "repo": repo_name,
            "remote_name": spec.remote,
            "default": default,
            **branches,
        }

    @app.post("/api/projects/{slug}/sources/{repo_name}/worktrees")
    def api_create_worktree(
        slug: str,
        repo_name: str,
        payload: dict[str, Any] = Body(...),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        spec = _source_or_404(entry, repo_name)
        try:
            worktree = create_repo_worktree(
                spec.path,
                str(payload.get("branch") or ""),
                base=str(payload.get("base") or ""),
                folder=str(payload.get("folder") or ""),
                remote=spec.remote,
            )
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, "repo": repo_name, "worktree": worktree}

    @app.get("/api/projects/{slug}/sources/{repo_name}/tree")
    def api_source_tree(
        slug: str,
        repo_name: str,
        dir: str = "",
        include_ignored: bool = False,
        worktree: str | None = None,
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        spec = _source_or_404(entry, repo_name)
        try:
            wt_spec = resolve_worktree_spec(spec, worktree)
            data = list_repo_dir(wt_spec.path, dir, include_ignored=include_ignored)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, "repo": repo_name, "worktree": str(wt_spec.path), **data}

    @app.get("/api/projects/{slug}/sources/{repo_name}/files")
    def api_source_files(
        slug: str,
        repo_name: str,
        q: str = "",
        limit: int = 80,
        worktree: str | None = None,
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        spec = _source_or_404(entry, repo_name)
        try:
            wt_spec = resolve_worktree_spec(spec, worktree)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        items = search_repo_files(wt_spec.path, query=q, limit=max(1, min(limit, 300)))
        return {"project": entry.slug, "repo": repo_name, "worktree": str(wt_spec.path), "files": items}

    @app.get("/api/projects/{slug}/sources/{repo_name}/file")
    def api_source_file(
        slug: str,
        repo_name: str,
        path: str = Query(..., min_length=1),
        worktree: str | None = None,
        base: str = "HEAD",
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        spec = _source_or_404(entry, repo_name)
        try:
            wt_spec = resolve_worktree_spec(spec, worktree)
            data = read_repo_file(wt_spec.path, path)
            line_changes = (
                {"added": [], "modified": [], "deleted": [], "base": base, "base_label": base}
                if data.get("binary")
                else repo_file_line_changes(
                    wt_spec,
                    data["path"],
                    base=base,
                    line_count=int(data.get("line_count") or 0),
                )
            )
        except DuskError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return {
            "project": entry.slug,
            "repo": repo_name,
            "worktree": str(wt_spec.path),
            **data,
            "line_changes": line_changes,
        }

    @app.get("/api/projects/{slug}/sources/{repo_name}/changes")
    def api_source_changes(
        slug: str,
        repo_name: str,
        base: str = "HEAD",
        worktree: str | None = None,
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        spec = _source_or_404(entry, repo_name)
        try:
            wt_spec = resolve_worktree_spec(spec, worktree)
            data = repo_git_changes(wt_spec, base=base)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, "repo": repo_name, "worktree": str(wt_spec.path), **data}

    @app.get("/api/projects/{slug}/sources/{repo_name}/diff")
    def api_source_diff(
        slug: str,
        repo_name: str,
        path: str = Query(..., min_length=1),
        base: str = "HEAD",
        worktree: str | None = None,
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        spec = _source_or_404(entry, repo_name)
        try:
            wt_spec = resolve_worktree_spec(spec, worktree)
            data = read_repo_diff(wt_spec, path, base=base)
        except DuskError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return {"project": entry.slug, "repo": repo_name, "worktree": str(wt_spec.path), **data}

    @app.get("/api/projects/{slug}/sources/{repo_name}/watch")
    async def api_source_watch(
        slug: str,
        repo_name: str,
        request: Request,
        interval: float = 1.0,
        worktree: str | None = None,
    ) -> StreamingResponse:
        entry = _project_or_404(reg, slug)
        spec = _source_or_404(entry, repo_name)
        try:
            wt_spec = resolve_worktree_spec(spec, worktree)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        poll_interval = max(0.3, min(interval, 5.0))

        async def event_stream():
            last_rev = repo_revision(wt_spec.path)
            yield f"event: ready\ndata: {json.dumps({'revision': last_rev})}\n\n"
            heartbeat_ticks = 0
            while True:
                if await request.is_disconnected():
                    break
                await asyncio.sleep(poll_interval)
                current_rev = repo_revision(wt_spec.path)
                if current_rev != last_rev:
                    last_rev = current_rev
                    heartbeat_ticks = 0
                    yield f"event: change\ndata: {json.dumps({'revision': current_rev})}\n\n"
                else:
                    heartbeat_ticks += 1
                    if heartbeat_ticks >= 20:
                        heartbeat_ticks = 0
                        yield ": keepalive\n\n"

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/projects/{slug}/git")
    def api_git_status(slug: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        return {"project": entry.slug, "git": vault_git_status(entry.vault_path)}

    @app.put("/api/projects/{slug}/git")
    def api_git_configure(slug: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            updated = configure_vault_git(
                entry.vault_path,
                remote_url=payload.get("remote_url"),
                branch=payload.get("branch"),
                user_name=payload.get("user_name"),
                user_email=payload.get("user_email"),
            )
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, "git": updated}

    @app.post("/api/projects/{slug}/git/pull")
    def api_git_pull(slug: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            res = pull_vault(entry.vault_path)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, **res, "git": vault_git_status(entry.vault_path)}

    @app.post("/api/projects/{slug}/git/push")
    def api_git_push(slug: str, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        message = payload.get("message") if isinstance(payload, dict) else None
        fetch_sources = bool(payload.get("fetch_sources")) if isinstance(payload, dict) else False
        try:
            res = push_vault(entry, message=message, fetch_sources=fetch_sources)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, **res, "git": vault_git_status(entry.vault_path)}

    # --- Local Runtime orchestrator (CLI + Localhost UI) ---------------------

    @app.get("/api/projects/{slug}/runtime/status")
    def api_runtime_status(slug: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            return get_runtime_status(entry)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.get("/api/projects/{slug}/runtime/externals")
    def api_runtime_externals(
        slug: str,
        service: list[str] = Query(default=[]),
        before_restart: bool = False,
        include_group: bool = False,
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            rows = runtime_externals(
                entry, service or None, before_restart=before_restart, include_group=include_group
            )
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"externals": rows}

    @app.post("/api/projects/{slug}/runtime/up")
    async def api_runtime_up(
        slug: str,
        payload: dict[str, Any] = Body(default={}),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        services = payload.get("services") if isinstance(payload, dict) else None
        overrides = payload.get("worktree_overrides") if isinstance(payload, dict) else None
        start_infra = bool(payload.get("start_infra", True)) if isinstance(payload, dict) else True
        try:
            return await asyncio.to_thread(
                runtime_up,
                entry,
                services=list(services) if services else None,
                worktree_overrides=dict(overrides) if overrides else None,
                start_infra=start_infra,
                replace=_agreed_replacements(payload),
            )
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.post("/api/projects/{slug}/runtime/down")
    async def api_runtime_down(
        slug: str,
        payload: dict[str, Any] = Body(default={}),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        include_infra = bool(payload.get("include_infra", False)) if isinstance(payload, dict) else False
        try:
            return await asyncio.to_thread(runtime_down, entry, include_infra=include_infra)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.post("/api/projects/{slug}/runtime/services/{service_name}/restart")
    async def api_runtime_restart(
        slug: str, service_name: str, payload: dict[str, Any] = Body(default={})
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            return await asyncio.to_thread(
                runtime_restart, entry, service_name, replace=_agreed_replacements(payload)
            )
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.post("/api/projects/{slug}/runtime/services/{service_name}/stop")
    async def api_runtime_stop(slug: str, service_name: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            return await asyncio.to_thread(runtime_stop, entry, service_name)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.post("/api/projects/{slug}/runtime/services/{service_name}/switch")
    async def api_runtime_switch(
        slug: str,
        service_name: str,
        payload: dict[str, Any] = Body(default={}),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        worktree = payload.get("worktree") if isinstance(payload, dict) else None
        include_group = bool(payload.get("include_group", False)) if isinstance(payload, dict) else False
        try:
            return await asyncio.to_thread(
                runtime_switch,
                entry,
                service_name,
                str(worktree) if worktree else None,
                include_group=include_group,
                replace=_agreed_replacements(payload),
            )
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.get("/api/projects/{slug}/runtime/logs/{service_name}")
    def api_runtime_logs(
        slug: str,
        service_name: str,
        lines: int = 200,
        search: str | None = None,
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            return read_service_logs(entry, service_name, lines=lines, search=search)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.get("/api/projects/{slug}/runtime/logs/{service_name}/stream")
    async def api_runtime_logs_stream(
        slug: str,
        service_name: str,
        request: Request,
        lines: int = 200,
    ) -> StreamingResponse:
        entry = _project_or_404(reg, slug)
        try:
            log_file = service_log_path(entry.slug, service_name)
            initial = read_service_logs(entry, service_name, lines=lines)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

        async def event_stream():
            yield f"event: init\ndata: {json.dumps({'lines': initial['lines'], 'path': str(log_file)})}\n\n"
            pos = log_file.stat().st_size if log_file.is_file() else 0
            ticks = 0
            while True:
                if await request.is_disconnected():
                    break
                await asyncio.sleep(0.45)
                if log_file.is_file():
                    size = log_file.stat().st_size
                    if size < pos:
                        pos = 0
                    if size > pos:
                        with log_file.open("r", encoding="utf-8", errors="replace") as fh:
                            fh.seek(pos)
                            chunk = fh.read()
                            pos = fh.tell()
                        if chunk:
                            ticks = 0
                            yield f"event: chunk\ndata: {json.dumps({'lines': chunk.splitlines()})}\n\n"
                            continue
                ticks += 1
                if ticks >= 40:
                    ticks = 0
                    yield ": keepalive\n\n"

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/projects/{slug}/runtime/manifest")
    def api_runtime_manifest_read(slug: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            return read_manifest_text(entry)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.put("/api/projects/{slug}/runtime/manifest")
    def api_runtime_manifest_write(slug: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        content, base_hash = payload.get("content"), payload.get("base_hash")
        if not isinstance(content, str) or not isinstance(base_hash, str):
            raise HTTPException(status_code=422, detail="content and base_hash are required")
        try:
            write_manifest_text(entry, content, base_hash)
        except StaleFileError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"status": get_runtime_status(entry)}

    @app.post("/api/projects/{slug}/runtime/envs/init")
    def api_runtime_envs_init(slug: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            created = init_shared_envs(entry)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, "results": created, "status": get_runtime_status(entry)}

    @app.get("/api/projects/{slug}/runtime/envs/{env_name}")
    def api_runtime_env_read(slug: str, env_name: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            return read_shared_env_text(entry, env_name)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.put("/api/projects/{slug}/runtime/envs/{env_name}")
    def api_runtime_env_write(
        slug: str,
        env_name: str,
        payload: dict[str, Any] = Body(...),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        content = str(payload.get("content") or "")
        base_hash = payload.get("base_hash")
        try:
            res = write_shared_env_text(entry, env_name, content, str(base_hash) if base_hash else None)
        except StaleFileError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {**res, "status": get_runtime_status(entry)}

    # --- Live vault watcher (SSE) --------------------------------------------

    app.include_router(mcp_router(lambda slug: _project_or_404(reg, slug)))
    app.include_router(background_agents_router(lambda slug: _project_or_404(reg, slug), terminals))

    @app.get("/api/projects/{slug}/watch")
    async def api_watch_vault(slug: str, request: Request, interval: float = 1.0) -> StreamingResponse:
        entry = _project_or_404(reg, slug)
        poll_interval = max(0.25, min(interval, 5.0))

        async def event_stream():
            last_rev = vault_revision(entry.vault_path)
            yield f"event: ready\ndata: {json.dumps({'revision': last_rev})}\n\n"
            heartbeat_ticks = 0
            while True:
                if await request.is_disconnected():
                    break
                await asyncio.sleep(poll_interval)
                current_rev = vault_revision(entry.vault_path)
                if current_rev != last_rev:
                    last_rev = current_rev
                    heartbeat_ticks = 0
                    yield f"event: change\ndata: {json.dumps({'revision': current_rev})}\n\n"
                else:
                    heartbeat_ticks += 1
                    if heartbeat_ticks >= 20:
                        heartbeat_ticks = 0
                        yield ": keepalive\n\n"

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # --- Interactive PTY terminals -------------------------------------------

    @app.get("/api/projects/{slug}/terminals")
    def api_list_terminals(slug: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        return {"project": entry.slug, "sessions": terminals.list_sessions(entry.slug)}

    @app.get("/api/projects/{slug}/terminals/history")
    def api_terminal_history(slug: str, cwd: str | None = None) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            records = terminals.list_session_history(entry, cwd=cwd)
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, "sessions": records}

    @app.patch("/api/projects/{slug}/terminals/history/{record_id}")
    def api_rename_terminal_history(
        slug: str,
        record_id: str,
        payload: dict[str, Any] = Body(...),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        new_name = str(payload.get("name") or "").strip()
        updated = rename_agent_session_record(entry.slug, record_id, new_name)
        if updated is None:
            raise HTTPException(status_code=404, detail="Saved session not found")
        for s in terminals._sessions.values():
            if s.project == entry.slug and s.record_id == record_id:
                s.name = new_name
        return {"project": entry.slug, "session": updated}

    @app.delete("/api/projects/{slug}/terminals/history/{record_id}")
    def api_delete_terminal_history(slug: str, record_id: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        if not delete_agent_session_record(entry.slug, record_id):
            raise HTTPException(status_code=404, detail="Saved session not found")
        return {"deleted": True, "id": record_id}

    @app.post("/api/projects/{slug}/terminals")
    async def api_create_terminal(
        slug: str,
        payload: dict[str, Any] = Body(default={}),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        preset_id = str(payload.get("preset") or "agy")
        cwd = payload.get("cwd")
        name = payload.get("name")
        resume_record_id = payload.get("resume_record_id")
        cols = int(payload.get("cols") or 100)
        rows = int(payload.get("rows") or 30)
        try:
            session = terminals.create_session(
                entry,
                preset_id=preset_id,
                cwd=str(cwd) if cwd else None,
                name=str(name) if name is not None else None,
                resume_record_id=str(resume_record_id) if resume_record_id else None,
                cols=cols,
                rows=rows,
            )
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, "session": session.public_dict()}

    @app.patch("/api/projects/{slug}/terminals/{session_id}")
    def api_rename_terminal(
        slug: str,
        session_id: str,
        payload: dict[str, Any] = Body(...),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        new_name = str(payload.get("name") or "").strip()
        session = terminals.rename_session(entry.slug, session_id, new_name)
        if session is None:
            raise HTTPException(status_code=404, detail="Terminal session not found")
        return {"project": entry.slug, "session": session.public_dict()}

    @app.delete("/api/projects/{slug}/terminals/{session_id}")
    def api_delete_terminal(slug: str, session_id: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        if not terminals.close_session(entry.slug, session_id):
            raise HTTPException(status_code=404, detail="Terminal session not found")
        return {"deleted": True, "id": session_id}

    @app.get("/api/projects/{slug}/terminals/{session_id}/files")
    def api_terminal_files(slug: str, session_id: str) -> dict[str, Any]:
        """Every file an agent can be pointed to, relative to its working directory."""
        entry = _project_or_404(reg, slug)
        session = terminals.get(entry.slug, session_id)
        if session is None:
            raise HTTPException(status_code=404, detail="Terminal session not found")
        # The vault's git ignores work/, which is where in-progress docs live
        files, truncated = list_folder_files(
            Path(session.cwd), include_ignored=session.cwd_label == "vault"
        )
        return {"cwd": session.cwd, "files": files, "truncated": truncated}

    @app.post("/api/projects/{slug}/editor/open")
    async def api_open_neovim_editor(
        slug: str,
        payload: dict[str, Any] = Body(...),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        settings = load_settings()
        ed_cfg = settings.get("editor") or {}
        if ed_cfg.get("code_editor") != "neovim" and not ed_cfg.get("neovim_enabled"):
            raise HTTPException(
                status_code=400,
                detail="Embedded Neovim is disabled. Select Neovim in Dusk Settings first.",
            )
        repo_name = str(payload.get("repo") or "").strip()
        if not repo_name:
            raise HTTPException(status_code=400, detail="repo is required")
        spec = _source_or_404(entry, repo_name)
        worktree = payload.get("worktree")
        rel_path = str(payload.get("path") or "").strip()
        cols = int(payload.get("cols") or 120)
        rows = int(payload.get("rows") or 36)
        try:
            wt_spec = resolve_worktree_spec(spec, str(worktree) if worktree else None)
            target_file: Path | None = None
            if rel_path:
                candidate = (wt_spec.path.resolve() / rel_path.lstrip("/")).resolve()
                if not candidate.is_relative_to(wt_spec.path.resolve()):
                    raise DuskError("File path escapes worktree root")
                target_file = candidate
            session, reused = terminals.open_neovim_session(
                entry,
                worktree_path=wt_spec.path,
                file_path=target_file,
                settings=settings,
                cols=cols,
                rows=rows,
            )
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, "session": session.public_dict(), "reused": reused}

    @app.delete("/api/projects/{slug}/editor/{session_id}")
    def api_close_neovim_editor(slug: str, session_id: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        if not terminals.close_session(entry.slug, session_id):
            raise HTTPException(status_code=404, detail="Editor session not found")
        return {"deleted": True, "id": session_id}

    # --- VS Code (code-server, served under Dusk's own address) ---------------

    @app.post("/api/projects/{slug}/vscode/open")
    async def api_open_vscode(slug: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        """Open a file in `window`. Without one, prepare a new window for the page to load.

        409 means the window is still loading, and 404 that it is gone.
        """
        entry = _project_or_404(reg, slug)
        require_vscode_chosen()
        repo_name = str(payload.get("repo") or "").strip()
        if not repo_name:
            raise HTTPException(status_code=400, detail="repo is required")
        spec = _source_or_404(entry, repo_name)
        worktree = payload.get("worktree")
        rel_path = str(payload.get("path") or "").strip()
        window = str(payload.get("window") or "").strip()
        try:
            wt_spec = await asyncio.to_thread(
                resolve_worktree_spec, spec, str(worktree) if worktree else None
            )
            folder = wt_spec.path.resolve()
            file: Path | None = None
            if rel_path:
                file = (folder / rel_path.lstrip("/")).resolve()
                if not file.is_relative_to(folder):
                    raise DuskError("File path escapes worktree root")
                if not file.is_file():
                    raise DuskError(f"File does not exist: {rel_path}")
            if not window:
                window = await vscode.open_window(folder)
            elif file:
                await vscode.open_file(window, folder, file)
        except WindowLoading as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except WindowGone as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"window": window, "folder": str(folder), "file": str(file) if file else None}

    @app.delete(VSCODE_PREFIX + "/windows/{window_id}")
    async def api_close_vscode_window(window_id: str) -> dict[str, Any]:
        if not vscode.close_window(window_id):
            raise HTTPException(status_code=404, detail="VS Code window not found")
        return {"deleted": True, "id": window_id}

    @app.post(VSCODE_PREFIX + "/restart")
    async def api_restart_vscode() -> dict[str, Any]:
        require_vscode_chosen()
        try:
            await vscode.restart()
        except DuskError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"restarted": True}

    @app.api_route(
        VSCODE_PREFIX + "/{path:path}",
        methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        include_in_schema=False,
    )
    async def proxy_vscode(request: Request) -> StreamingResponse:
        return await vscode.proxy_http(request)

    @app.websocket(VSCODE_PREFIX + "/{path:path}")
    async def ws_vscode(websocket: WebSocket) -> None:
        await vscode.proxy_websocket(websocket)

    @app.websocket("/api/projects/{slug}/terminals/{session_id}/ws")
    async def ws_terminal(websocket: WebSocket, slug: str, session_id: str) -> None:
        try:
            entry = reg.get(slug)
        except DuskError:
            await websocket.close(code=1008)
            return

        session = terminals.get(entry.slug, session_id)
        if session is None:
            await websocket.close(code=4404)
            return

        await websocket.accept()
        replay, queue = session.subscribe()

        async def _send_output() -> None:
            try:
                if replay:
                    await websocket.send_bytes(replay)
                while True:
                    chunk = await queue.get()
                    if chunk is None:
                        await websocket.send_text(
                            json.dumps({"type": "exit", "exit_code": session.exit_code})
                        )
                        return
                    await websocket.send_bytes(chunk)
            except (WebSocketDisconnect, RuntimeError):
                return

        sender = asyncio.create_task(_send_output())
        try:
            while True:
                msg = await websocket.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    session.write(msg["bytes"])
                elif msg.get("text") is not None:
                    raw = msg["text"]
                    if raw.startswith("{"):
                        try:
                            ctrl = json.loads(raw)
                            if isinstance(ctrl, dict) and ctrl.get("type") == "resize":
                                session.resize(int(ctrl.get("cols", 100)), int(ctrl.get("rows", 30)))
                                continue
                            if isinstance(ctrl, dict) and ctrl.get("type") == "input":
                                session.write(str(ctrl.get("data", "")).encode("utf-8"))
                                continue
                            if isinstance(ctrl, dict) and ctrl.get("type") == "submit":
                                sent = await session.submit_prompt(str(ctrl.get("text", "")))
                                reply = {"type": "submitted", "id": ctrl.get("id"), "ok": sent}
                                await websocket.send_text(json.dumps(reply))
                                continue
                        except (ValueError, TypeError):
                            pass
                    session.write(raw.encode("utf-8"))
        except WebSocketDisconnect:
            pass
        finally:
            session.unsubscribe(queue)
            sender.cancel()
            try:
                await sender
            except asyncio.CancelledError:
                pass

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> FileResponse:
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (STATIC_DIR / full_path).resolve()
        if candidate.is_file() and candidate.is_relative_to(STATIC_DIR.resolve()):
            return FileResponse(candidate)
        return FileResponse(STATIC_DIR / "index.html")

    return app

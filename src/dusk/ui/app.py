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
from urllib.parse import urlparse

from fastapi import Body, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from dusk.constants import APP_NAME, __version__
from dusk.core.audit import audit as run_audit
from dusk.core.git_sync import configure_vault_git, pull_vault, push_vault, vault_git_status
from dusk.core.parser import IGNORED_PARTS, link_targets, load_pages, resolve_link
from dusk.core.vault import VaultError, parse_text, slugify, split_text
from dusk.excalidraw.reader import load_excalidraw_scene, write_excalidraw_scene
from dusk.registry import ProjectEntry, Registry
from dusk.scaffold import add_area
from dusk.ui.terminal import TerminalManager, detect_terminal_presets, vault_revision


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
    except VaultError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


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
            _, unresolved = link_targets(page, pages)
            unresolved_count += len(unresolved)

    try:
        areas = vault.config().get("zones", {}).get("systems", {}).get("areas", [])
    except VaultError:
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


def _is_local_origin(origin: str | None) -> bool:
    if not origin:
        return True
    try:
        host = (urlparse(origin).hostname or "").lower()
    except Exception:
        return False
    return host in ("localhost", "127.0.0.1", "::1")


def create_app(
    registry: Registry | None = None,
    terminal_manager: TerminalManager | None = None,
) -> FastAPI:
    reg = registry or Registry()
    terminals = terminal_manager or TerminalManager()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            terminals.close_all()

    app = FastAPI(title=f"{APP_NAME} docs vault", version=__version__, lifespan=lifespan)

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

    @app.post("/api/system/pick-folder")
    def api_pick_folder() -> dict[str, Any]:
        try:
            chosen = _pick_local_folder("Select source repository folder")
        except RuntimeError as error:
            raise HTTPException(status_code=500, detail=str(error)) from error
        return {"path": chosen, "cancelled": chosen is None}

    @app.get("/api/projects")
    def api_projects() -> dict[str, Any]:
        entries = reg.list_projects()
        return {"projects": [_summarize_project(e) for e in entries]}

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
        except VaultError as error:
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
            from dusk.core.parser import WIKILINK

            for raw_target in WIKILINK.findall(current.text):
                resolved = resolve_link(raw_target, current, pages)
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
        except VaultError as error:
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
        except (VaultError, ValueError, OSError) as error:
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
        except VaultError as error:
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
        except VaultError as error:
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
        except VaultError as error:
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
        except VaultError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": _summarize_project(updated)}

    @app.delete("/api/projects/{slug}/sources/{repo_name}")
    def api_remove_source(slug: str, repo_name: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            updated = reg.remove_source(entry.slug, repo_name)
        except VaultError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return {"project": _summarize_project(updated), "removed": repo_name}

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
        except VaultError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, "git": updated}

    @app.post("/api/projects/{slug}/git/pull")
    def api_git_pull(slug: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        try:
            res = pull_vault(entry.vault_path)
        except VaultError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, **res, "git": vault_git_status(entry.vault_path)}

    @app.post("/api/projects/{slug}/git/push")
    def api_git_push(slug: str, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        message = payload.get("message") if isinstance(payload, dict) else None
        fetch_sources = bool(payload.get("fetch_sources")) if isinstance(payload, dict) else False
        try:
            res = push_vault(entry, message=message, fetch_sources=fetch_sources)
        except VaultError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, **res, "git": vault_git_status(entry.vault_path)}

    # --- Live vault watcher (SSE) --------------------------------------------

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

    @app.post("/api/projects/{slug}/terminals")
    async def api_create_terminal(
        slug: str,
        payload: dict[str, Any] = Body(default={}),
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        preset_id = str(payload.get("preset") or "agy")
        cwd = payload.get("cwd")
        cols = int(payload.get("cols") or 100)
        rows = int(payload.get("rows") or 30)
        try:
            session = terminals.create_session(
                entry,
                preset_id=preset_id,
                cwd=str(cwd) if cwd else None,
                cols=cols,
                rows=rows,
            )
        except VaultError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"project": entry.slug, "session": session.public_dict()}

    @app.delete("/api/projects/{slug}/terminals/{session_id}")
    def api_delete_terminal(slug: str, session_id: str) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        if not terminals.close_session(entry.slug, session_id):
            raise HTTPException(status_code=404, detail="Terminal session not found")
        return {"deleted": True, "id": session_id}

    @app.websocket("/api/projects/{slug}/terminals/{session_id}/ws")
    async def ws_terminal(websocket: WebSocket, slug: str, session_id: str) -> None:
        if not _is_local_origin(websocket.headers.get("origin")):
            await websocket.close(code=1008)
            return

        try:
            entry = reg.get(slug)
        except VaultError:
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

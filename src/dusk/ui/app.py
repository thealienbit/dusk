"""FastAPI read-only backend and static SPA server for Dusk."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from dusk.constants import APP_NAME, __version__
from dusk.core.audit import audit as run_audit
from dusk.core.parser import IGNORED_PARTS, link_targets, load_pages, resolve_link
from dusk.core.vault import VaultError, parse_text, split_text
from dusk.excalidraw.reader import load_excalidraw_scene
from dusk.registry import ProjectEntry, Registry


STATIC_DIR = Path(__file__).resolve().parent / "static"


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


def create_app(registry: Registry | None = None) -> FastAPI:
    app = FastAPI(title=f"{APP_NAME} docs vault", version=__version__)
    reg = registry or Registry()

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"app": APP_NAME, "version": __version__, "ok": True}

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
    ) -> dict[str, Any]:
        entry = _project_or_404(reg, slug)
        findings = run_audit(
            entry.vault_path,
            roots=entry.sources,
            graph_only=graph_only,
            write=False,
            full=full,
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

    return app

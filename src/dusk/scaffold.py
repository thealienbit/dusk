"""Scaffold a new docs vault or attach an existing one to the Dusk registry."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from dusk.common.errors import DuskError
from dusk.common.files import write_atomic
from dusk.common.git import SourceSpec
from dusk.common.text import slugify
from dusk.common.worktrees import ensure_main_repo_source
from dusk.constants import get_vaults_dir
from dusk.registry import ProjectEntry, Registry
from dusk.vault.git_sync import install_pre_push_hook
from dusk.vault.parser import CONFIG_PATH, load_config


TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


@dataclasses.dataclass
class InitResult:
    project: ProjectEntry
    attached: bool
    created_files: list[str]
    git_initialized: bool = False


def detect_git_root(cwd: Path) -> Path | None:
    result = subprocess.run(
        ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return Path(result.stdout.strip()).resolve()


def build_vault_config(project_slug: str, project_name: str, areas: list[str]) -> dict[str, Any]:
    ordered_areas: list[str] = []
    for area in areas:
        clean = slugify(area)
        if clean not in ordered_areas:
            ordered_areas.append(clean)
    if "cross-cutting" not in ordered_areas:
        ordered_areas.append("cross-cutting")

    return {
        "version": 1,
        "project": {
            "slug": project_slug,
            "name": project_name,
        },
        "description": (
            "Machine-readable vault contract. _meta/SCHEMA.md explains it; "
            ".gitignore mirrors the pushed set; dusk reads and enforces it."
        ),
        "diagrams": {
            "dir": "_meta/diagrams",
            "output_dir": "Excalidraw",
            "manifest": "_meta/diagrams/diagrams.json",
        },
        "root": {
            "files": ["README.md", "Home.md", "AGENTS.md", "CLAUDE.md", ".gitignore"],
            "dirs": ["_meta", ".github", ".git", ".obsidian", "Excalidraw"],
        },
        "zones": {
            "systems": {
                "pushed": True,
                "types": ["system", "index"],
                "path": "systems/{area}/{slug}.md or systems/{area}/{topic}/{slug}.md",
                "areas": ordered_areas,
            },
            "reference": {
                "pushed": True,
                "types": ["reference", "index"],
                "path": "reference/{slug}.md",
            },
            "decisions": {
                "pushed": True,
                "types": ["decision"],
                "path": "decisions/{slug}.md",
                "append_only": True,
            },
            "archive": {
                "pushed": True,
                "types": "*",
                "path": "archive/{epic}/...",
                "frozen": True,
                "naming_exempt": True,
            },
            "work": {
                "pushed": False,
                "special_dirs": {
                    "_inbox": {
                        "types": "*",
                        "purpose": "default location for new notes; triage and keep near-empty",
                    },
                    "_tasks": {
                        "types": ["task"],
                        "purpose": "standalone tasks and bugs that belong to no epic",
                    },
                },
                "epic": {
                    "dir": "work/{epic}",
                    "manifest": "work/{epic}/{epic}.md",
                    "subdirs": {
                        "design": ["spec", "plan"],
                        "tasks": ["task"],
                        "notes": ["note"],
                        "handover": ["handover"],
                    },
                },
            },
        },
        "naming": {
            "rule": "kebab-case, no date in the file name; dates live in created/updated frontmatter",
            "pattern": r"^[a-z0-9]+(-[a-z0-9]+)*\.md$",
            "forbidden_prefix": r"^\d{4}-\d{2}-\d{2}",
            "task_pattern": r"^[a-z0-9]+-[a-z0-9]+(-[a-z0-9]+)*\.md$",
            "task_id": "two-digit order (01, 02) or short epic-local id (h1, h2) before the slug",
        },
        "types": {
            "index": {"required": ["type"]},
            "meta": {"required": ["type"]},
            "system": {
                "template": "system-page.md",
                "required": [
                    "type",
                    "created",
                    "updated",
                    "source_repo",
                    "source_paths",
                    "last_validated_commit",
                    "ttl_days",
                    "audit_assertions",
                ],
            },
            "reference": {
                "template": "reference.md",
                "required": [
                    "type",
                    "created",
                    "updated",
                    "source_repo",
                    "source_paths",
                    "last_validated_commit",
                    "ttl_days",
                    "audit_assertions",
                ],
            },
            "decision": {
                "template": "decision.md",
                "required": ["type", "status", "created", "source_repo", "provenance"],
                "status": ["accepted", "superseded"],
            },
            "epic": {
                "template": "epic.md",
                "required": ["type", "status", "created", "updated", "owner"],
                "status": ["active", "paused", "done"],
            },
            "spec": {
                "template": "spec.md",
                "required": ["type", "kind", "status", "created", "updated", "epic"],
                "status": ["draft", "review", "frozen", "superseded"],
                "kind": ["design", "lld", "direction", "proposal"],
            },
            "plan": {
                "template": "plan.md",
                "required": ["type", "status", "created", "updated", "epic"],
                "status": ["draft", "active", "done", "superseded"],
            },
            "task": {
                "template": "task.md",
                "required": ["type", "kind", "status", "created", "updated"],
                "status": ["backlog", "active", "blocked", "done"],
                "kind": ["feature", "bug", "chore"],
            },
            "note": {
                "template": "note.md",
                "required": ["type", "kind", "created", "updated"],
                "kind": ["finding", "probe", "audit", "test-plan", "discussion", "review", "research"],
            },
            "handover": {
                "template": "handover.md",
                "required": ["type", "created"],
            },
        },
        "optional_fields": {
            "epic": "slug of the owning epic; required on spec and plan, optional on task",
            "parent": "slug of a parent epic, for sub-epics; epic folders are never nested",
            "issue": "external tracker identifier(s), e.g. PROJ-123",
            "verified_at": "<repo>@<sha> the evidence in a note was checked against",
            "session": "agent session id",
            "owner": "person responsible",
            "priority": "high | medium | low",
            "supersedes": "wikilink; set on the newer decision or spec",
            "superseded_by": "wikilink; set on the older decision or spec",
            "critical": "true = hard-fail freshness gate (system, reference)",
            "tags": "free, prefer existing",
        },
        "link_rules": {
            "pushed_zones_may_not_link_into": ["work"],
            "link_style": "[[slug]] when the basename is unique; otherwise [[folder/slug]]",
        },
    }


def _render_template(filename: str, replacements: dict[str, str]) -> str:
    text = (TEMPLATES_DIR / filename).read_text(encoding="utf-8")
    for key, value in replacements.items():
        text = text.replace(f"{{{{{key}}}}}", value)
    return text


def init_project(
    registry: Registry,
    name: str | None = None,
    vault_path: Path | None = None,
    sources: dict[str, Path] | None = None,
    areas: list[str] | None = None,
    cwd: Path | None = None,
    init_git: bool = True,
    auto_detect_source: bool = True,
) -> InitResult:
    """Create a new Dusk-managed vault or attach an existing vault at vault_path."""
    working_dir = (cwd or Path.cwd()).expanduser().resolve()
    git_root = detect_git_root(working_dir) if auto_detect_source else None

    if name:
        project_name = name.strip()
    elif vault_path is not None:
        project_name = vault_path.expanduser().resolve().name
    elif git_root is not None:
        project_name = git_root.name
    else:
        project_name = working_dir.name

    project_slug = slugify(project_name)
    target_vault = (
        vault_path.expanduser().resolve()
        if vault_path is not None
        else (get_vaults_dir() / project_slug).resolve()
    )

    resolved_sources: dict[str, SourceSpec] = {}
    for repo_name, repo_path in (sources or {}).items():
        if isinstance(repo_path, SourceSpec):
            resolved = repo_path.path.expanduser().resolve()
            if not resolved.is_dir():
                raise DuskError(f"source path does not exist: {resolved}")
            ensure_main_repo_source(resolved)
            resolved_sources[repo_name] = SourceSpec(
                path=resolved, branch=repo_path.branch, remote=repo_path.remote
            )
        else:
            resolved = repo_path.expanduser().resolve()
            if not resolved.is_dir():
                raise DuskError(f"source path does not exist: {resolved}")
            ensure_main_repo_source(resolved)
            resolved_sources[repo_name] = SourceSpec(path=resolved, branch="main", remote="origin")

    if not resolved_sources and git_root is not None and git_root != target_vault:
        ensure_main_repo_source(git_root)
        resolved_sources[slugify(git_root.name)] = SourceSpec(
            path=git_root, branch="main", remote="origin"
        )

    existing_config = target_vault / CONFIG_PATH
    if existing_config.exists():
        # Validate config is readable, then attach non-destructively.
        load_config(target_vault)
        entry = ProjectEntry(
            slug=project_slug,
            name=project_name,
            vault_path=target_vault,
            source_configs=resolved_sources,
            created_at=dt.date.today().isoformat(),
        )
        registry.upsert(entry)
        return InitResult(project=entry, attached=True, created_files=[], git_initialized=False)

    today = dt.date.today().isoformat()
    derived_areas = list(areas or [])
    if not derived_areas:
        derived_areas = list(resolved_sources.keys()) or [project_slug]
    config = build_vault_config(project_slug, project_name, derived_areas)
    final_areas = config["zones"]["systems"]["areas"]

    areas_md = "\n".join(f"- `{area}` — `systems/{area}/`" for area in final_areas)
    replacements = {
        "PROJECT_NAME": project_name,
        "PROJECT_SLUG": project_slug,
        "TODAY": today,
        "AREAS_LIST": areas_md,
    }

    target_vault.mkdir(parents=True, exist_ok=True)
    for folder in (
        "_meta/templates",
        "_meta/diagrams",
        "systems",
        "reference",
        "decisions",
        "archive",
        "work/_inbox",
        "work/_tasks",
        "Excalidraw",
    ):
        (target_vault / folder).mkdir(parents=True, exist_ok=True)

    for area in final_areas:
        (target_vault / "systems" / area).mkdir(parents=True, exist_ok=True)

    created_files: list[str] = []

    def emit(rel_path: str, content: str) -> None:
        write_atomic(target_vault / rel_path, content)
        created_files.append(rel_path)

    emit("_meta/vault.json", json.dumps(config, indent=2) + "\n")
    emit("_meta/SCHEMA.md", _render_template("SCHEMA.md", replacements))
    emit("_meta/WRITING.md", _render_template("WRITING.md", replacements))
    emit("_meta/LOCAL_AGENT_WORKFLOW.md", _render_template("LOCAL_AGENT_WORKFLOW.md", replacements))
    emit("_meta/diagrams/diagrams.json", "{\n}\n")
    emit("AGENTS.md", _render_template("AGENTS.md.tmpl", replacements))
    emit("CLAUDE.md", _render_template("CLAUDE.md", replacements))
    emit("Home.md", _render_template("Home.md.tmpl", replacements))
    emit("README.md", _render_template("README.md.tmpl", replacements))
    emit(".gitignore", _render_template("gitignore.tmpl", replacements))
    emit("systems/overview.md", _render_template("systems-overview.md.tmpl", replacements))
    emit("reference/overview.md", _render_template("reference-overview.md.tmpl", replacements))

    pages_dir = TEMPLATES_DIR / "pages"
    for template_file in sorted(pages_dir.glob("*.md")):
        dest = target_vault / "_meta" / "templates" / template_file.name
        shutil.copyfile(template_file, dest)
        created_files.append(f"_meta/templates/{template_file.name}")

    git_initialized = False
    if init_git and not (target_vault / ".git").exists():
        res = subprocess.run(
            ["git", "init", "-q", "-b", "main", str(target_vault)],
            capture_output=True,
            text=True,
            check=False,
        )
        git_initialized = res.returncode == 0
    if (target_vault / ".git").exists():
        install_pre_push_hook(target_vault)

    entry = ProjectEntry(
        slug=project_slug,
        name=project_name,
        vault_path=target_vault,
        source_configs=resolved_sources,
        created_at=today,
    )
    registry.upsert(entry)
    return InitResult(
        project=entry,
        attached=False,
        created_files=created_files,
        git_initialized=git_initialized,
    )


def add_area(vault_root: Path, area: str) -> list[str]:
    """Add a systems area to _meta/vault.json and ensure its folder exists."""
    clean = slugify(area)
    config = load_config(vault_root)
    areas: list[str] = list(config["zones"]["systems"].get("areas", []))
    if clean not in areas:
        if "cross-cutting" in areas:
            idx = areas.index("cross-cutting")
            areas.insert(idx, clean)
        else:
            areas.append(clean)
        config["zones"]["systems"]["areas"] = areas
        write_atomic(vault_root / CONFIG_PATH, json.dumps(config, indent=2) + "\n")
    (vault_root / "systems" / clean).mkdir(parents=True, exist_ok=True)
    return areas

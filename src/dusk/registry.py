"""Central project vault registry stored at <DUSK_HOME>/registry.json."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
from pathlib import Path
from typing import Any

from dusk.common.errors import DuskError
from dusk.common.files import write_atomic
from dusk.common.git import SourceSpec
from dusk.common.text import slugify
from dusk.common.worktrees import detect_linked_worktree, ensure_main_repo_source
from dusk.constants import get_registry_path
from dusk.vault.vault import Vault


class RegistryError(DuskError):
    """Raised on invalid project registry operations."""


@dataclasses.dataclass
class ProjectEntry:
    slug: str
    name: str
    vault_path: Path
    source_configs: dict[str, SourceSpec] = dataclasses.field(default_factory=dict)
    created_at: str = dataclasses.field(default_factory=lambda: dt.date.today().isoformat())

    @property
    def sources(self) -> dict[str, Path]:
        """Backward-compatible map of repo_name -> Path."""
        return {k: spec.path for k, spec in self.source_configs.items()}

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "vault_path": str(self.vault_path),
            "sources": {
                k: {
                    "path": str(spec.path),
                    "branch": spec.branch,
                    "remote": spec.remote,
                }
                for k, spec in sorted(self.source_configs.items())
            },
            "created_at": self.created_at,
        }

    def public_dict(self, active: bool = False) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "name": self.name,
            "vault_path": str(self.vault_path),
            "vault_exists": self.vault_path.is_dir(),
            "sources": {k: str(spec.path) for k, spec in sorted(self.source_configs.items())},
            "source_details": {
                k: {
                    "path": str(spec.path),
                    "branch": spec.branch,
                    "remote": spec.remote,
                }
                for k, spec in sorted(self.source_configs.items())
            },
            "created_at": self.created_at,
            "active": active,
        }

    def open_vault(self) -> Vault:
        if not self.vault_path.is_dir():
            raise RegistryError(f"vault directory for {self.slug!r} does not exist: {self.vault_path}")
        return Vault(self.vault_path, self.source_configs)

    @classmethod
    def from_dict(cls, slug: str, data: dict[str, Any]) -> ProjectEntry:
        raw_sources = data.get("sources") or {}
        configs: dict[str, SourceSpec] = {}
        for k, v in raw_sources.items():
            if isinstance(v, dict):
                configs[k] = SourceSpec(
                    path=Path(v["path"]).expanduser().resolve(),
                    branch=str(v.get("branch") or "main"),
                    remote=str(v.get("remote") or "origin"),
                )
            else:
                configs[k] = SourceSpec(
                    path=Path(str(v)).expanduser().resolve(),
                    branch="main",
                    remote="origin",
                )
        return cls(
            slug=slug,
            name=str(data.get("name") or slug),
            vault_path=Path(data["vault_path"]).expanduser().resolve(),
            source_configs=configs,
            created_at=str(data.get("created_at") or dt.date.today().isoformat()),
        )


class Registry:
    """Manages ~/.dusk/registry.json."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = (path or get_registry_path()).expanduser().resolve()

    def _read_raw(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": 1, "projects": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise RegistryError(f"registry at {self.path} is unreadable: {error}") from error
        if not isinstance(data, dict) or not isinstance(data.get("projects", {}), dict):
            raise RegistryError(f"registry at {self.path} has invalid structure")
        return data

    def _write_raw(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(self.path, json.dumps(data, indent=2, sort_keys=True) + "\n")

    def list_projects(self) -> list[ProjectEntry]:
        raw = self._read_raw()
        return [
            ProjectEntry.from_dict(slug, entry)
            for slug, entry in sorted(raw.get("projects", {}).items())
        ]

    def get(self, slug: str) -> ProjectEntry:
        key = slugify(slug)
        raw = self._read_raw()
        data = raw.get("projects", {}).get(key)
        if data is None:
            available = sorted(raw.get("projects", {}).keys())
            hint = f"available: {', '.join(available)}" if available else "no projects registered yet"
            raise RegistryError(f"project {slug!r} is not registered ({hint})")
        return ProjectEntry.from_dict(key, data)

    def exists(self, slug: str) -> bool:
        key = slugify(slug)
        return key in self._read_raw().get("projects", {})

    def upsert(self, entry: ProjectEntry) -> ProjectEntry:
        raw = self._read_raw()
        raw.setdefault("version", 1)
        raw.setdefault("projects", {})[entry.slug] = entry.to_dict()
        self._write_raw(raw)
        return entry

    def remove(self, slug: str) -> ProjectEntry:
        entry = self.get(slug)
        raw = self._read_raw()
        raw.get("projects", {}).pop(entry.slug, None)
        self._write_raw(raw)
        return entry

    def add_source(
        self,
        slug: str,
        repo_name: str,
        repo_path: Path,
        branch: str = "main",
        remote: str = "origin",
    ) -> ProjectEntry:
        entry = self.get(slug)
        resolved = repo_path.expanduser().resolve()
        if not resolved.is_dir():
            raise RegistryError(f"source path does not exist: {resolved}")
        ensure_main_repo_source(resolved)
        clean_branch = branch.strip() or "main"
        clean_remote = remote.strip() or "origin"
        entry.source_configs[repo_name] = SourceSpec(
            path=resolved, branch=clean_branch, remote=clean_remote
        )
        return self.upsert(entry)

    def set_source_branch(
        self,
        slug: str,
        repo_name: str,
        branch: str,
        remote: str | None = None,
    ) -> ProjectEntry:
        entry = self.get(slug)
        spec = entry.source_configs.get(repo_name)
        if spec is None:
            raise RegistryError(f"source {repo_name!r} is not registered on project {entry.slug!r}")
        clean_branch = branch.strip()
        if not clean_branch:
            raise RegistryError("tracked branch name cannot be empty")
        entry.source_configs[repo_name] = SourceSpec(
            path=spec.path,
            branch=clean_branch,
            remote=(remote.strip() if remote is not None else spec.remote) or "origin",
        )
        return self.upsert(entry)

    def remove_source(self, slug: str, repo_name: str) -> ProjectEntry:
        entry = self.get(slug)
        if repo_name not in entry.source_configs:
            raise RegistryError(f"source {repo_name!r} is not registered on project {entry.slug!r}")
        del entry.source_configs[repo_name]
        return self.upsert(entry)

    def match_path(self, target: Path) -> ProjectEntry | None:
        """Find the project whose vault_path or source checkout (or linked worktree) contains target."""
        resolved = target.expanduser().resolve()
        probes = [resolved]
        main_wt = detect_linked_worktree(resolved) if resolved.is_dir() else detect_linked_worktree(resolved.parent)
        if main_wt is not None and main_wt not in probes:
            probes.append(main_wt)

        best: tuple[int, ProjectEntry] | None = None
        for entry in self.list_projects():
            candidates = [entry.vault_path, *entry.sources.values()]
            for probe in probes:
                for candidate in candidates:
                    try:
                        probe.relative_to(candidate)
                    except ValueError:
                        continue
                    depth = len(candidate.parts)
                    if best is None or depth > best[0]:
                        best = (depth, entry)
        return best[1] if best else None

"""Central project vault registry stored at <DUSK_HOME>/registry.json."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
from pathlib import Path
from typing import Any

from dusk.constants import get_registry_path
from dusk.core.vault import Vault, VaultError, slugify, write_atomic


class RegistryError(VaultError):
    """Raised on invalid project registry operations."""


@dataclasses.dataclass
class ProjectEntry:
    slug: str
    name: str
    vault_path: Path
    sources: dict[str, Path] = dataclasses.field(default_factory=dict)
    created_at: str = dataclasses.field(default_factory=lambda: dt.date.today().isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "vault_path": str(self.vault_path),
            "sources": {k: str(v) for k, v in sorted(self.sources.items())},
            "created_at": self.created_at,
        }

    def public_dict(self, active: bool = False) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "name": self.name,
            "vault_path": str(self.vault_path),
            "vault_exists": self.vault_path.is_dir(),
            "sources": {k: str(v) for k, v in sorted(self.sources.items())},
            "created_at": self.created_at,
            "active": active,
        }

    def open_vault(self) -> Vault:
        if not self.vault_path.is_dir():
            raise RegistryError(f"vault directory for {self.slug!r} does not exist: {self.vault_path}")
        return Vault(self.vault_path, self.sources)

    @classmethod
    def from_dict(cls, slug: str, data: dict[str, Any]) -> ProjectEntry:
        return cls(
            slug=slug,
            name=str(data.get("name") or slug),
            vault_path=Path(data["vault_path"]).expanduser().resolve(),
            sources={
                k: Path(v).expanduser().resolve()
                for k, v in (data.get("sources") or {}).items()
            },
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

    def add_source(self, slug: str, repo_name: str, repo_path: Path) -> ProjectEntry:
        entry = self.get(slug)
        resolved = repo_path.expanduser().resolve()
        if not resolved.is_dir():
            raise RegistryError(f"source path does not exist: {resolved}")
        entry.sources[repo_name] = resolved
        return self.upsert(entry)

    def remove_source(self, slug: str, repo_name: str) -> ProjectEntry:
        entry = self.get(slug)
        if repo_name not in entry.sources:
            raise RegistryError(f"source {repo_name!r} is not registered on project {entry.slug!r}")
        del entry.sources[repo_name]
        return self.upsert(entry)

    def match_path(self, target: Path) -> ProjectEntry | None:
        """Find the project whose vault_path or source checkout most specifically contains target."""
        resolved = target.expanduser().resolve()
        best: tuple[int, ProjectEntry] | None = None
        for entry in self.list_projects():
            candidates = [entry.vault_path, *entry.sources.values()]
            for candidate in candidates:
                try:
                    resolved.relative_to(candidate)
                except ValueError:
                    continue
                depth = len(candidate.parts)
                if best is None or depth > best[0]:
                    best = (depth, entry)
        return best[1] if best else None

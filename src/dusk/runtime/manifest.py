"""Reads and checks a project's `_meta/runtime.yaml`."""

from __future__ import annotations

import stat
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from dusk.common.errors import DuskError
from dusk.common.files import content_hash, write_atomic
from dusk.registry import ProjectEntry
from dusk.runtime.state import check_unchanged, safe_name

MANIFEST_REL_PATH = "_meta/runtime.yaml"
_START_GRACE = 5  # default for a service's start_grace


@dataclass(frozen=True)
class SharedEnvSpec:
    name: str
    template: str | None = None
    source: str | None = None
    description: str = ""


@dataclass(frozen=True)
class SharedVenvSpec:
    name: str
    python: str | None = None
    description: str = ""


@dataclass(frozen=True)
class InfraSpec:
    name: str
    start: str
    stop: str | None = None
    port: int | None = None
    source: str | None = None
    workdir: str = ""
    timeout: int = 120
    optional: bool = False


@dataclass(frozen=True)
class ServiceSpec:
    name: str
    source: str
    command: str
    workdir: str = ""
    port: int | None = None
    health_url: str | None = None
    stop_command: str | None = None
    process_pattern: str | None = None
    links: dict[str, str] = field(default_factory=dict)
    env: dict[str, str] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    switch_group: str | None = None
    stop_timeout: int = 10
    start_timeout: int = 60
    # Seconds a service without a port must stay up before it counts as started
    start_grace: int = _START_GRACE
    optional: bool = False


@dataclass(frozen=True)
class RuntimeManifest:
    version: int
    path: Path
    shared_envs: dict[str, SharedEnvSpec] = field(default_factory=dict)
    shared_venvs: dict[str, SharedVenvSpec] = field(default_factory=dict)
    infra: dict[str, InfraSpec] = field(default_factory=dict)
    services: dict[str, ServiceSpec] = field(default_factory=dict)
    # Settings that no longer work. validate_manifest reports them, and stopping still works.
    problems: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "path": str(self.path),
            "shared": {
                "envs": {
                    k: {
                        "name": v.name,
                        "template": v.template,
                        "source": v.source,
                        "description": v.description,
                    }
                    for k, v in self.shared_envs.items()
                },
                "venvs": {
                    k: {"name": v.name, "python": v.python, "description": v.description}
                    for k, v in self.shared_venvs.items()
                },
            },
            "infra": {
                k: {
                    "name": v.name,
                    "port": v.port,
                    "source": v.source,
                    "workdir": v.workdir,
                    "start": v.start,
                    "stop": v.stop,
                    "timeout": v.timeout,
                    "optional": v.optional,
                }
                for k, v in self.infra.items()
            },
            "services": {
                k: {
                    "name": v.name,
                    "source": v.source,
                    "workdir": v.workdir,
                    "command": v.command,
                    "stop_command": v.stop_command,
                    "port": v.port,
                    "health_url": v.health_url,
                    "process_pattern": v.process_pattern,
                    "links": dict(v.links),
                    "env": dict(v.env),
                    "depends_on": list(v.depends_on),
                    "switch_group": v.switch_group,
                    "stop_timeout": v.stop_timeout,
                    "start_timeout": v.start_timeout,
                    "start_grace": v.start_grace,
                    "optional": v.optional,
                }
                for k, v in self.services.items()
            },
        }


def manifest_path(vault_path: Path) -> Path:
    return vault_path / MANIFEST_REL_PATH


def _as_optional_int(val: Any, field_name: str) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError) as exc:
        raise DuskError(f"Manifest field '{field_name}' must be an integer, got {val!r}") from exc


def load_manifest(vault_path: Path) -> RuntimeManifest | None:
    """Load and parse <vault>/_meta/runtime.yaml, or return None if absent."""
    path = manifest_path(vault_path)
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise DuskError(f"Failed to read {MANIFEST_REL_PATH}: {exc}") from exc
    return parse_manifest(text, path)


def read_manifest_text(entry: ProjectEntry) -> dict[str, Any]:
    """The manifest as text, for an editor. Works for a broken one too."""
    path = manifest_path(entry.vault_path)
    if not path.is_file():
        raise DuskError(f"No {MANIFEST_REL_PATH} found in project '{entry.slug}'")
    content = path.read_text(encoding="utf-8")
    return {"name": path.name, "path": str(path), "content": content, "hash": content_hash(content)}


def write_manifest_text(entry: ProjectEntry, content: str, base_hash: str) -> None:
    """Save the manifest, unless it has errors or changed since it was read."""
    path = manifest_path(entry.vault_path)
    check_unchanged(path, base_hash)
    errors = validate_manifest(entry, parse_manifest(content, path))
    if errors:
        raise DuskError("\n".join(errors))
    target = path.resolve()
    mode = stat.S_IMODE(target.stat().st_mode) if target.is_file() else 0o644
    write_atomic(target, content)
    target.chmod(mode)


def _yaml_problem(exc: yaml.YAMLError) -> str:
    mark = getattr(exc, "problem_mark", None)
    problem = getattr(exc, "problem", None) or str(exc)
    return f"line {mark.line + 1}: {problem}" if mark else problem


def _mapping(parent: dict[str, Any], key: str, label: str) -> dict[Any, Any]:
    value = parent.get(key) or {}
    if not isinstance(value, dict):
        raise DuskError(f"'{label}' in runtime.yaml must be a mapping")
    return value


def parse_manifest(text: str, path: Path) -> RuntimeManifest:
    """Parse manifest text. `path` is where it belongs."""
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise DuskError(f"Failed to parse {MANIFEST_REL_PATH}: {_yaml_problem(exc)}") from exc

    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise DuskError(f"{MANIFEST_REL_PATH} must contain a YAML mapping at top level")

    version = _as_optional_int(raw.get("version", 1), "version") or 1

    shared_raw = _mapping(raw, "shared", "shared")

    shared_envs: dict[str, SharedEnvSpec] = {}
    for name, cfg in _mapping(shared_raw, "envs", "shared.envs").items():
        safe = safe_name(str(name), "shared env")
        if cfg is None:
            cfg = {}
        elif isinstance(cfg, str):
            cfg = {"template": cfg}
        elif not isinstance(cfg, dict):
            raise DuskError(f"shared.envs.{safe} must be a mapping or template string")
        shared_envs[safe] = SharedEnvSpec(
            name=safe,
            template=str(cfg["template"]).strip() if cfg.get("template") else None,
            source=str(cfg["source"]).strip() if cfg.get("source") else None,
            description=str(cfg.get("description") or ""),
        )

    shared_venvs: dict[str, SharedVenvSpec] = {}
    for name, cfg in _mapping(shared_raw, "venvs", "shared.venvs").items():
        safe = safe_name(str(name), "shared venv")
        if cfg is None:
            cfg = {}
        elif not isinstance(cfg, dict):
            raise DuskError(f"shared.venvs.{safe} must be a mapping")
        shared_venvs[safe] = SharedVenvSpec(
            name=safe,
            python=str(cfg["python"]).strip() if cfg.get("python") else None,
            description=str(cfg.get("description") or ""),
        )

    infra: dict[str, InfraSpec] = {}
    for name, cfg in _mapping(raw, "infra", "infra").items():
        safe = safe_name(str(name), "infra")
        if not isinstance(cfg, dict) or not cfg.get("start"):
            raise DuskError(f"infra.{safe} must be a mapping with a 'start' command")
        infra[safe] = InfraSpec(
            name=safe,
            start=str(cfg["start"]),
            stop=str(cfg["stop"]) if cfg.get("stop") else None,
            port=_as_optional_int(cfg.get("port"), f"infra.{safe}.port"),
            source=str(cfg["source"]).strip() if cfg.get("source") else None,
            workdir=str(cfg.get("workdir") or ""),
            timeout=_as_optional_int(cfg.get("timeout", 120), f"infra.{safe}.timeout") or 120,
            optional=bool(cfg.get("optional", False)),
        )

    services: dict[str, ServiceSpec] = {}
    problems: list[str] = []
    for name, cfg in _mapping(raw, "services", "services").items():
        safe = safe_name(str(name), "service")
        if not isinstance(cfg, dict):
            raise DuskError(f"services.{safe} must be a mapping")
        source = str(cfg.get("source") or "").strip()
        command = str(cfg.get("command") or "").strip()
        if not source or not command:
            raise DuskError(f"services.{safe} requires both 'source' and 'command'")
        raw_links = cfg.get("links") or {}
        if not isinstance(raw_links, dict):
            raise DuskError(f"services.{safe}.links must be a mapping of dest -> env:<name>|venv:<name>")
        raw_env = cfg.get("env") or {}
        if not isinstance(raw_env, dict):
            raise DuskError(f"services.{safe}.env must be a mapping")
        deps = cfg.get("depends_on") or []
        if isinstance(deps, str):
            deps = [deps]
        elif not isinstance(deps, list):
            raise DuskError(f"services.{safe}.depends_on must be a list of names")
        start_grace = _as_optional_int(cfg.get("start_grace"), f"services.{safe}.start_grace")
        services[safe] = ServiceSpec(
            name=safe,
            source=source,
            command=command,
            workdir=str(cfg.get("workdir") or ""),
            port=_as_optional_int(cfg.get("port"), f"services.{safe}.port"),
            health_url=str(cfg["health_url"]).strip() if cfg.get("health_url") else None,
            stop_command=str(cfg["stop_command"]).strip() if cfg.get("stop_command") else None,
            process_pattern=str(cfg["process_pattern"]).strip() if cfg.get("process_pattern") else None,
            links={str(k): str(v) for k, v in raw_links.items()},
            env={str(k): str(v) for k, v in raw_env.items()},
            depends_on=[str(d) for d in deps],
            switch_group=str(cfg["switch_group"]).strip() if cfg.get("switch_group") else None,
            stop_timeout=_as_optional_int(cfg.get("stop_timeout", 10), f"services.{safe}.stop_timeout") or 10,
            start_timeout=_as_optional_int(cfg.get("start_timeout", 60), f"services.{safe}.start_timeout") or 60,
            start_grace=_START_GRACE if start_grace is None else max(0, start_grace),
            optional=bool(cfg.get("optional", False)),
        )
        if cfg.get("env_file"):
            problems.append(_env_file_problem(services[safe], str(cfg["env_file"]).strip()))

    return RuntimeManifest(
        version=version,
        path=path,
        shared_envs=shared_envs,
        shared_venvs=shared_venvs,
        infra=infra,
        services=services,
        problems=problems,
    )


def _env_file_problem(svc: ServiceSpec, env_file: str) -> str:
    """Dusk used to read `env_file` itself. Now the app reads the shared file, through a link."""
    problem = f"services.{svc.name}: env_file is no longer supported. "
    target = f"env:{env_file}"
    if target in svc.links.values():
        return problem + "Remove it; 'links' already provides the file."
    name = ".env.local" if env_file.endswith(".env.local") else ".env"
    dest = PurePosixPath(svc.workdir) / name
    return problem + f'Link the file to where the app reads it, such as links: {{{dest}: "{target}"}}'


def validate_manifest(entry: ProjectEntry, manifest: RuntimeManifest) -> list[str]:
    """Check a manifest against the project's sources and its own order. Returns error strings.

    Services start in the order the file lists them, and infra starts before all of them. So a
    service must be listed below everything it depends on.
    """
    errors = list(manifest.problems)
    listed = set(manifest.infra)
    loops: set[frozenset[str]] = set()
    sources = entry.source_configs

    for inf in manifest.infra.values():
        if inf.source and inf.source not in sources:
            errors.append(f"infra.{inf.name}: source '{inf.source}' is not linked to project '{entry.slug}'")

    for svc in manifest.services.values():
        if svc.source not in sources:
            errors.append(f"services.{svc.name}: source '{svc.source}' is not linked to project '{entry.slug}'")
        for dest, target in svc.links.items():
            if not (target.startswith("env:") or target.startswith("venv:")):
                errors.append(
                    f"services.{svc.name}.links[{dest!r}]: target must start with 'env:' or 'venv:' (got {target!r})"
                )
        for dep in svc.depends_on:
            if dep not in manifest.infra and dep not in manifest.services:
                errors.append(f"services.{svc.name}: depends_on unknown target '{dep}'")
            elif dep not in listed:
                loop = _dependency_path(manifest, dep, svc.name)
                if not loop:
                    errors.append(
                        f"services.{svc.name}: depends on '{dep}', which is listed below it. "
                        f"Move '{dep}' above '{svc.name}'."
                    )
                elif frozenset(loop) not in loops:
                    loops.add(frozenset(loop))
                    errors.append(f"services.{svc.name}: circular dependency {' → '.join([svc.name, *loop])}")
        listed.add(svc.name)
    return errors


def _dependency_path(manifest: RuntimeManifest, start: str, goal: str) -> list[str]:
    """Services from `start` to `goal`, following depends_on, or an empty list if there is no way."""
    paths = [[start]]
    seen = {start}
    while paths:
        path = paths.pop(0)
        if path[-1] == goal:
            return path
        svc = manifest.services.get(path[-1])
        for dep in svc.depends_on if svc else []:
            if dep not in seen:
                seen.add(dep)
                paths.append([*path, dep])
    return []


def load_valid_manifest(entry: ProjectEntry) -> RuntimeManifest:
    """The manifest, for commands that start services. Stopping must work with a broken one too."""
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        raise DuskError(f"No {MANIFEST_REL_PATH} found in project '{entry.slug}'")
    errors = validate_manifest(entry, manifest)
    if errors:
        raise DuskError("Invalid runtime manifest:\n- " + "\n- ".join(errors))
    return manifest


def with_dependencies(manifest: RuntimeManifest, names: list[str]) -> set[str]:
    """These services and everything they depend on, directly or not. Includes infra names."""
    needed: set[str] = set()
    queue = list(names)
    while queue:
        name = queue.pop()
        if name not in needed:
            needed.add(name)
            svc = manifest.services.get(name)
            queue.extend(svc.depends_on if svc else [])
    return needed


def switch_targets(manifest: RuntimeManifest, service_name: str, include_group: bool) -> list[ServiceSpec]:
    primary = manifest.services.get(service_name)
    if primary is None:
        raise DuskError(f"Unknown service '{service_name}'")
    targets = [primary]
    if include_group and primary.switch_group:
        for svc in manifest.services.values():
            if svc.name != primary.name and svc.switch_group == primary.switch_group and svc.source == primary.source:
                targets.append(svc)
    order = list(manifest.services)
    return sorted(targets, key=lambda svc: order.index(svc.name))

"""Shared env files, variables in manifest values, and links from a worktree to shared files."""

from __future__ import annotations

import datetime as dt
import os
import re
import shlex
from pathlib import Path
from typing import Any

from dusk.core.vault import VaultError
from dusk.registry import ProjectEntry
from dusk.runtime.manifest import MANIFEST_REL_PATH, ServiceSpec, load_manifest
from dusk.runtime.state import runtime_root, shared_env_path, shared_venv_path

_VAR_TOKEN_RE = re.compile(r"\$\{(ENV|VENV|REPO|WORKTREE|WORKDIR|PORT)(?::([^}]+))?\}")


def _link_target_path(slug: str, target_spec: str) -> Path:
    if target_spec.startswith("env:"):
        return shared_env_path(slug, target_spec[4:])
    if target_spec.startswith("venv:"):
        return shared_venv_path(slug, target_spec[5:])
    raise VaultError(f"Unsupported shared link target: {target_spec!r}")


def ensure_service_links(slug: str, service: ServiceSpec, worktree_path: Path) -> list[str]:
    """Safely symlink shared env/venv files into a worktree. Never overwrites real files/dirs."""
    created: list[str] = []
    wt_root = worktree_path.resolve()
    for rel_dest, target_spec in service.links.items():
        target = _link_target_path(slug, target_spec)
        if not target.exists():
            kind = "shared env file" if target_spec.startswith("env:") else "shared venv"
            raise VaultError(
                f"Missing {kind} '{target}' required by service '{service.name}'. "
                f"Create it first (e.g. `dusk run env init` or populate {target})."
            )
        dest = (wt_root / rel_dest).resolve() if not (wt_root / rel_dest).is_symlink() else (wt_root / rel_dest)
        # Ensure destination stays inside worktree
        if not dest.parent.resolve().is_relative_to(wt_root) and dest.parent.resolve() != wt_root:
            raise VaultError(f"Link destination '{rel_dest}' escapes worktree root")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink():
            cur = Path(os.readlink(dest))
            if cur == target:
                continue
            raise VaultError(
                f"{dest} currently symlinks to {cur}, expected {target}. "
                f"Fix with: ln -sfn {shlex.quote(str(target))} {shlex.quote(str(dest))}"
            )
        if dest.exists():
            today = dt.date.today().isoformat()
            raise VaultError(
                f"{dest} is a real file/dir, not a symlink to shared {target_spec}. "
                f"Move it aside first: mv {shlex.quote(str(dest))} {shlex.quote(str(dest))}.bak-{today}"
            )
        os.symlink(target, dest)
        created.append(f"{rel_dest} -> {target}")
    return created


def _parse_env_file(path: Path) -> dict[str, str]:
    parsed: dict[str, str] = {}
    if not path.is_file():
        return parsed
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key:
            parsed[key] = val
    return parsed


def _interpolate(
    text: str,
    *,
    entry: ProjectEntry,
    worktree: Path,
    workdir: Path,
    port: int | None,
) -> str:
    def repl(match: re.Match[str]) -> str:
        kind = match.group(1)
        arg = (match.group(2) or "").strip()
        if kind == "ENV":
            return str(shared_env_path(entry.slug, arg))
        if kind == "VENV":
            return str(shared_venv_path(entry.slug, arg))
        if kind == "REPO":
            spec = entry.source_configs.get(arg)
            if spec is None:
                raise VaultError(f"Unknown repo placeholder '${{REPO:{arg}}}'")
            return str(spec.path.resolve())
        if kind == "WORKTREE":
            return str(worktree)
        if kind == "WORKDIR":
            return str(workdir)
        if kind == "PORT":
            return str(port or "")
        return match.group(0)

    return _VAR_TOKEN_RE.sub(repl, text)


def list_shared_envs(entry: ProjectEntry) -> list[dict[str, Any]]:
    """List declared and existing shared .env files for a project."""
    manifest = load_manifest(entry.vault_path)
    env_dir = runtime_root(entry.slug) / "env"
    names: list[str] = []
    specs = manifest.shared_envs if manifest else {}
    for n in specs:
        names.append(n)
    for p in sorted(env_dir.iterdir()):
        if p.is_file() and p.name not in names:
            names.append(p.name)

    results: list[dict[str, Any]] = []
    for name in names:
        spec = specs.get(name)
        path = shared_env_path(entry.slug, name)
        exists = path.is_file()
        key_count = len(_parse_env_file(path)) if exists else 0
        results.append(
            {
                "name": name,
                "path": str(path),
                "exists": exists,
                "key_count": key_count,
                "template": spec.template if spec else None,
                "source": spec.source if spec else None,
                "description": spec.description if spec else "",
            }
        )
    return results


def init_shared_envs(entry: ProjectEntry) -> list[dict[str, Any]]:
    """Create missing shared .env files (copying from declared template if present) with chmod 600."""
    manifest = load_manifest(entry.vault_path)
    if manifest is None:
        raise VaultError(f"No {MANIFEST_REL_PATH} found in project '{entry.slug}'")

    results: list[dict[str, Any]] = []
    for name, spec in manifest.shared_envs.items():
        dest = shared_env_path(entry.slug, name)
        if dest.is_file():
            results.append({"name": name, "path": str(dest), "status": "exists"})
            continue
        template_content = f"# Shared Dusk runtime env for {entry.slug} ({name})\n# Fill in your local secrets below (never committed to git).\n"
        copied_from: str | None = None
        if spec.template:
            tpl_candidates: list[Path] = []
            if spec.source and spec.source in entry.source_configs:
                tpl_candidates.append(entry.source_configs[spec.source].path / spec.template)
            for src in entry.source_configs.values():
                tpl_candidates.append(src.path / spec.template)
            for cand in tpl_candidates:
                if cand.is_file():
                    template_content = cand.read_text(encoding="utf-8")
                    copied_from = str(cand)
                    break
        dest.write_text(template_content, encoding="utf-8")
        try:
            os.chmod(dest, 0o600)
        except OSError:
            pass
        results.append(
            {
                "name": name,
                "path": str(dest),
                "status": "created",
                "copied_from": copied_from,
            }
        )
    return results


def read_shared_env_text(entry: ProjectEntry, env_name: str) -> dict[str, Any]:
    path = shared_env_path(entry.slug, env_name)
    return {
        "name": env_name,
        "path": str(path),
        "exists": path.is_file(),
        "content": path.read_text(encoding="utf-8") if path.is_file() else "",
    }


def write_shared_env_text(entry: ProjectEntry, env_name: str, content: str) -> dict[str, Any]:
    path = shared_env_path(entry.slug, env_name)
    path.write_text(content, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return {
        "name": env_name,
        "path": str(path),
        "saved": True,
        "key_count": len(_parse_env_file(path)),
    }

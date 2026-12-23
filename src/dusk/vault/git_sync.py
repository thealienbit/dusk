"""Vault Git configuration, push-blocking pre-push hook, pull, and audit-gated push."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path
from typing import Any

from dusk.common.files import write_atomic
from dusk.registry import ProjectEntry
from dusk.vault.audit import audit as run_audit
from dusk.vault.parser import CONFIG_PATH, load_config
from dusk.vault.vault import VaultError


PUSH_AUTH_ENV = "DUSK_PUSH_AUTHORIZED"
HOOK_MARKER = "# managed-by: dusk"

PRE_PUSH_HOOK = f"""#!/bin/sh
{HOOK_MARKER}
if [ "${{{PUSH_AUTH_ENV}:-}}" != "1" ]; then
  echo "error: direct 'git push' is disabled for Dusk documentation vaults." >&2
  echo "Run 'dusk push <project>' (or push from 'dusk ui') so audit gates run first." >&2
  exit 1
fi
exit 0
"""


def _git(
    vault_root: Path,
    *args: str,
    env: dict[str, str] | None = None,
) -> tuple[int, str, str]:
    proc = subprocess.run(
        ["git", "-C", str(vault_root), *args],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def install_pre_push_hook(vault_root: Path) -> bool:
    """Install the Dusk pre-push hook so raw `git push` is blocked outside Dusk."""
    hooks_dir = vault_root / ".git" / "hooks"
    if not (vault_root / ".git").exists():
        return False
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook_path = hooks_dir / "pre-push"
    hook_path.write_text(PRE_PUSH_HOOK, encoding="utf-8")
    current_mode = hook_path.stat().st_mode
    hook_path.chmod(current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return True


def is_hook_installed(vault_root: Path) -> bool:
    hook_path = vault_root / ".git" / "hooks" / "pre-push"
    if not hook_path.is_file():
        return False
    try:
        text = hook_path.read_text(encoding="utf-8")
    except OSError:
        return False
    return HOOK_MARKER in text and os.access(hook_path, os.X_OK)


def _vault_git_config(vault_root: Path) -> dict[str, str]:
    try:
        cfg = load_config(vault_root)
    except (OSError, ValueError):
        return {"remote": "origin", "branch": "main"}
    gcfg = cfg.get("git") or {}
    return {
        "remote": str(gcfg.get("remote") or "origin"),
        "branch": str(gcfg.get("branch") or "main"),
    }


def configure_vault_git(
    vault_root: Path,
    *,
    remote_url: str | None = None,
    branch: str | None = None,
    remote_name: str = "origin",
    user_name: str | None = None,
    user_email: str | None = None,
) -> dict[str, Any]:
    """Initialize/update git remote, branch, author identity, and pre-push hook on a vault."""
    target_branch = (branch or _vault_git_config(vault_root)["branch"]).strip() or "main"
    target_remote = remote_name.strip() or "origin"

    if not (vault_root / ".git").exists():
        code, _, err = _git(vault_root, "init", "-q", "-b", target_branch)
        if code != 0:
            raise VaultError(f"git init failed: {err}")

    install_pre_push_hook(vault_root)

    # Persist git config block in _meta/vault.json
    config_path = vault_root / CONFIG_PATH
    if config_path.is_file():
        cfg = load_config(vault_root)
        cfg["git"] = {"remote": target_remote, "branch": target_branch}
        write_atomic(config_path, json.dumps(cfg, indent=2) + "\n")

    if remote_url is not None:
        cleaned_url = remote_url.strip()
        code, existing, _ = _git(vault_root, "remote", "get-url", target_remote)
        if not cleaned_url:
            if code == 0:
                _git(vault_root, "remote", "remove", target_remote)
        elif code == 0:
            if existing != cleaned_url:
                sc, _, err = _git(vault_root, "remote", "set-url", target_remote, cleaned_url)
                if sc != 0:
                    raise VaultError(f"failed to set remote URL: {err}")
        else:
            ac, _, err = _git(vault_root, "remote", "add", target_remote, cleaned_url)
            if ac != 0:
                raise VaultError(f"failed to add remote: {err}")

    if branch is not None:
        _, cur_branch, _ = _git(vault_root, "symbolic-ref", "--short", "HEAD")
        if cur_branch and cur_branch != target_branch:
            # Check if repo has commits yet
            has_head, _, _ = _git(vault_root, "rev-parse", "--verify", "HEAD")
            if has_head != 0:
                _git(vault_root, "symbolic-ref", "HEAD", f"refs/heads/{target_branch}")
            else:
                exists_target, _, _ = _git(
                    vault_root, "show-ref", "--verify", "--quiet", f"refs/heads/{target_branch}"
                )
                if exists_target == 0:
                    sw, _, err = _git(vault_root, "switch", target_branch)
                    if sw != 0:
                        raise VaultError(f"failed to switch vault branch to {target_branch}: {err}")
                else:
                    mv, _, err = _git(vault_root, "branch", "-M", target_branch)
                    if mv != 0:
                        raise VaultError(f"failed to rename vault branch to {target_branch}: {err}")

    if user_name is not None:
        if user_name.strip():
            _git(vault_root, "config", "user.name", user_name.strip())
        else:
            _git(vault_root, "config", "--unset", "user.name")

    if user_email is not None:
        if user_email.strip():
            _git(vault_root, "config", "user.email", user_email.strip())
        else:
            _git(vault_root, "config", "--unset", "user.email")

    return vault_git_status(vault_root)


def vault_git_status(vault_root: Path) -> dict[str, Any]:
    """Return current git repository state of a vault."""
    saved = _vault_git_config(vault_root)
    is_repo = (vault_root / ".git").exists()
    if not is_repo:
        return {
            "is_git_repo": False,
            "hook_installed": False,
            "remote_name": saved["remote"],
            "remote_url": "",
            "branch": saved["branch"],
            "configured_branch": saved["branch"],
            "user_name": "",
            "user_email": "",
            "head_commit": None,
            "ahead": 0,
            "behind": 0,
            "changed_files": [],
            "has_uncommitted_changes": False,
        }

    remote_name = saved["remote"]
    _, remote_url, _ = _git(vault_root, "remote", "get-url", remote_name)
    _, cur_branch, _ = _git(vault_root, "symbolic-ref", "--short", "HEAD")
    _, head_sha, _ = _git(vault_root, "rev-parse", "--short", "HEAD")
    _, user_name, _ = _git(vault_root, "config", "user.name")
    _, user_email, _ = _git(vault_root, "config", "user.email")
    _, porcelain, _ = _git(vault_root, "status", "--porcelain", "--untracked-files=all")

    changed_files: list[dict[str, str]] = []
    for line in porcelain.splitlines():
        if not line:
            continue
        status_code = line[:2].strip() or "?"
        file_path = line[3:].strip()
        changed_files.append({"status": status_code, "path": file_path})

    ahead, behind = 0, 0
    branch_name = cur_branch or saved["branch"]
    tracking = f"{remote_name}/{branch_name}"
    tcode, _, _ = _git(vault_root, "rev-parse", "--verify", "--quiet", f"refs/remotes/{tracking}")
    if tcode == 0 and head_sha:
        ccode, counts, _ = _git(vault_root, "rev-list", "--left-right", "--count", f"{tracking}...HEAD")
        if ccode == 0 and counts:
            parts = counts.split()
            if len(parts) == 2:
                behind, ahead = int(parts[0]), int(parts[1])

    return {
        "is_git_repo": True,
        "hook_installed": is_hook_installed(vault_root),
        "remote_name": remote_name,
        "remote_url": remote_url,
        "branch": branch_name,
        "configured_branch": saved["branch"],
        "user_name": user_name,
        "user_email": user_email,
        "head_commit": head_sha or None,
        "ahead": ahead,
        "behind": behind,
        "changed_files": changed_files,
        "has_uncommitted_changes": len(changed_files) > 0,
    }


def pull_vault(vault_root: Path, rebase: bool = True) -> dict[str, Any]:
    """Pull shared documentation updates from the vault's configured remote."""
    status = vault_git_status(vault_root)
    if not status["is_git_repo"]:
        raise VaultError("vault is not a git repository; configure git first")
    if not status["remote_url"]:
        raise VaultError("no git remote URL configured for this vault")
    if status["has_uncommitted_changes"]:
        raise VaultError(
            "vault has uncommitted documentation changes; commit/push or revert them before pulling"
        )

    remote = status["remote_name"]
    branch = status["branch"]
    args = ["pull", "--rebase" if rebase else "--ff-only", remote, branch]
    code, out, err = _git(vault_root, *args)
    if code != 0:
        raise VaultError(f"git pull failed: {err or out}")

    updated = vault_git_status(vault_root)
    return {
        "pulled": True,
        "remote": remote,
        "branch": branch,
        "head_commit": updated["head_commit"],
        "output": out or err or "Already up to date.",
    }


def push_vault(
    entry: ProjectEntry,
    *,
    message: str | None = None,
    fetch_sources: bool = False,
) -> dict[str, Any]:
    """Run the mandatory audit gate, commit pending pushed docs, and push via Dusk."""
    vault_root = entry.vault_path
    status = vault_git_status(vault_root)
    if not status["is_git_repo"]:
        raise VaultError("vault is not a git repository; configure git first")
    if not status["remote_url"]:
        raise VaultError("no git remote URL configured for this vault")

    # Always ensure the pre-push hook is in place so raw `git push` remains blocked.
    install_pre_push_hook(vault_root)

    # 1. Mandatory audit gate: block push if ANY error or drift exists.
    findings = run_audit(
        vault_root,
        roots=entry.source_configs,
        graph_only=False,
        write=False,
        full=False,
        fetch=fetch_sources,
    )
    if findings:
        items = [f.to_dict() for f in findings]
        return {
            "pushed": False,
            "blocked_by_audit": True,
            "error_count": sum(1 for f in findings if f.level == "error"),
            "drift_count": sum(1 for f in findings if f.level == "drift"),
            "findings": items,
            "message": (
                f"Push blocked: {len(findings)} audit issue(s) must be resolved before pushing."
            ),
        }

    # 2. Extra guard: never allow local-only zones (work/, Excalidraw/) to be committed.
    for item in status["changed_files"]:
        rel = item["path"].strip('"')
        if rel.startswith(("work/", "Excalidraw/")):
            raise VaultError(
                f"refusing to push local-only file {rel!r}; check vault .gitignore allowlist"
            )

    # 3. Commit pending changes in pushed zones if any.
    committed = False
    commit_msg = (message or "docs: update documentation").strip() or "docs: update documentation"
    if status["has_uncommitted_changes"]:
        acode, _, aerr = _git(vault_root, "add", "-A")
        if acode != 0:
            raise VaultError(f"git add failed: {aerr}")
        ccode, _, cerr = _git(vault_root, "commit", "-m", commit_msg)
        if ccode != 0:
            raise VaultError(f"git commit failed: {cerr}")
        committed = True

    # 4. Push with Dusk's authorization env var so the pre-push hook permits it.
    remote = status["remote_name"]
    branch = status["branch"]
    auth_env = {**os.environ, PUSH_AUTH_ENV: "1"}
    pcode, pout, perr = _git(vault_root, "push", "-u", remote, branch, env=auth_env)
    if pcode != 0:
        raise VaultError(f"git push failed: {perr or pout}")

    after = vault_git_status(vault_root)
    return {
        "pushed": True,
        "blocked_by_audit": False,
        "committed": committed,
        "commit": after["head_commit"],
        "remote": remote,
        "branch": branch,
        "message": commit_msg if committed else "Pushed existing commits.",
        "output": perr or pout,
    }

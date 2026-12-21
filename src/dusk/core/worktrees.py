"""Git worktree discovery helper shared across Dusk core, runtime, and UI."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Any

from dusk.core.vault import VaultError, slugify


def _run_git(repo_root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _is_git_repo(repo_root: Path) -> bool:
    proc = _run_git(repo_root, ["rev-parse", "--is-inside-work-tree"])
    return proc.returncode == 0 and proc.stdout.strip() == "true"


def list_repo_worktrees(repo_root: Path) -> list[dict[str, Any]]:
    """Discover all checked-out git worktrees associated with a repository."""
    root = repo_root.resolve()
    if not root.is_dir():
        return []

    if not _is_git_repo(root):
        return [
            {
                "path": str(root),
                "name": root.name,
                "branch": None,
                "head": None,
                "is_main": True,
                "detached": False,
                "bare": False,
            }
        ]

    proc = _run_git(root, ["worktree", "list", "--porcelain"])
    if proc.returncode != 0 or not proc.stdout.strip():
        branch_p = _run_git(root, ["rev-parse", "--abbrev-ref", "HEAD"])
        head_p = _run_git(root, ["rev-parse", "--short", "HEAD"])
        return [
            {
                "path": str(root),
                "name": root.name,
                "branch": branch_p.stdout.strip() if branch_p.returncode == 0 else None,
                "head": head_p.stdout.strip() if head_p.returncode == 0 else None,
                "is_main": True,
                "detached": False,
                "bare": False,
            }
        ]

    worktrees: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    def flush() -> None:
        nonlocal current
        if not current or not current.get("path"):
            current = None
            return
        if current.get("bare") or current.get("prunable"):
            current = None
            return
        wt_path = Path(current["path"]).resolve()
        if not wt_path.is_dir():
            current = None
            return
        head = current.get("head")
        worktrees.append(
            {
                "path": str(wt_path),
                "name": wt_path.name,
                "branch": current.get("branch"),
                "head": head[:7] if isinstance(head, str) and len(head) >= 7 else head,
                "is_main": len(worktrees) == 0,
                "detached": bool(current.get("detached")),
                "bare": False,
            }
        )
        current = None

    for raw_line in proc.stdout.splitlines():
        line = raw_line.strip()
        if not line:
            flush()
            continue
        if line.startswith("worktree "):
            flush()
            current = {"path": line[len("worktree "):].strip()}
        elif current is not None:
            if line.startswith("HEAD "):
                current["head"] = line[len("HEAD "):].strip()
            elif line.startswith("branch "):
                ref = line[len("branch "):].strip()
                if ref.startswith("refs/heads/"):
                    ref = ref[len("refs/heads/"):]
                current["branch"] = ref
            elif line == "detached":
                current["detached"] = True
            elif line == "bare":
                current["bare"] = True
            elif line.startswith("prunable"):
                current["prunable"] = True
    flush()

    if not worktrees:
        return [
            {
                "path": str(root),
                "name": root.name,
                "branch": None,
                "head": None,
                "is_main": True,
                "detached": False,
                "bare": False,
            }
        ]

    has_root = any(Path(w["path"]).resolve() == root for w in worktrees)
    if has_root:
        for w in worktrees:
            w["is_registered"] = Path(w["path"]).resolve() == root
    return worktrees


def list_repo_branches(repo_root: Path) -> dict[str, list[str]]:
    """Local and remote-tracking branch names, most recently committed first."""
    proc = _run_git(
        repo_root,
        [
            "for-each-ref",
            "--sort=-committerdate",
            "--format=%(refname)%09%(symref)",
            "refs/heads",
            "refs/remotes",
        ],
    )
    branches: dict[str, list[str]] = {"local": [], "remote": []}
    if proc.returncode != 0:
        return branches
    for line in proc.stdout.splitlines():
        ref, _, symref = line.partition("\t")
        if symref:
            continue  # origin/HEAD only points at another branch
        if ref.startswith("refs/heads/"):
            branches["local"].append(ref[len("refs/heads/"):])
        elif ref.startswith("refs/remotes/"):
            branches["remote"].append(ref[len("refs/remotes/"):])
    return branches


def _containing_git_dir(path: Path) -> str | None:
    """The git directory of the repository `path` is in, using its nearest existing parent."""
    while not path.is_dir():
        path = path.parent
    proc = _run_git(path, ["rev-parse", "--absolute-git-dir"])
    return proc.stdout.strip() if proc.returncode == 0 else None


def create_repo_worktree(
    repo_root: Path,
    branch: str,
    *,
    base: str | None = None,
    folder: str | None = None,
    remote: str = "origin",
) -> dict[str, Any]:
    """Add a git worktree and return its `list_repo_worktrees` entry.

    A branch that exists locally or on `remote` is checked out; any other name is created from
    `base` without tracking it. `folder` is relative to the repository and must be a new folder
    inside the repository's parent folder, outside every git repository there.
    """
    root = repo_root.resolve()
    if not _is_git_repo(root):
        raise VaultError(f"'{root.name}' is not a git repository")

    branch = branch.strip()
    if (
        branch.startswith("-")
        or _run_git(root, ["check-ref-format", f"refs/heads/{branch}"]).returncode != 0
    ):
        raise VaultError(f"'{branch}' is not a valid branch name")

    folder = (folder or "").strip() or f"../{root.name}-{branch.replace('/', '-')}"
    target = (root / Path(folder).expanduser()).resolve()
    if target == root.parent or not target.is_relative_to(root.parent):
        raise VaultError(f"The worktree folder must be inside '{root.parent}'")
    if target.exists():
        raise VaultError(f"'{target}' already exists")
    if _containing_git_dir(target.parent) != _containing_git_dir(root.parent):
        raise VaultError(f"'{target}' is inside another git repository or worktree")

    def ref_exists(ref: str) -> bool:
        return _run_git(root, ["show-ref", "--verify", "--quiet", ref]).returncode == 0

    if ref_exists(f"refs/heads/{branch}"):
        for wt in list_repo_worktrees(root):
            if wt["branch"] == branch:
                raise VaultError(f"Branch '{branch}' is already checked out in '{wt['path']}'")
        args = [str(target), branch]
    elif ref_exists(f"refs/remotes/{remote}/{branch}"):
        args = ["--track", "-b", branch, str(target), f"{remote}/{branch}"]
    else:
        base = (base or "").strip()
        if not base:
            raise VaultError(f"Choose a branch to start '{branch}' from")
        if (
            base.startswith("-")
            or _run_git(root, ["rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"]).returncode
            != 0
        ):
            raise VaultError(f"Cannot start from '{base}': no such branch")
        args = ["--no-track", "-b", branch, str(target), base]

    proc = _run_git(root, ["worktree", "add", *args])
    # A failing post-checkout hook makes git report an error after the worktree is ready.
    for wt in list_repo_worktrees(root):
        if Path(wt["path"]) == target:
            return wt
    detail = proc.stderr.strip().splitlines()
    raise VaultError(f"Could not create the worktree: {detail[-1] if detail else 'git failed'}")


def detect_linked_worktree(path: Path) -> Path | None:
    """Return the main repository root if `path` is inside a linked git worktree, else None."""
    target = path.expanduser().resolve()
    if not target.is_dir():
        return None
    proc = _run_git(target, ["rev-parse", "--git-dir", "--git-common-dir"])
    if proc.returncode != 0:
        return None
    lines = [l.strip() for l in proc.stdout.splitlines() if l.strip()]
    if len(lines) < 2:
        return None

    def _resolve_git_dir(raw: str) -> Path:
        p = Path(raw)
        return p.resolve() if p.is_absolute() else (target / p).resolve()

    git_dir = _resolve_git_dir(lines[0])
    common_dir = _resolve_git_dir(lines[1])
    if git_dir == common_dir:
        return None

    # `path` is a linked git worktree; determine the main repository root.
    if common_dir.name == ".git" and common_dir.parent.is_dir():
        return common_dir.parent.resolve()
    worktrees = list_repo_worktrees(target)
    if worktrees:
        return Path(worktrees[0]["path"]).resolve()
    return common_dir.parent.resolve()


def ensure_main_repo_source(path: Path) -> None:
    """Refuse registering a linked git worktree as a project source; require the main repo."""
    resolved = path.expanduser().resolve()
    main_root = detect_linked_worktree(resolved)
    if main_root is not None:
        raise VaultError(
            f"'{resolved}' is a linked git worktree, not the main repository. "
            f"Add the main repository instead: '{main_root}' "
            f"(Dusk discovers all linked worktrees automatically)."
        )


_SKIP_TOP_DIRS = {
    "Library",
    "Applications",
    "Movies",
    "Music",
    "Pictures",
    "Public",
    "Downloads",
    "Documents",
    "Desktop",
    "DaVinci Resolve Media",
}
_SKIP_ANY_DIRS = {
    "node_modules",
    "venv",
    ".venv",
    "__pycache__",
    "target",
    "dist",
    "build",
    "Pods",
    "vendor",
    "env",
    "venvs",
    "logs",
}

_DISCOVERY_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_CACHE_TTL_SECONDS = 30.0


def _fast_default_branch(git_dir: Path) -> str:
    """Infer a repo's default branch from .git metadata without spawning subprocesses."""
    origin_head = git_dir / "refs" / "remotes" / "origin" / "HEAD"
    if origin_head.is_file():
        try:
            text = origin_head.read_text(encoding="utf-8", errors="ignore").strip()
            prefix = "ref: refs/remotes/origin/"
            if text.startswith(prefix):
                return text[len(prefix):].strip() or "main"
        except OSError:
            pass
    for candidate in ("main", "master", "development"):
        if (git_dir / "refs" / "heads" / candidate).is_file():
            return candidate
    head_file = git_dir / "HEAD"
    if head_file.is_file():
        try:
            text = head_file.read_text(encoding="utf-8", errors="ignore").strip()
            if text.startswith("ref: refs/heads/"):
                return text[len("ref: refs/heads/"):].strip() or "main"
        except OSError:
            pass
    return "main"


def _fast_worktree_count(git_dir: Path) -> int:
    wt_dir = git_dir / "worktrees"
    if not wt_dir.is_dir():
        return 1
    count = 1
    try:
        for entry in os.scandir(wt_dir):
            if entry.is_dir(follow_symlinks=False):
                gitdir_ptr = Path(entry.path) / "gitdir"
                if gitdir_ptr.is_file():
                    try:
                        wt_git_file = Path(gitdir_ptr.read_text(encoding="utf-8").strip())
                        if wt_git_file.parent.is_dir():
                            count += 1
                    except OSError:
                        pass
    except OSError:
        pass
    return count


def discover_local_git_repos(
    root: Path | None = None,
    *,
    max_depth: int = 5,
    use_cache: bool = True,
) -> list[dict[str, Any]]:
    """Fast scan for main git repositories (directories with a real `.git/` dir, skipping worktrees)."""
    base = (root or Path.home()).expanduser().resolve()
    cache_key = f"{base}:{max_depth}"
    now = time.monotonic()
    if use_cache and cache_key in _DISCOVERY_CACHE:
        ts, cached = _DISCOVERY_CACHE[cache_key]
        if now - ts < _CACHE_TTL_SECONDS:
            return cached

    found: list[dict[str, Any]] = []

    def walk(directory: Path, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            entries = list(os.scandir(directory))
        except OSError:
            return

        for e in entries:
            if e.name == ".git":
                if e.is_dir(follow_symlinks=False):
                    git_dir = Path(e.path)
                    try:
                        repo_slug = slugify(directory.name)
                    except VaultError:
                        repo_slug = directory.name.lower()
                    found.append(
                        {
                            "name": directory.name,
                            "slug": repo_slug,
                            "path": str(directory),
                            "default_branch": _fast_default_branch(git_dir),
                            "worktree_count": _fast_worktree_count(git_dir),
                        }
                    )
                # Stop descending whether `.git` is a dir (main repo) or a file (linked worktree)
                return

        for e in entries:
            name = e.name
            if name.startswith(".") or name in _SKIP_ANY_DIRS:
                continue
            if depth == 0 and root is None and name in _SKIP_TOP_DIRS:
                continue
            if e.is_dir(follow_symlinks=False):
                walk(Path(e.path), depth + 1)

    walk(base, 0)
    found.sort(key=lambda item: (item["name"].lower(), item["path"].lower()))
    _DISCOVERY_CACHE[cache_key] = (now, found)
    return found

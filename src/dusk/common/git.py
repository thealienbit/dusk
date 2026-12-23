"""Git helpers: running git, and the source repositories projects link to."""

from __future__ import annotations

import dataclasses
import subprocess
from pathlib import Path
from typing import Any


def run_git(repo_root: Path, args: list[str], *, text: bool = True) -> subprocess.CompletedProcess[Any]:
    """Run git in a repository and return the finished process; never raises on failure."""
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=text,
        check=False,
    )


def is_git_repo(repo_root: Path) -> bool:
    proc = run_git(repo_root, ["rev-parse", "--is-inside-work-tree"])
    return proc.returncode == 0 and proc.stdout.strip() == "true"


@dataclasses.dataclass(frozen=True)
class SourceSpec:
    """A source repository checkout and the branch shared docs track against."""

    path: Path
    branch: str = "main"
    remote: str = "origin"


def resolve_tracked_ref(spec: SourceSpec) -> str | None:
    """Resolve `<remote>/<branch>` if present, falling back to local `<branch>`."""
    for ref in (
        f"refs/remotes/{spec.remote}/{spec.branch}",
        f"refs/heads/{spec.branch}",
        spec.branch,
    ):
        res = run_git(spec.path, ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"])
        if res.returncode == 0:
            if ref.startswith("refs/remotes/"):
                return f"{spec.remote}/{spec.branch}"
            if ref.startswith("refs/heads/"):
                return spec.branch
            return ref
    return None

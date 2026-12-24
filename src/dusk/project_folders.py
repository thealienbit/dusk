"""The folders of a project that agents can work in."""

from __future__ import annotations

from pathlib import Path

from dusk.common.errors import DuskError
from dusk.common.worktrees import list_repo_worktrees
from dusk.registry import ProjectEntry


def cwd_candidates(entry: ProjectEntry) -> list[tuple[str, Path, str | None]]:
    """The folders a project's sessions can run in: (label, path, source name or None).

    Each source's worktrees (its main repository first), then the vault. A worktree's label
    is `source:branch`, with the branch it has now.
    """
    candidates: list[tuple[str, Path, str | None]] = []
    seen_paths: set[Path] = set()

    for repo_name, src in entry.source_configs.items():
        if not src.path.is_dir():
            continue
        root_resolved = src.path.resolve()
        worktrees = list_repo_worktrees(root_resolved)
        # Put the registered root first so default matches the main repo entry
        for wt in worktrees:
            wt_path = Path(wt["path"]).resolve()
            if wt_path in seen_paths or not wt_path.is_dir():
                continue
            seen_paths.add(wt_path)
            if wt_path == root_resolved:
                label = repo_name
            else:
                wt_tag = wt.get("branch") or wt.get("name") or wt_path.name
                label = f"{repo_name}:{wt_tag}"
            candidates.append((label, wt_path, repo_name))
        if root_resolved not in seen_paths:
            seen_paths.add(root_resolved)
            candidates.append((repo_name, root_resolved, repo_name))

    candidates.append(("vault", entry.vault_path.resolve(), None))
    return candidates


def resolve_project_cwd_source(
    entry: ProjectEntry, requested_cwd: str | None = None
) -> tuple[Path, str, str | None]:
    """Like `resolve_project_cwd`, and also the source the folder belongs to (None: the vault)."""
    candidates = cwd_candidates(entry)
    if not requested_cwd:
        label, path, source = candidates[0]
        return path, label, source

    key = requested_cwd.strip()
    for label, path, source in candidates:
        if key == label or key == str(path):
            return path, label, source

    resolved = Path(key).expanduser().resolve()
    for label, path, source in candidates:
        if resolved == path or resolved.is_relative_to(path):
            return resolved, label, source

    raise DuskError(
        f"Working directory '{requested_cwd}' is not part of project '{entry.slug}' sources, worktrees, or vault"
    )


def resolve_project_cwd(entry: ProjectEntry, requested_cwd: str | None = None) -> tuple[Path, str]:
    """Resolve and validate a working directory for a project terminal session.

    Allowed targets:
    - Any linked source repository path (by source name or exact path)
    - Any git worktree associated with a linked source repository
    - The project vault path itself ("vault" or exact path)
    - Default when omitted: first existing linked source repo, else vault path.
    """
    path, label, _ = resolve_project_cwd_source(entry, requested_cwd)
    return path, label

"""Code mode: the active source, and per source and worktree what was open.

The web UI sends and receives one object, the shape phase 1 stored as JSON:
    {repo, worktreeByRepo: {repo: worktree}, fileByWorktree: {"repo::worktree": file},
     expandedByWorktree: {"repo::worktree": [folder, ...]}, sidebarTab, diffBase, viewMode}
It is kept in `code_state`, `code_source_state`, `code_worktree_state` and
`code_expanded_dirs`. Repository names must be the project's sources; others are ignored.
"""

from __future__ import annotations

from typing import Any, Callable

from sqlalchemy import delete, select

from dusk.common.errors import DuskError
from dusk.db import session, transaction
from dusk.db.models import (
    CodeExpandedDir,
    CodeSourceState,
    CodeState,
    CodeWorktreeState,
    ProjectSource,
)
from dusk.db.models.code_state import REMEMBERED_WORKTREES
from dusk.ui.state.common import check_object, find_project_id, project_ui


def _is_str(value: Any) -> bool:
    return isinstance(value, str)


def _is_str_map(value: Any, item_check: Callable[[Any], bool]) -> bool:
    return isinstance(value, dict) and all(isinstance(k, str) and item_check(v) for k, v in value.items())


def _is_str_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


FIELDS: dict[str, Callable[[Any], bool]] = {
    "repo": _is_str,
    "worktreeByRepo": lambda v: _is_str_map(v, _is_str),
    "fileByWorktree": lambda v: _is_str_map(v, _is_str),
    "expandedByWorktree": lambda v: _is_str_map(v, _is_str_list),
    "sidebarTab": lambda v: v in ("files", "changes"),
    "diffBase": lambda v: v in ("HEAD", "tracked"),
    "viewMode": lambda v: v in ("code", "diff"),
}


def _key(repo: str, worktree: str) -> str:
    return f"{repo}::{worktree}"


def _split(key: str) -> tuple[str, str] | None:
    repo, sep, worktree = key.partition("::")
    return (repo, worktree) if sep and repo and worktree else None


def load_code_state(slug: str) -> dict[str, Any]:
    """The saved state, with only the fields that have a value; worktrees oldest first."""
    with session() as s:
        project_id = find_project_id(s, slug)
        if project_id is None:
            return {}
        names = dict(
            s.execute(
                select(ProjectSource.id, ProjectSource.name).where(ProjectSource.project_id == project_id)
            ).all()
        )
        result: dict[str, Any] = {}
        state = s.get(CodeState, project_id)
        if state is not None:
            if state.active_source_id in names:
                result["repo"] = names[state.active_source_id]
            for field, value in (
                ("sidebarTab", state.side_panel_tab),
                ("diffBase", state.diff_base),
                ("viewMode", state.view),
            ):
                if value is not None:
                    result[field] = value
        worktree_by_repo = {
            names[row.source_id]: row.active_worktree
            for row in s.scalars(select(CodeSourceState).where(CodeSourceState.project_id == project_id))
            if row.source_id in names
        }
        if worktree_by_repo:
            result["worktreeByRepo"] = worktree_by_repo
        worktrees = s.scalars(
            select(CodeWorktreeState)
            .where(CodeWorktreeState.project_id == project_id)
            .order_by(CodeWorktreeState.position, CodeWorktreeState.id)
        ).all()
        dirs: dict[int, list[str]] = {}
        for worktree_id, dir_path in s.execute(
            select(CodeExpandedDir.worktree_id, CodeExpandedDir.dir_path)
            .join(CodeWorktreeState, CodeWorktreeState.id == CodeExpandedDir.worktree_id)
            .where(CodeWorktreeState.project_id == project_id)
            .order_by(CodeExpandedDir.dir_path)
        ):
            dirs.setdefault(worktree_id, []).append(dir_path)
        files: dict[str, str] = {}
        expanded: dict[str, list[str]] = {}
        for row in worktrees:
            if row.source_id not in names:
                continue
            key = _key(names[row.source_id], row.worktree_path)
            if row.open_file:
                files[key] = row.open_file
            if row.id in dirs:
                expanded[key] = dirs[row.id]
        if files:
            result["fileByWorktree"] = files
        if expanded:
            result["expandedByWorktree"] = expanded
        return result


def save_code_state(slug: str, value: Any) -> dict[str, Any]:
    """Replace the saved state. Entries for repositories that aren't sources are ignored."""
    check_object(value, "code state", set(FIELDS))
    for field, check in FIELDS.items():
        if field in value and not check(value[field]):
            raise DuskError(f"Invalid value for '{field}' in code state")
    with transaction() as s:
        ui = project_ui(s, slug)
        project_id = ui.project_id
        sources = dict(
            s.execute(
                select(ProjectSource.name, ProjectSource.id).where(ProjectSource.project_id == project_id)
            ).all()
        )
        state = s.get(CodeState, project_id)
        if state is None:
            state = CodeState(project_id=project_id)
            s.add(state)
        state.active_source_id = sources.get(value.get("repo", ""))
        state.side_panel_tab = value.get("sidebarTab")
        state.diff_base = value.get("diffBase")
        state.view = value.get("viewMode")

        s.execute(delete(CodeSourceState).where(CodeSourceState.project_id == project_id))
        for repo, worktree in (value.get("worktreeByRepo") or {}).items():
            if repo in sources and worktree:
                s.add(CodeSourceState(source_id=sources[repo], project_id=project_id, active_worktree=worktree))

        # Replaced whole: the database removes each worktree's expanded folders with it.
        s.execute(delete(CodeWorktreeState).where(CodeWorktreeState.project_id == project_id))
        s.flush()
        files = value.get("fileByWorktree") or {}
        expanded = value.get("expandedByWorktree") or {}
        by_source: dict[int, list[tuple[str, str]]] = {}
        for key in dict.fromkeys([*files, *expanded]):  # oldest first, as the browser keeps them
            split = _split(key)
            if split is not None and split[0] in sources:
                by_source.setdefault(sources[split[0]], []).append((key, split[1]))
        for source_id, entries in by_source.items():
            for position, (key, worktree) in enumerate(entries[-REMEMBERED_WORKTREES:]):
                row = CodeWorktreeState(
                    project_id=project_id,
                    source_id=source_id,
                    worktree_path=worktree,
                    open_file=files.get(key) or None,
                    position=position,
                )
                s.add(row)
                s.flush()
                for dir_path in dict.fromkeys(d for d in expanded.get(key, []) if d):
                    s.add(CodeExpandedDir(worktree_id=row.id, dir_path=dir_path))
    return load_code_state(slug)

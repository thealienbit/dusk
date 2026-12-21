"""Read-only source repository browser, git diff reader, and watcher for Dusk UI."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from dusk.core.vault import VaultError, resolve_tracked_ref
from dusk.core.worktrees import list_repo_worktrees
from dusk.registry import SourceSpec


ALWAYS_SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".next",
    ".nuxt",
    ".svelte-kit",
    ".turbo",
    "target",
    ".gradle",
    ".idea",
}

MAX_FILE_BYTES = 1_500_000  # 1.5 MB cap for browser preview

EXT_LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".json": "json",
    ".jsonc": "json",
    ".md": "markdown",
    ".mdx": "markdown",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "scss",
    ".less": "less",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "ini",
    ".ini": "ini",
    ".cfg": "ini",
    ".sh": "shell",
    ".bash": "shell",
    ".zsh": "shell",
    ".fish": "shell",
    ".sql": "sql",
    ".rs": "rust",
    ".go": "go",
    ".java": "java",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".swift": "swift",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".rb": "ruby",
    ".php": "php",
    ".xml": "xml",
    ".svg": "xml",
    ".graphql": "graphql",
    ".gql": "graphql",
    ".dockerfile": "dockerfile",
    ".tf": "hcl",
    ".lua": "lua",
    ".r": "r",
    ".dart": "dart",
    ".ex": "elixir",
    ".exs": "elixir",
}


def detect_language(path: str) -> str:
    name = Path(path).name.lower()
    if name == "dockerfile" or name.startswith("dockerfile."):
        return "dockerfile"
    if name == "makefile":
        return "makefile"
    if name in (".gitignore", ".env", ".env.local", ".env.example"):
        return "ini"
    suffix = Path(name).suffix.lower()
    return EXT_LANGUAGE_MAP.get(suffix, "plaintext")


def _safe_repo_path(repo_root: Path, rel_path: str) -> tuple[Path, str]:
    root = repo_root.resolve()
    cleaned = rel_path.strip().lstrip("/")
    if not cleaned:
        return root, ""
    candidate = (root / cleaned).resolve()
    if candidate != root and not candidate.is_relative_to(root):
        raise VaultError("Path escapes repository root")
    return candidate, candidate.relative_to(root).as_posix()


def _run_git(repo_root: Path, args: list[str], *, text: bool = True) -> subprocess.CompletedProcess[Any]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=text,
        check=False,
    )


def _is_git_repo(repo_root: Path) -> bool:
    proc = _run_git(repo_root, ["rev-parse", "--is-inside-work-tree"])
    return proc.returncode == 0 and proc.stdout.strip() == "true"


def resolve_worktree_spec(spec: SourceSpec, worktree_path: str | None) -> SourceSpec:
    """Resolve an optional worktree path against a linked source repo's actual git worktrees."""
    if not worktree_path or not worktree_path.strip():
        return spec
    requested = Path(worktree_path.strip()).expanduser().resolve()
    if requested == spec.path.resolve():
        return spec
    worktrees = list_repo_worktrees(spec.path)
    for wt in worktrees:
        if Path(wt["path"]).resolve() == requested:
            return SourceSpec(path=requested, branch=spec.branch, remote=spec.remote)
    raise VaultError(f"Worktree '{worktree_path}' is not linked to repository '{spec.path.name}'")


def _git_ignored_names(repo_root: Path, rel_paths: list[str]) -> set[str]:
    if not rel_paths or not _is_git_repo(repo_root):
        return set()
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "check-ignore", "--stdin"],
        input="\n".join(rel_paths) + "\n",
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode not in (0, 1):
        return set()
    return {line.strip().rstrip("/") for line in proc.stdout.splitlines() if line.strip()}


def list_repo_dir(
    repo_root: Path,
    rel_dir: str = "",
    *,
    include_ignored: bool = False,
) -> dict[str, Any]:
    """List one directory level inside a source repository (lazy tree)."""
    target, norm_rel = _safe_repo_path(repo_root, rel_dir)
    if not target.is_dir():
        raise VaultError(f"Directory not found: {rel_dir or '.'}")

    raw_entries: list[Path] = []
    for entry in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if entry.name in ALWAYS_SKIP_DIRS:
            continue
        raw_entries.append(entry)

    rel_candidates = [e.relative_to(repo_root.resolve()).as_posix() for e in raw_entries]
    ignored = set() if include_ignored else _git_ignored_names(repo_root, rel_candidates)

    items: list[dict[str, Any]] = []
    for entry, rel in zip(raw_entries, rel_candidates):
        if rel in ignored:
            continue
        is_dir = entry.is_dir()
        size = None
        if not is_dir:
            try:
                size = entry.stat().st_size
            except OSError:
                size = None
        items.append(
            {
                "name": entry.name,
                "path": rel,
                "kind": "dir" if is_dir else "file",
                "size": size,
                "language": None if is_dir else detect_language(rel),
            }
        )

    return {"dir": norm_rel, "entries": items}


def search_repo_files(repo_root: Path, query: str = "", limit: int = 80) -> list[dict[str, Any]]:
    """Search repository file paths (respecting .gitignore when git repo)."""
    root = repo_root.resolve()
    q = query.strip().lower()
    paths: list[str] = []

    if _is_git_repo(root):
        proc = _run_git(root, ["ls-files", "--cached", "--others", "--exclude-standard"])
        if proc.returncode == 0:
            paths = [line for line in proc.stdout.splitlines() if line]
    if not paths:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in ALWAYS_SKIP_DIRS)
            for name in sorted(filenames):
                full = Path(dirpath) / name
                paths.append(full.relative_to(root).as_posix())

    results: list[dict[str, Any]] = []
    for rel in paths:
        if q and q not in rel.lower():
            continue
        results.append(
            {
                "name": Path(rel).name,
                "path": rel,
                "language": detect_language(rel),
            }
        )
        if len(results) >= limit:
            break
    return results


def list_folder_files(folder: Path, *, include_ignored: bool = False, limit: int = 20_000) -> tuple[list[str], bool]:
    """List every file below a folder, relative to it, and whether the list was cut at `limit`.

    Files git ignores are left out unless `include_ignored` is set.
    """
    root = folder.resolve()
    paths: set[str] | None = None
    if not include_ignored and _is_git_repo(root):
        listed = _run_git(root, ["ls-files", "-z", "--cached", "--others", "--exclude-standard"])
        deleted = _run_git(root, ["ls-files", "-z", "--deleted"])
        if listed.returncode == 0:
            paths = set(listed.stdout.split("\0")) - set(deleted.stdout.split("\0")) - {""}
    if paths is None:
        paths = set()
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in ALWAYS_SKIP_DIRS]
            paths.update((Path(dirpath) / name).relative_to(root).as_posix() for name in filenames)
    ordered = sorted(paths)
    return ordered[:limit], len(ordered) > limit


def _decode_bytes(raw: bytes) -> tuple[str, bool, bool]:
    """Return (text, is_binary, truncated)."""
    truncated = len(raw) > MAX_FILE_BYTES
    sample = raw[:8192]
    if b"\x00" in sample:
        return "", True, truncated
    chunk = raw[:MAX_FILE_BYTES]
    text = chunk.decode("utf-8", errors="replace")
    return text, False, truncated


def read_repo_file(repo_root: Path, rel_path: str) -> dict[str, Any]:
    """Read a single source file (strictly read-only)."""
    target, norm_rel = _safe_repo_path(repo_root, rel_path)
    if not target.is_file():
        raise VaultError(f"File not found: {rel_path}")
    raw = target.read_bytes()
    content, is_binary, truncated = _decode_bytes(raw)
    line_count = 0 if is_binary else (content.count("\n") + (1 if content and not content.endswith("\n") else 0))
    return {
        "path": norm_rel,
        "language": detect_language(norm_rel),
        "content": content,
        "size": len(raw),
        "line_count": line_count,
        "binary": is_binary,
        "truncated": truncated,
    }


def _resolve_base_ref(spec: SourceSpec, base: str) -> tuple[str, str]:
    """Resolve comparison base: 'HEAD' (default) or 'tracked' (configured remote/branch)."""
    if base == "tracked":
        ref = resolve_tracked_ref(spec)
        if ref:
            return ref, f"{spec.remote}/{spec.branch}" if "/" in ref else spec.branch
    return "HEAD", "HEAD"


def _parse_numstat(output: str) -> dict[str, tuple[int, int]]:
    stats: dict[str, tuple[int, int]] = {}
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        add_s, del_s, path = parts[0], parts[1], parts[-1]
        try:
            add = int(add_s)
        except ValueError:
            add = 0
        try:
            dele = int(del_s)
        except ValueError:
            dele = 0
        prev_a, prev_d = stats.get(path, (0, 0))
        stats[path] = (prev_a + add, prev_d + dele)
    return stats


def repo_git_changes(spec: SourceSpec, base: str = "HEAD") -> dict[str, Any]:
    """Summarize working tree and branch changes for a linked source repository."""
    root = spec.path.resolve()
    if not root.is_dir():
        raise VaultError(f"Source repository path missing: {root}")

    if not _is_git_repo(root):
        return {
            "is_git_repo": False,
            "branch": None,
            "head": None,
            "tracked_branch": spec.branch,
            "base": base,
            "base_label": base,
            "changes": [],
            "total_additions": 0,
            "total_deletions": 0,
        }

    branch_proc = _run_git(root, ["rev-parse", "--abbrev-ref", "HEAD"])
    branch = branch_proc.stdout.strip() if branch_proc.returncode == 0 else None
    head_proc = _run_git(root, ["rev-parse", "--short", "HEAD"])
    head = head_proc.stdout.strip() if head_proc.returncode == 0 else None

    base_ref, base_label = _resolve_base_ref(spec, base)
    has_base = _run_git(root, ["rev-parse", "--verify", base_ref]).returncode == 0

    status_map: dict[str, dict[str, Any]] = {}

    # 1. Working tree + index status vs HEAD
    porcelain = _run_git(root, ["status", "--porcelain=v1", "-uall"])
    if porcelain.returncode == 0:
        for line in porcelain.stdout.splitlines():
            if len(line) < 4:
                continue
            xy = line[:2]
            raw_path = line[3:]
            if " -> " in raw_path:
                raw_path = raw_path.split(" -> ", 1)[1]
            raw_path = raw_path.strip().strip('"')
            x, y = xy[0], xy[1]
            untracked = xy == "??"
            staged = x not in (" ", "?")
            unstaged = y not in (" ", "?")
            if untracked:
                code = "U"
            elif "D" in (x, y):
                code = "D"
            elif "A" in (x, y):
                code = "A"
            elif "R" in (x, y):
                code = "R"
            else:
                code = "M"
            status_map[raw_path] = {
                "path": raw_path,
                "status": code,
                "staged": staged,
                "unstaged": unstaged,
                "untracked": untracked,
            }

    # 2. If comparing against tracked branch, also include committed diffs since base_ref
    if base == "tracked" and has_base:
        diff_ns = _run_git(root, ["diff", "--name-status", base_ref])
        if diff_ns.returncode == 0:
            for line in diff_ns.stdout.splitlines():
                parts = line.split("\t")
                if len(parts) < 2:
                    continue
                code = parts[0][:1]
                path = parts[-1]
                if path not in status_map:
                    status_map[path] = {
                        "path": path,
                        "status": code,
                        "staged": False,
                        "unstaged": False,
                        "untracked": False,
                    }

    # 3. Line addition/deletion counts
    numstats: dict[str, tuple[int, int]] = {}
    if has_base:
        ns_proc = _run_git(root, ["diff", "--numstat", base_ref])
        if ns_proc.returncode == 0:
            numstats = _parse_numstat(ns_proc.stdout)

    changes: list[dict[str, Any]] = []
    total_add = 0
    total_del = 0

    for path in sorted(status_map.keys()):
        info = status_map[path]
        add, dele = numstats.get(path, (0, 0))
        if info["untracked"] and add == 0:
            full = root / path
            if full.is_file():
                try:
                    raw = full.read_bytes()
                    if b"\x00" not in raw[:8192]:
                        add = raw.count(b"\n") + (1 if raw and not raw.endswith(b"\n") else 0)
                except OSError:
                    pass
        total_add += add
        total_del += dele
        changes.append(
            {
                **info,
                "additions": add,
                "deletions": dele,
                "language": detect_language(path),
            }
        )

    return {
        "is_git_repo": True,
        "branch": branch,
        "head": head,
        "tracked_branch": spec.branch,
        "base": base,
        "base_label": base_label,
        "changes": changes,
        "total_additions": total_add,
        "total_deletions": total_del,
    }


_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def repo_file_line_changes(
    spec: SourceSpec,
    rel_path: str,
    base: str = "HEAD",
    *,
    line_count: int | None = None,
) -> dict[str, Any]:
    """Compute 1-based git diff line markers (added, modified, deleted) for editor gutter highlights."""
    root = spec.path.resolve()
    target, norm_rel = _safe_repo_path(root, rel_path)
    base_ref, base_label = _resolve_base_ref(spec, base)
    empty: dict[str, Any] = {
        "added": [],
        "modified": [],
        "deleted": [],
        "base": base,
        "base_label": base_label,
    }
    if not _is_git_repo(root) or not target.is_file():
        return empty

    in_base = _run_git(root, ["cat-file", "-e", f"{base_ref}:{norm_rel}"]).returncode == 0
    if not in_base:
        if line_count is None:
            raw = target.read_bytes()
            content, is_binary, _ = _decode_bytes(raw)
            if is_binary:
                return empty
            line_count = content.count("\n") + (1 if content and not content.endswith("\n") else 0)
        return {
            "added": list(range(1, max(0, line_count) + 1)),
            "modified": [],
            "deleted": [],
            "base": base,
            "base_label": base_label,
        }

    diff_proc = _run_git(root, ["diff", "--unified=0", "--no-color", base_ref, "--", norm_rel])
    if diff_proc.returncode not in (0, 1) or not diff_proc.stdout:
        return empty

    added: set[int] = set()
    modified: set[int] = set()
    deleted: set[int] = set()

    for line in diff_proc.stdout.splitlines():
        m = _HUNK_HEADER_RE.match(line)
        if not m:
            continue
        old_count = int(m.group(2)) if m.group(2) is not None else 1
        new_start = int(m.group(3))
        new_count = int(m.group(4)) if m.group(4) is not None else 1

        if old_count == 0 and new_count > 0:
            for ln in range(new_start, new_start + new_count):
                added.add(ln)
        elif new_count == 0 and old_count > 0:
            deleted.add(max(1, new_start))
        elif old_count > 0 and new_count > 0:
            mod_count = min(old_count, new_count)
            for ln in range(new_start, new_start + mod_count):
                modified.add(ln)
            for ln in range(new_start + mod_count, new_start + new_count):
                added.add(ln)

    return {
        "added": sorted(added),
        "modified": sorted(modified),
        "deleted": sorted(deleted),
        "base": base,
        "base_label": base_label,
    }


def read_repo_diff(spec: SourceSpec, rel_path: str, base: str = "HEAD") -> dict[str, Any]:
    """Return original (from git base ref) and modified (working tree) content for Monaco DiffEditor."""
    root = spec.path.resolve()
    target, norm_rel = _safe_repo_path(root, rel_path)
    base_ref, base_label = _resolve_base_ref(spec, base)

    original = ""
    original_binary = False
    original_exists = False

    if _is_git_repo(root):
        show = _run_git(root, ["show", f"{base_ref}:{norm_rel}"], text=False)
        if show.returncode == 0:
            original_exists = True
            original, original_binary, _ = _decode_bytes(show.stdout)

    modified = ""
    modified_binary = False
    modified_exists = target.is_file()
    if modified_exists:
        modified, modified_binary, _ = _decode_bytes(target.read_bytes())

    if not original_exists and not modified_exists:
        raise VaultError(f"File not found in working tree or {base_label}: {norm_rel}")

    if not original_exists:
        status = "A"
    elif not modified_exists:
        status = "D"
    elif original != modified:
        status = "M"
    else:
        status = "clean"

    return {
        "path": norm_rel,
        "language": detect_language(norm_rel),
        "base": base,
        "base_label": base_label,
        "status": status,
        "binary": original_binary or modified_binary,
        "original": "" if (original_binary or modified_binary) else original,
        "modified": "" if (original_binary or modified_binary) else modified,
    }


def repo_revision(repo_root: Path) -> str:
    """Fast fingerprint of git HEAD, status, and dirty file mtimes for live SSE updates."""
    root = repo_root.resolve()
    if not root.is_dir():
        return ""
    hasher = hashlib.sha1()
    if _is_git_repo(root):
        head = _run_git(root, ["rev-parse", "HEAD"])
        hasher.update(head.stdout.encode("utf-8", errors="ignore"))
        status = _run_git(root, ["status", "--porcelain=v1", "-uall"])
        hasher.update(b"\nSTATUS\n")
        hasher.update(status.stdout.encode("utf-8", errors="ignore"))
        for line in status.stdout.splitlines():
            if len(line) < 4:
                continue
            raw_path = line[3:]
            if " -> " in raw_path:
                raw_path = raw_path.split(" -> ", 1)[1]
            full = root / raw_path.strip().strip('"')
            try:
                st = full.stat()
                hasher.update(f"\n{raw_path}:{st.st_mtime_ns}:{st.st_size}".encode("utf-8"))
            except OSError:
                hasher.update(f"\n{raw_path}:missing".encode("utf-8"))
    else:
        # Non-git fallback: top-level mtimes
        for entry in sorted(root.iterdir(), key=lambda p: p.name):
            if entry.name in ALWAYS_SKIP_DIRS:
                continue
            try:
                st = entry.stat()
                hasher.update(f"{entry.name}:{st.st_mtime_ns}:{st.st_size}\n".encode("utf-8"))
            except OSError:
                pass
    return hasher.hexdigest()[:16]

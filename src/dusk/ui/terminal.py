"""Interactive PTY terminal manager and vault live-reload helper for Dusk UI."""

from __future__ import annotations

import asyncio
import datetime as dt
import errno
import fcntl
import hashlib
import json
import os
import pty
import re
import shutil
import signal
import struct
import subprocess
import tempfile
import termios
import time
import unicodedata
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import delete, func, select, update

from dusk.agentcontext.launch import launch_args
from dusk.common.errors import DuskError
from dusk.common.worktrees import list_repo_worktrees
from dusk.constants import agent_guide_path, agent_log_path, get_home
from dusk.db import db_path, now_iso, session, transaction
from dusk.db.models import AgentSession, Project, ProjectSource
from dusk.registry import ProjectEntry, Registry
from dusk.settings import build_neovim_launch, resolve_neovim_binary
from dusk.vault.parser import IGNORED_PARTS


MAX_BUFFER_BYTES = 256 * 1024  # 256 KB replay buffer per terminal tab
MAX_SAVED_SESSIONS = 200

# A submitted prompt is typed in small pieces, because agents treat a large burst as a paste.
PROMPT_CHUNK_CHARS = 200
PROMPT_CHUNK_PAUSE = 0.002
PROMPT_ENTER_DELAY = 0.05
WRITE_STALL_TIMEOUT = 10.0
ENTER_NEEDS_SPACE = re.compile(r"""(\\|(^|\s)@("[^"]*"|\S+))$""")


def prompt_keystrokes(text: str) -> str:
    """Convert a prompt to what typing it would send, without the final Enter.

    Line breaks become Ctrl+J, which adds a line instead of submitting. Tabs become spaces and
    other control characters are dropped, because an agent would act on them as keys.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ").rstrip()
    keys = "".join(ch for ch in text if ch == "\n" or unicodedata.category(ch) != "Cc")
    # Right before Enter, a backslash means "new line" to Claude Code, and a file path keeps
    # OpenCode's file list open, where Enter picks from the list. A space avoids both.
    return f"{keys} " if ENTER_NEEDS_SPACE.search(keys) else keys


@dataclass(frozen=True)
class TerminalPreset:
    id: str
    label: str
    description: str
    binaries: tuple[str, ...]
    args: tuple[str, ...] = ()
    is_shell: bool = False


PRESETS: tuple[TerminalPreset, ...] = (
    TerminalPreset(
        id="agy",
        label="Antigravity (agy)",
        description="Interactive Antigravity CLI",
        binaries=("agy",),
    ),
    TerminalPreset(
        id="claude",
        label="Claude Code",
        description="Interactive Claude Code CLI",
        binaries=("claude",),
    ),
    TerminalPreset(
        id="codex",
        label="Codex",
        description="Interactive OpenAI Codex CLI",
        binaries=("codex",),
    ),
    TerminalPreset(
        id="opencode",
        label="OpenCode",
        description="Interactive OpenCode CLI",
        binaries=("opencode",),
    ),
    TerminalPreset(
        id="cursor",
        label="Cursor Agent",
        description="Interactive Cursor Agent CLI",
        binaries=("cursor-agent", "agent"),
    ),
    TerminalPreset(
        id="shell",
        label="Shell",
        description="Interactive login shell",
        binaries=(),
        is_shell=True,
    ),
)

PRESETS_BY_ID: dict[str, TerminalPreset] = {p.id: p for p in PRESETS}


def _resolve_preset_command(preset: TerminalPreset) -> tuple[str | None, list[str]]:
    if preset.is_shell:
        shell = os.environ.get("SHELL") or shutil.which("zsh") or shutil.which("bash") or "/bin/sh"
        if Path(shell).exists():
            return shell, [shell, "-l"]
        return "/bin/sh", ["/bin/sh"]
    for binary in preset.binaries:
        found = shutil.which(binary)
        if found:
            return found, [found, *preset.args]
    return None, []


def detect_terminal_presets() -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for preset in PRESETS:
        binary, _ = _resolve_preset_command(preset)
        results.append(
            {
                "id": preset.id,
                "label": preset.label,
                "description": preset.description,
                "available": binary is not None,
                "binary": binary,
                "is_shell": preset.is_shell,
            }
        )
    return results


def _cwd_candidates(entry: ProjectEntry) -> list[tuple[str, Path, str | None]]:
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
    candidates = _cwd_candidates(entry)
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


def _set_winsize(fd: int, cols: int, rows: int) -> None:
    cols = max(10, min(cols, 500))
    rows = max(4, min(rows, 200))
    winsize = struct.pack("HHHH", rows, cols, 0, 0)
    try:
        fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)
    except OSError:
        pass


# --- Saved agent sessions (the agent_sessions table of dusk.db) ----------------------
#
# Every agent or shell tab has a record. `is_open` says the tab is in the agent panel; it
# stays set when Dusk stops, so the tab comes back after a restart, and is cleared when the
# tab is closed or its program exits. Shell records are kept for that but are not listed
# among previous sessions, since a shell has nothing to resume.

DORMANT_PREFIX = "saved:"
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
# Codex prints "To continue this session, run: codex resume <id>" when it exits.
_CODEX_RESUME_RE = re.compile(rf"codex\s*resume\s*({_UUID})")
# Antigravity logs "... for conversation <id>" once a conversation is running.
_AGY_CONVERSATION_RE = re.compile(rf"for conversation ({_UUID})")
_ANSI_RE = re.compile(rb"\x1b\[[0-9;?<>=]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][0-9A-B]")
_LOG_TAIL_BYTES = 512 * 1024

# Folder labels per project, briefly cached: listing worktrees runs git for each source, and
# the agent panel asks for its tabs often.
_LABELS_TTL_SECONDS = 5.0
_labels_cache: dict[tuple[str, str], tuple[float, list[tuple[str, Path, str | None]]]] = {}


def _folder_candidates(project: str) -> list[tuple[str, Path, str | None]]:
    key = (str(db_path()), project)
    cached = _labels_cache.get(key)
    if cached and time.monotonic() - cached[0] < _LABELS_TTL_SECONDS:
        return cached[1]
    try:
        candidates = _cwd_candidates(Registry().get(project))
    except DuskError:
        candidates = []
    _labels_cache[key] = (time.monotonic(), candidates)
    return candidates


def _cwd_label(cwd: str, candidates: list[tuple[str, Path, str | None]]) -> str:
    """The folder's label now: source, source:branch or vault; else the folder's name."""
    folder = Path(cwd)
    best: tuple[str, Path] | None = None
    for label, path, _ in candidates:
        if folder == path:
            return label
        if folder.is_relative_to(path) and (best is None or len(path.parts) > len(best[1].parts)):
            best = (label, path)
    return best[0] if best else folder.name


def _project_id(s: Any, project: str) -> int | None:
    return s.scalar(select(Project.id).where(Project.slug == project))


def _record_dict(row: AgentSession, project: str, cwd_label: str) -> dict[str, Any]:
    return {
        "id": row.id,
        "project": project,
        "preset": row.preset,
        "preset_label": row.preset_label,
        "name": row.name,
        "cwd": row.cwd,
        "cwd_label": cwd_label,
        "cli_session_id": row.cli_session_id,
        "resumable": bool(row.resumable),
        "created_at": row.created_at,
        "last_used_at": row.last_used_at,
        "open": bool(row.is_open),
        "tab_order": row.tab_order,
    }


def _records(project: str, rows: Any) -> list[dict[str, Any]]:
    candidates = _folder_candidates(project)
    return [_record_dict(row, project, _cwd_label(row.cwd, candidates)) for row in rows]


def load_session_history(project: str, *, include_shells: bool = False) -> list[dict[str, Any]]:
    """Saved agent sessions for a project, most recently used first."""
    with session() as s:
        project_id = _project_id(s, project)
        if project_id is None:
            return []
        query = select(AgentSession).where(AgentSession.project_id == project_id)
        if not include_shells:
            query = query.where(AgentSession.preset != "shell")
        rows = s.scalars(query.order_by(AgentSession.last_used_at.desc())).all()
    return _records(project, rows)


def get_session_record(record_id: str) -> dict[str, Any] | None:
    with session() as s:
        found = s.execute(
            select(AgentSession, Project.slug)
            .join(Project, Project.id == AgentSession.project_id)
            .where(AgentSession.id == record_id)
        ).first()
    if found is None:
        return None
    row, project = found
    return _records(project, [row])[0]


def open_session_records(project: str) -> list[dict[str, Any]]:
    """Records whose tabs are in the agent panel, in tab order."""
    with session() as s:
        project_id = _project_id(s, project)
        if project_id is None:
            return []
        rows = s.scalars(
            select(AgentSession)
            .where(AgentSession.project_id == project_id, AgentSession.is_open)
            .order_by(AgentSession.tab_order, AgentSession.created_at)
        ).all()
    return _records(project, rows)


def record_agent_session(
    project: str,
    *,
    record_id: str,
    preset: str,
    preset_label: str,
    name: str,
    cwd: str,
    source: str | None = None,
    cli_session_id: str | None,
    resumable: bool,
) -> dict[str, Any]:
    """Save a session that has a tab open now. A tab reopened from history goes last.

    `source` is the source whose repository or worktree `cwd` is; None for the vault."""
    now = now_iso()
    with transaction() as s:
        project_id = _project_id(s, project)
        if project_id is None:
            raise DuskError(f"project {project!r} is not registered")
        source_id = (
            s.scalar(
                select(ProjectSource.id).where(
                    ProjectSource.project_id == project_id, ProjectSource.name == source
                )
            )
            if source
            else None
        )
        existing = s.get(AgentSession, record_id)
        if existing is not None and existing.is_open and existing.tab_order is not None:
            tab_order = existing.tab_order
        else:
            tab_order = (
                s.scalar(
                    select(func.max(AgentSession.tab_order)).where(
                        AgentSession.project_id == project_id, AgentSession.is_open
                    )
                )
                or 0
            ) + 1
        if existing is not None:
            if name.strip():
                existing.name = name.strip()
            existing.cwd = cwd
            existing.source_id = source_id
            existing.last_used_at = now
            existing.is_open = True
            existing.tab_order = tab_order
            if cli_session_id is not None:
                existing.cli_session_id = cli_session_id
                existing.resumable = resumable
        else:
            s.add(
                AgentSession(
                    id=record_id,
                    project_id=project_id,
                    source_id=source_id,
                    preset=preset,
                    preset_label=preset_label,
                    name=name.strip(),
                    cwd=cwd,
                    cli_session_id=cli_session_id,
                    resumable=bool(resumable and cli_session_id),
                    created_at=now,
                    last_used_at=now,
                    is_open=True,
                    tab_order=tab_order,
                )
            )
        s.flush()
        # Keep the newest records; never drop one whose tab is open.
        newest = (
            select(AgentSession.id)
            .where(AgentSession.project_id == project_id)
            .order_by(AgentSession.last_used_at.desc())
            .limit(MAX_SAVED_SESSIONS)
        )
        s.execute(
            delete(AgentSession).where(
                AgentSession.project_id == project_id,
                AgentSession.is_open.is_(False),
                AgentSession.id.not_in(newest),
            )
        )
    record = get_session_record(record_id)
    assert record is not None
    return record


def _in_project(project: str) -> Any:
    return AgentSession.project_id == select(Project.id).where(Project.slug == project).scalar_subquery()


def set_session_open(project: str, record_id: str, is_open: bool) -> bool:
    with transaction() as s:
        result = s.execute(
            update(AgentSession)
            .where(AgentSession.id == record_id, _in_project(project))
            .values(is_open=is_open)
        )
    return result.rowcount > 0


def set_cli_session_id(record_id: str, cli_session_id: str) -> None:
    with transaction() as s:
        s.execute(
            update(AgentSession)
            .where(AgentSession.id == record_id)
            .values(cli_session_id=cli_session_id, resumable=True)
        )


def rename_agent_session_record(project: str, record_id: str, new_name: str) -> dict[str, Any] | None:
    with transaction() as s:
        result = s.execute(
            update(AgentSession)
            .where(AgentSession.id == record_id, _in_project(project))
            .values(name=new_name.strip())
        )
    return get_session_record(record_id) if result.rowcount else None


def delete_agent_session_record(project: str, record_id: str) -> bool:
    with transaction() as s:
        result = s.execute(
            delete(AgentSession).where(AgentSession.id == record_id, _in_project(project))
        )
    if result.rowcount:
        agent_log_path(record_id).unlink(missing_ok=True)
        agent_guide_path(record_id).unlink(missing_ok=True)
    return result.rowcount > 0


def _read_tail(path: Path, limit: int = _LOG_TAIL_BYTES) -> str:
    try:
        with path.open("rb") as fh:
            fh.seek(max(0, path.stat().st_size - limit))
            return fh.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def _last_match(regex: re.Pattern[str], text: str) -> str | None:
    found = regex.findall(text)
    return found[-1] if found else None


def _build_agent_command(
    preset: TerminalPreset,
    binary: str,
    base_cmd: list[str],
    *,
    cwd_path: Path,
    name: str,
    cli_session_id: str | None = None,
    is_resume: bool = False,
    log_path: Path | None = None,
) -> tuple[list[str], str | None, bool]:
    """Build native CLI argv for creating or resuming an agent session.

    Returns (argv, resolved_cli_session_id, resumable).
    """
    if preset.is_shell:
        return list(base_cmd), None, False

    if preset.id == "claude":
        if is_resume and cli_session_id:
            return [binary, "--resume", cli_session_id], cli_session_id, True
        sid = cli_session_id or str(uuid.uuid4())
        cmd = [binary, "--session-id", sid]
        if name.strip():
            cmd.extend(["--name", name.strip()])
        return cmd, sid, True

    if preset.id == "cursor":
        if is_resume and cli_session_id:
            return [binary, "--resume", cli_session_id], cli_session_id, True
        try:
            proc = subprocess.run(
                [binary, "create-chat"],
                cwd=str(cwd_path),
                capture_output=True,
                text=True,
                check=False,
                timeout=4,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                chat_id = proc.stdout.strip().splitlines()[-1].strip()
                if chat_id and " " not in chat_id:
                    return [binary, "--resume", chat_id], chat_id, True
        except Exception:
            pass
        return list(base_cmd), None, False

    if preset.id == "opencode":
        sid = cli_session_id or f"ses_{uuid.uuid4().hex[:24]}"
        return [binary, "--session", sid], sid, True

    if preset.id == "agy":
        # Its own log file lets Dusk read the conversation id back (see agent_log_path).
        logging = ["--log-file", str(log_path)] if log_path else []
        if is_resume and cli_session_id:
            return [binary, "--conversation", cli_session_id, *logging], cli_session_id, True
        if is_resume:
            return [binary, "--continue", *logging], None, False
        return [*base_cmd, *logging], None, False

    if preset.id == "codex":
        if is_resume:
            if cli_session_id:
                return [binary, "resume", cli_session_id], cli_session_id, True
            return [binary, "resume", "--last"], None, False
        return list(base_cmd), None, False

    return list(base_cmd), None, False


@dataclass
class TerminalSession:
    id: str
    project: str
    preset: str
    label: str
    cwd: str
    cwd_label: str
    command: list[str]
    cols: int
    rows: int
    created_at: str
    master_fd: int
    proc: subprocess.Popen[bytes]
    loop: asyncio.AbstractEventLoop
    name: str = ""
    record_id: str | None = None
    cli_session_id: str | None = None
    socket_path: str | None = None
    # The source the session runs in, for its saved record; None for the vault.
    source: str | None = None
    alive: bool = True
    exit_code: int | None = None
    _buffer: deque[bytes] = field(default_factory=deque)
    _buffer_size: int = 0
    _subscribers: set[asyncio.Queue[bytes | None]] = field(default_factory=set)
    _closed: bool = False
    _submit_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    on_exit: Callable[["TerminalSession"], None] | None = None
    # Path of the program's side of the terminal, used to keep it open during shutdown.
    slave_path: str | None = None

    def start_reader(self) -> None:
        os.set_blocking(self.master_fd, False)
        self.loop.add_reader(self.master_fd, self._on_readable)

    def _append_buffer(self, data: bytes) -> None:
        self._buffer.append(data)
        self._buffer_size += len(data)
        while self._buffer_size > MAX_BUFFER_BYTES and self._buffer:
            dropped = self._buffer.popleft()
            self._buffer_size -= len(dropped)

    def _on_readable(self) -> None:
        if self._closed:
            return
        try:
            chunk = os.read(self.master_fd, 65536)
        except BlockingIOError:
            return
        except OSError as exc:
            if exc.errno in (errno.EIO, errno.EBADF):
                self._mark_exited()
                return
            self._mark_exited()
            return

        if not chunk:
            self._mark_exited()
            return

        self._append_buffer(chunk)
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(chunk)
            except asyncio.QueueFull:
                pass

    def drain(self) -> None:
        """Read whatever output is waiting, for when the event loop is not reading it."""
        while not self._closed:
            try:
                chunk = os.read(self.master_fd, 65536)
            except OSError:
                return
            if not chunk:
                return
            self._append_buffer(chunk)

    def output_text(self) -> str:
        """Recent output as plain text, without terminal control sequences."""
        return _ANSI_RE.sub(b"", b"".join(self._buffer)).decode("utf-8", errors="replace")

    def _mark_exited(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.loop.remove_reader(self.master_fd)
        except Exception:
            pass
        code = self.proc.poll()
        if code is None:
            try:
                code = self.proc.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                code = None
        self.alive = False
        self.exit_code = code
        try:
            os.close(self.master_fd)
        except OSError:
            pass
        if self.socket_path:
            try:
                Path(self.socket_path).unlink(missing_ok=True)
            except OSError:
                pass
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(None)
            except asyncio.QueueFull:
                pass
        if self.on_exit is not None:
            try:
                self.on_exit(self)
            except Exception:
                pass

    def subscribe(self) -> tuple[bytes, asyncio.Queue[bytes | None]]:
        replay = b"".join(self._buffer)
        queue: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=512)
        if not self.alive:
            queue.put_nowait(None)
        else:
            self._subscribers.add(queue)
        return replay, queue

    def unsubscribe(self, queue: asyncio.Queue[bytes | None]) -> None:
        self._subscribers.discard(queue)

    def write(self, data: bytes) -> None:
        if not self.alive or self._closed or not data:
            return
        view = memoryview(data)
        total = 0
        while total < len(view):
            try:
                written = os.write(self.master_fd, view[total:])
                if written <= 0:
                    break
                total += written
            except BlockingIOError:
                break
            except OSError:
                self._mark_exited()
                break

    async def write_all(self, data: bytes) -> bool:
        """Write everything, waiting while the terminal's buffer is full. False if it could not."""
        view = memoryview(data)
        deadline = self.loop.time() + WRITE_STALL_TIMEOUT
        while view:
            if not self.alive or self._closed:
                return False
            try:
                written = os.write(self.master_fd, view)
            except BlockingIOError:
                written = 0
            except OSError:
                self._mark_exited()
                return False
            if written > 0:
                view = view[written:]
                deadline = self.loop.time() + WRITE_STALL_TIMEOUT
            elif self.loop.time() > deadline:
                return False
            else:
                await asyncio.sleep(0.005)
        return True

    async def submit_prompt(self, text: str) -> bool:
        """Type a whole prompt into the agent's input and press Enter."""
        keys = prompt_keystrokes(text)
        if not keys:
            return False
        async with self._submit_lock:
            for start in range(0, len(keys), PROMPT_CHUNK_CHARS):
                if not await self.write_all(keys[start : start + PROMPT_CHUNK_CHARS].encode("utf-8")):
                    return False
                await asyncio.sleep(PROMPT_CHUNK_PAUSE)
            await asyncio.sleep(PROMPT_ENTER_DELAY)
            return await self.write_all(b"\r")

    def resize(self, cols: int, rows: int) -> None:
        if not self.alive or self._closed:
            return
        self.cols = max(10, min(cols, 500))
        self.rows = max(4, min(rows, 200))
        _set_winsize(self.master_fd, self.cols, self.rows)
        try:
            os.killpg(self.proc.pid, signal.SIGWINCH)
        except OSError:
            pass

    def close(self) -> None:
        if not self._closed:
            try:
                self.loop.remove_reader(self.master_fd)
            except Exception:
                pass
        if self.proc.poll() is None:
            for sig in (signal.SIGHUP, signal.SIGTERM):
                try:
                    os.killpg(self.proc.pid, sig)
                except OSError:
                    break
                try:
                    self.proc.wait(timeout=0.4)
                    break
                except subprocess.TimeoutExpired:
                    continue
            if self.proc.poll() is None:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except OSError:
                    pass
                try:
                    self.proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    pass
        self._mark_exited()

    def public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "project": self.project,
            "preset": self.preset,
            "label": self.label,
            "name": self.name,
            "record_id": self.record_id,
            "cli_session_id": self.cli_session_id,
            "cwd": self.cwd,
            "cwd_label": self.cwd_label,
            "cols": self.cols,
            "rows": self.rows,
            "alive": self.alive,
            "exit_code": self.exit_code,
            "created_at": self.created_at,
            "dormant": False,
        }


class TerminalManager:
    """In-memory registry of live PTY sessions for the Dusk web server."""

    def __init__(self) -> None:
        self._sessions: dict[str, TerminalSession] = {}
        self._shutting_down = False

    def list_sessions(self, project: str) -> list[dict[str, Any]]:
        """Live tabs plus tabs left open when Dusk last stopped ("dormant"), in tab order."""
        live = [
            s for s in self._sessions.values() if s.project == project and s.preset != "neovim"
        ]
        for session in live:
            if session.alive and session.preset == "agy":
                self._capture_cli_session_id(session)
        records = open_session_records(project)
        order = {record["id"]: index for index, record in enumerate(records)}
        live_records = {s.record_id for s in live}
        items: list[tuple[int, dict[str, Any]]] = [
            (order.get(s.record_id or "", len(order) + index), s.public_dict())
            for index, s in enumerate(live)
        ]
        items += [
            (order[r["id"]], self._dormant_dict(r)) for r in records if r["id"] not in live_records
        ]
        items.sort(key=lambda item: item[0])
        return [item for _, item in items]

    @staticmethod
    def _dormant_dict(record: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": f"{DORMANT_PREFIX}{record['id']}",
            "project": record["project"],
            "preset": record["preset"],
            "label": record["preset_label"],
            "name": record["name"],
            "record_id": record["id"],
            "cli_session_id": record["cli_session_id"],
            "cwd": record["cwd"],
            "cwd_label": record["cwd_label"],
            "cols": 100,
            "rows": 30,
            "alive": False,
            "exit_code": None,
            "created_at": record["created_at"],
            "dormant": True,
        }

    def _capture_cli_session_id(self, session: TerminalSession) -> None:
        """Store the conversation id Antigravity or Codex chose, once it can be read."""
        if not session.record_id:
            return
        if session.preset == "agy":
            found = _last_match(_AGY_CONVERSATION_RE, _read_tail(agent_log_path(session.record_id)))
        elif session.preset == "codex":
            found = _last_match(_CODEX_RESUME_RE, session.output_text())
        else:
            return
        if found and found != session.cli_session_id:
            session.cli_session_id = found
            set_cli_session_id(session.record_id, found)

    def _on_session_exit(self, session: TerminalSession) -> None:
        if session.preset == "neovim" or not session.record_id:
            return
        self._capture_cli_session_id(session)
        # While Dusk is stopping, tabs stay open so they come back after the restart.
        if not self._shutting_down:
            set_session_open(session.project, session.record_id, False)

    def get(self, project: str, session_id: str) -> TerminalSession | None:
        session = self._sessions.get(session_id)
        if session is None or session.project != project:
            return None
        return session

    def list_session_history(
        self,
        entry: ProjectEntry,
        *,
        cwd: str | None = None,
    ) -> list[dict[str, Any]]:
        records = load_session_history(entry.slug)
        if cwd and cwd.strip():
            cwd_path, _ = resolve_project_cwd(entry, cwd)
            target = str(cwd_path.resolve())
            records = [
                r for r in records if str(Path(str(r.get("cwd") or "")).resolve()) == target
            ]
        active_by_record: dict[str, str] = {}
        for s in self._sessions.values():
            if s.project == entry.slug and s.alive and s.record_id:
                active_by_record[s.record_id] = s.id
        out: list[dict[str, Any]] = []
        for r in records:
            item = dict(r)
            item["active_terminal_id"] = active_by_record.get(str(r.get("id") or ""))
            out.append(item)
        return out

    def rename_session(self, project: str, session_id: str, new_name: str) -> TerminalSession | None:
        session = self.get(project, session_id)
        if session is None:
            return None
        cleaned = new_name.strip()
        session.name = cleaned
        if session.record_id:
            rename_agent_session_record(project, session.record_id, cleaned)
        return session

    def create_session(
        self,
        entry: ProjectEntry,
        *,
        preset_id: str = "agy",
        cwd: str | None = None,
        cols: int = 100,
        rows: int = 30,
        name: str | None = None,
        resume_record_id: str | None = None,
        command_override: list[str] | None = None,
        label_override: str | None = None,
        extra_env: dict[str, str] | None = None,
        socket_path: str | None = None,
    ) -> TerminalSession:
        clean_name = (name or "").strip()
        new_record_id = str(uuid.uuid4())
        record_id: str | None = None
        cli_session_id: str | None = None
        resumable = False
        is_resume = False

        if resume_record_id:
            saved = get_session_record(resume_record_id)
            if saved is None or saved["project"] != entry.slug:
                raise DuskError(f"Saved agent session not found: {resume_record_id}")

            # If this saved session is already running in an open tab, reuse it directly
            for existing in self._sessions.values():
                if (
                    existing.project == entry.slug
                    and existing.record_id == resume_record_id
                    and existing.alive
                ):
                    if clean_name:
                        existing.name = clean_name
                    record_agent_session(
                        entry.slug,
                        record_id=resume_record_id,
                        preset=existing.preset,
                        preset_label=existing.label,
                        name=existing.name,
                        cwd=existing.cwd,
                        source=existing.source,
                        cli_session_id=existing.cli_session_id,
                        resumable=bool(existing.cli_session_id),
                    )
                    return existing

            preset_id = str(saved.get("preset") or preset_id)
            cwd = str(saved.get("cwd") or cwd or "")
            if not clean_name:
                clean_name = str(saved.get("name") or "").strip()
            record_id = str(saved["id"])
            cli_session_id = saved.get("cli_session_id")
            is_resume = True

        cwd_path, cwd_label, cwd_source = resolve_project_cwd_source(entry, cwd)

        if command_override:
            cmd = list(command_override)
            label = label_override or preset_id
            effective_preset = preset_id
            persist_history = False
        else:
            preset = PRESETS_BY_ID.get(preset_id)
            if preset is None:
                raise DuskError(f"Unknown terminal preset: {preset_id}")
            binary, base_cmd = _resolve_preset_command(preset)
            if not binary or not base_cmd:
                raise DuskError(f"CLI for '{preset.label}' is not installed on PATH")
            label = label_override or preset.label
            effective_preset = preset.id
            log_path = None
            if preset.id == "agy":
                log_path = agent_log_path(record_id or new_record_id)
                log_path.parent.mkdir(parents=True, exist_ok=True)
            cmd, cli_session_id, resumable = _build_agent_command(
                preset,
                binary,
                base_cmd,
                cwd_path=cwd_path,
                name=clean_name,
                cli_session_id=cli_session_id,
                is_resume=is_resume,
                log_path=log_path,
            )
            # Shells are recorded too, so their tabs come back after a restart.
            persist_history = True
            if not record_id:
                record_id = cli_session_id or new_record_id
            cmd += launch_args(preset.id, entry, cwd_path, cwd_source, agent_guide_path(record_id))

        master_fd, slave_fd = pty.openpty()
        _set_winsize(slave_fd, cols, rows)
        try:
            slave_path: str | None = os.ttyname(slave_fd)
        except OSError:
            slave_path = None

        env = os.environ.copy()
        # Strip host terminal emulator & nested-agent env vars so TUIs adapt to xterm.js cleanly
        for key in list(env.keys()):
            if (
                key
                in (
                    "TMUX",
                    "TMUX_PANE",
                    "TERM_PROGRAM",
                    "TERM_PROGRAM_VERSION",
                    "TERMINFO",
                    "ITERM_SESSION_ID",
                    "WT_SESSION",
                    "CLAUDECODE",
                )
                or key.startswith(("GHOSTTY_", "KITTY_", "WEZTERM_", "ANTIGRAVITY_"))
            ):
                env.pop(key, None)
        env["TERM"] = "xterm-256color"
        env["COLORTERM"] = "truecolor"
        env["DUSK_PROJECT"] = entry.slug
        env["DUSK_VAULT"] = str(entry.vault_path)
        env.setdefault("LANG", "en_US.UTF-8")
        if extra_env:
            env.update(extra_env)

        def _child_setup() -> None:
            os.setsid()
            try:
                fcntl.ioctl(0, termios.TIOCSCTTY, 0)
            except OSError:
                pass

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(cwd_path),
                env=env,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                close_fds=True,
                preexec_fn=_child_setup,
            )
        except Exception as exc:
            os.close(master_fd)
            os.close(slave_fd)
            raise DuskError(f"Failed to launch {label}: {exc}") from exc
        finally:
            try:
                os.close(slave_fd)
            except OSError:
                pass

        loop = asyncio.get_running_loop()
        session = TerminalSession(
            id=uuid.uuid4().hex[:12],
            project=entry.slug,
            preset=effective_preset,
            label=label,
            name=clean_name,
            record_id=record_id,
            cli_session_id=cli_session_id,
            cwd=str(cwd_path),
            cwd_label=cwd_label,
            command=cmd,
            cols=cols,
            rows=rows,
            created_at=dt.datetime.now(dt.timezone.utc).isoformat(),
            master_fd=master_fd,
            proc=proc,
            loop=loop,
            socket_path=socket_path,
            slave_path=slave_path,
            source=cwd_source,
        )
        session.on_exit = self._on_session_exit
        session.start_reader()
        self._sessions[session.id] = session

        if persist_history and record_id:
            record_agent_session(
                entry.slug,
                record_id=record_id,
                preset=effective_preset,
                preset_label=label,
                name=clean_name,
                cwd=str(cwd_path),
                source=cwd_source,
                cli_session_id=cli_session_id,
                resumable=resumable,
            )

        return session

    def open_neovim_session(
        self,
        entry: ProjectEntry,
        *,
        worktree_path: Path,
        file_path: Path | None,
        settings: dict[str, Any],
        cols: int = 120,
        rows: int = 36,
    ) -> tuple[TerminalSession, bool]:
        """Reuse an existing warm Neovim PTY for this worktree (opening file via --remote), or spawn one."""
        wt_str = str(worktree_path.resolve())
        for existing in list(self._sessions.values()):
            if (
                existing.project == entry.slug
                and existing.preset == "neovim"
                and existing.cwd == wt_str
                and existing.alive
                and existing.socket_path
                and Path(existing.socket_path).exists()
            ):
                if file_path is not None:
                    nvim_bin = resolve_neovim_binary(
                        str((settings.get("editor") or {}).get("neovim_binary") or "")
                    )
                    if nvim_bin:
                        subprocess.run(
                            [nvim_bin, "--server", existing.socket_path, "--remote", str(file_path)],
                            capture_output=True,
                            check=False,
                            timeout=3,
                        )
                return existing, True

        sock = Path(tempfile.gettempdir()) / f"dusk-nvim-{uuid.uuid4().hex[:10]}.sock"
        cmd, extra_env = build_neovim_launch(settings, socket_path=sock, file_path=file_path)
        session = self.create_session(
            entry,
            preset_id="neovim",
            cwd=wt_str,
            cols=cols,
            rows=rows,
            command_override=cmd,
            label_override="Neovim",
            extra_env=extra_env,
            socket_path=str(sock),
        )
        return session, False

    def close_session(self, project: str, session_id: str) -> bool:
        if session_id.startswith(DORMANT_PREFIX):
            return set_session_open(project, session_id[len(DORMANT_PREFIX):], False)
        session = self.get(project, session_id)
        if session is None:
            return False
        self._sessions.pop(session_id, None)
        session.close()
        return True

    def close_all(self) -> None:
        """Stop every session for shutdown, leaving their tabs open for the next start."""
        self._shutting_down = True
        # Codex prints its conversation id when it quits, so ask it to quit first.
        codex = [s for s in self._sessions.values() if s.alive and s.preset == "codex"]
        # The event loop is not reading output now, and macOS discards unread output once
        # the program's side of the terminal closes. Holding that side open keeps the last
        # lines readable; keep reading while waiting as well.
        holders: list[int] = []
        for session in codex:
            if session.slave_path:
                try:
                    holders.append(
                        os.open(session.slave_path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
                    )
                except OSError:
                    pass

        def wait(seconds: float) -> None:
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                for session in codex:
                    session.drain()
                if all(s.proc.poll() is not None for s in codex):
                    return
                time.sleep(0.05)

        for _ in range(2):
            for session in codex:
                session.write(b"\x03")
            wait(0.3)
        wait(2.5)
        for session in codex:
            session.drain()
            self._capture_cli_session_id(session)
        for fd in holders:
            try:
                os.close(fd)
            except OSError:
                pass
        for session in list(self._sessions.values()):
            try:
                session.close()
            except Exception:
                pass
        self._sessions.clear()


def vault_revision(vault_root: Path) -> str:
    """Fast fingerprint of markdown/excalidraw/config files inside a vault."""
    hasher = hashlib.sha1()
    if not vault_root.is_dir():
        return ""
    skip = set(IGNORED_PARTS) | {".git", ".obsidian", ".trash", "node_modules", "__pycache__"}
    entries: list[str] = []
    for dirpath, dirnames, filenames in os.walk(vault_root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in skip)
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            if not (name.endswith(".md") or name.endswith(".excalidraw") or name == "vault.json"):
                continue
            full = Path(dirpath) / name
            try:
                st = full.stat()
            except OSError:
                continue
            rel = full.relative_to(vault_root).as_posix()
            entries.append(f"{rel}:{st.st_mtime_ns}:{st.st_size}")
    for item in entries:
        hasher.update(item.encode("utf-8"))
        hasher.update(b"\n")
    return hasher.hexdigest()[:16]

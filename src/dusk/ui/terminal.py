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
import unicodedata
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dusk.constants import get_home
from dusk.core.parser import IGNORED_PARTS
from dusk.core.settings import build_neovim_launch, resolve_neovim_binary
from dusk.core.vault import VaultError, write_atomic
from dusk.core.worktrees import list_repo_worktrees
from dusk.registry import ProjectEntry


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


def resolve_project_cwd(entry: ProjectEntry, requested_cwd: str | None = None) -> tuple[Path, str]:
    """Resolve and validate a working directory for a project terminal session.

    Allowed targets:
    - Any linked source repository path (by source name or exact path)
    - Any git worktree associated with a linked source repository
    - The project vault path itself ("vault" or exact path)
    - Default when omitted: first existing linked source repo, else vault path.
    """
    candidates: list[tuple[str, Path]] = []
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
            candidates.append((label, wt_path))
        if root_resolved not in seen_paths:
            seen_paths.add(root_resolved)
            candidates.append((repo_name, root_resolved))

    vault_resolved = entry.vault_path.resolve()
    candidates.append(("vault", vault_resolved))

    if not requested_cwd:
        label, path = candidates[0]
        return path, label

    key = requested_cwd.strip()
    for label, path in candidates:
        if key == label or key == str(path):
            return path, label

    resolved = Path(key).expanduser().resolve()
    for label, path in candidates:
        if resolved == path or resolved.is_relative_to(path):
            return resolved, label

    raise VaultError(
        f"Working directory '{requested_cwd}' is not part of project '{entry.slug}' sources, worktrees, or vault"
    )


def _set_winsize(fd: int, cols: int, rows: int) -> None:
    cols = max(10, min(cols, 500))
    rows = max(4, min(rows, 200))
    winsize = struct.pack("HHHH", rows, cols, 0, 0)
    try:
        fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)
    except OSError:
        pass


def _agent_sessions_file(project: str) -> Path:
    return get_home() / "sessions" / f"{project}.json"


def load_session_history(project: str) -> list[dict[str, Any]]:
    """Load persisted agent session records for a project, newest first."""
    path = _agent_sessions_file(project)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items = raw.get("sessions") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        return []
    valid = [item for item in items if isinstance(item, dict) and item.get("id")]
    valid.sort(key=lambda r: str(r.get("last_used_at") or r.get("created_at") or ""), reverse=True)
    return valid


def save_session_history(project: str, records: list[dict[str, Any]]) -> None:
    path = _agent_sessions_file(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(
        records,
        key=lambda r: str(r.get("last_used_at") or r.get("created_at") or ""),
        reverse=True,
    )[:MAX_SAVED_SESSIONS]
    payload = {"version": 1, "project": project, "sessions": ordered}
    write_atomic(path, json.dumps(payload, indent=2) + "\n")


def record_agent_session(
    project: str,
    *,
    record_id: str,
    preset: str,
    preset_label: str,
    name: str,
    cwd: str,
    cwd_label: str,
    cli_session_id: str | None,
    resumable: bool,
) -> dict[str, Any]:
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    records = load_session_history(project)
    existing = next((r for r in records if r.get("id") == record_id), None)
    if existing is not None:
        if name.strip():
            existing["name"] = name.strip()
        existing["last_used_at"] = now
        existing["cwd"] = cwd
        existing["cwd_label"] = cwd_label
        if cli_session_id:
            existing["cli_session_id"] = cli_session_id
            existing["resumable"] = resumable
        record = existing
    else:
        record = {
            "id": record_id,
            "project": project,
            "preset": preset,
            "preset_label": preset_label,
            "name": name.strip(),
            "cwd": cwd,
            "cwd_label": cwd_label,
            "cli_session_id": cli_session_id,
            "resumable": bool(resumable and cli_session_id),
            "created_at": now,
            "last_used_at": now,
        }
        records.insert(0, record)
    save_session_history(project, records)
    return record


def rename_agent_session_record(project: str, record_id: str, new_name: str) -> dict[str, Any] | None:
    records = load_session_history(project)
    target = next((r for r in records if r.get("id") == record_id), None)
    if target is None:
        return None
    target["name"] = new_name.strip()
    save_session_history(project, records)
    return target


def delete_agent_session_record(project: str, record_id: str) -> bool:
    records = load_session_history(project)
    remaining = [r for r in records if r.get("id") != record_id]
    if len(remaining) == len(records):
        return False
    save_session_history(project, remaining)
    return True


def _build_agent_command(
    preset: TerminalPreset,
    binary: str,
    base_cmd: list[str],
    *,
    cwd_path: Path,
    name: str,
    cli_session_id: str | None = None,
    is_resume: bool = False,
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
        if is_resume:
            if cli_session_id:
                return [binary, "--resume", cli_session_id], cli_session_id, True
            return [binary, "--continue"], None, False
        return list(base_cmd), None, False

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
    alive: bool = True
    exit_code: int | None = None
    _buffer: deque[bytes] = field(default_factory=deque)
    _buffer_size: int = 0
    _subscribers: set[asyncio.Queue[bytes | None]] = field(default_factory=set)
    _closed: bool = False
    _submit_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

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
        }


class TerminalManager:
    """In-memory registry of live PTY sessions for the Dusk web server."""

    def __init__(self) -> None:
        self._sessions: dict[str, TerminalSession] = {}

    def list_sessions(self, project: str) -> list[dict[str, Any]]:
        return [
            s.public_dict()
            for s in self._sessions.values()
            if s.project == project and s.preset != "neovim"
        ]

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
        record_id: str | None = None
        cli_session_id: str | None = None
        resumable = False
        is_resume = False

        if resume_record_id:
            history = load_session_history(entry.slug)
            saved = next((r for r in history if r.get("id") == resume_record_id), None)
            if saved is None:
                raise VaultError(f"Saved agent session not found: {resume_record_id}")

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
                        cwd_label=existing.cwd_label,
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

        cwd_path, cwd_label = resolve_project_cwd(entry, cwd)

        if command_override:
            cmd = list(command_override)
            label = label_override or preset_id
            effective_preset = preset_id
            persist_history = False
        else:
            preset = PRESETS_BY_ID.get(preset_id)
            if preset is None:
                raise VaultError(f"Unknown terminal preset: {preset_id}")
            binary, base_cmd = _resolve_preset_command(preset)
            if not binary or not base_cmd:
                raise VaultError(f"CLI for '{preset.label}' is not installed on PATH")
            label = label_override or preset.label
            effective_preset = preset.id
            cmd, cli_session_id, resumable = _build_agent_command(
                preset,
                binary,
                base_cmd,
                cwd_path=cwd_path,
                name=clean_name,
                cli_session_id=cli_session_id,
                is_resume=is_resume,
            )
            persist_history = not preset.is_shell
            if persist_history and not record_id:
                record_id = cli_session_id or str(uuid.uuid4())

        master_fd, slave_fd = pty.openpty()
        _set_winsize(slave_fd, cols, rows)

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
            raise VaultError(f"Failed to launch {label}: {exc}") from exc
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
        )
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
                cwd_label=cwd_label,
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
        session = self.get(project, session_id)
        if session is None:
            return False
        self._sessions.pop(session_id, None)
        session.close()
        return True

    def close_all(self) -> None:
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

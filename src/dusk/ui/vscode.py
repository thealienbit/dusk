"""VS Code in the Code view: runs code-server, and serves it under Dusk's own address.

One code-server serves every project. Each worktree is open in its own window, which is an iframe
in Dusk's page.

- `VSCodeServer.start` runs code-server on a free local port, with a new secret each time.
- `proxy_http` and `proxy_websocket` forward the browser's traffic to it, and add the login.
- `open_window` and `open_file` make sure a file opens in the window of its own worktree.

This relies on how code-server 4.151.0 works inside: its login cookie, and the sockets it uses to
open files. `tests/test_vscode_editor.py` checks both against the real program.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import socket
import subprocess
import tempfile
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx
import websockets
from fastapi import HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse

from dusk.common.errors import DuskError
from dusk.common.files import write_atomic
from dusk.runtime.processes import Proc, is_same_process, process_table, terminate, with_descendants
from dusk.settings import (
    get_vscode_dir,
    load_appearance,
    load_settings,
    resolve_vscode_binary,
    vscode_env,
)

URL_PREFIX = "/api/vscode"

_COOKIE = "code-server-session"
_START_TIMEOUT = 30.0  # seconds
_WINDOW_TIMEOUT = 60.0  # seconds a window gets to load, so a failed one cannot block the next
_POLL = 0.15
_STOP_TIMEOUT = 6  # code-server gives itself 5 seconds

# Written only once, so the user can change any of these in VS Code.
_FIRST_SETTINGS = {
    # Shows typed text at once in VS Code's terminal, which matters when Dusk runs on a remote server.
    "terminal.integrated.localEchoEnabled": "on",
    "workbench.startupEditor": "none",
    # Dusk has its own agent panel. The second setting closes the empty panel the first one leaves.
    "chat.disableAIFeatures": True,
    "workbench.secondarySideBar.defaultVisibility": "hidden",
    # Without these two, VS Code's title bar would sit right below Dusk's top bar.
    "window.commandCenter": False,
    "workbench.layoutControl.enabled": False,
    # The links to forwarded ports need code-server's proxy, which Dusk turns off.
    "remote.autoForwardPorts": False,
    "extensions.ignoreRecommendations": True,
    # VS Code is in Dusk's page, so it sees whether that is light or dark, and changes with it.
    "window.autoDetectColorScheme": True,
    "workbench.preferredDarkColorTheme": "Dark Modern",  # kept up to date by _match_dark_theme
}

# The theme of VS Code that looks most like each dark theme of Dusk.
_DARK_THEMES = {"dim": "Dark Modern", "dark": "Dark 2026"}
_DARK_THEME_SETTING = re.compile(
    rf'("workbench\.preferredDarkColorTheme"\s*:\s*)"(?:{"|".join(_DARK_THEMES.values())})"'
)

# Headers that describe one connection, so they must not be passed on to the next one.
_CONNECTION_HEADERS = {
    b"connection",
    b"keep-alive",
    b"proxy-authenticate",
    b"proxy-authorization",
    b"te",
    b"trailer",
    b"transfer-encoding",
    b"upgrade",
}


class WindowLoading(DuskError):
    """The window is not ready for files yet. Trying again shortly will work."""


class WindowGone(DuskError):
    """The window was closed, never finished loading, or belongs to an earlier code-server."""


@dataclass(eq=False)
class _Server:
    proc: subprocess.Popen[bytes]
    binary: str
    port: int
    secret: str
    session_socket: Path
    record: Path
    http: httpx.AsyncClient  # to code-server's port
    sessions: httpx.AsyncClient  # to its session socket

    @property
    def alive(self) -> bool:
        return self.proc.poll() is None


@dataclass(eq=False)
class _Window:
    id: str
    folder: Path
    socket: str | None = None  # where VS Code takes requests to open a file in this window
    claim: asyncio.Task[None] | None = None
    lost_at: float | None = None


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _log_tail(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()[-1500:]
    except OSError:
        return ""


def _family(leader: int, table: dict[int, Proc]) -> set[int]:
    """code-server and its children. VS Code's terminals leave the process group."""
    return with_descendants({pid for pid, proc in table.items() if leader in (pid, proc.pgid)}, table)


def stop_leftover_servers() -> None:
    """Stop any code-server whose Dusk was killed before it could stop it."""
    records = list((get_vscode_dir() / "run").glob("*.json"))
    if not records:
        return
    table = process_table()
    for record in records:
        try:
            saved = json.loads(record.read_text(encoding="utf-8"))
            owner = (int(saved["owner"]), float(saved["owner_started"]))
            leader = (int(saved["pid"]), float(saved["started"]))
            session_socket = Path(saved["session_socket"])
        except (OSError, ValueError, KeyError, TypeError):
            record.unlink(missing_ok=True)
            continue
        if is_same_process(*owner, table):
            continue
        if is_same_process(*leader, table):
            terminate(lambda now, pid=leader[0]: _family(pid, now), _STOP_TIMEOUT, group=leader[0])
        session_socket.unlink(missing_ok=True)
        record.unlink(missing_ok=True)


def _user_settings() -> Path:
    return get_vscode_dir() / "data" / "User" / "settings.json"


def _match_dark_theme() -> None:
    """Use the dark theme that looks like Dusk's, unless the user chose another one in VS Code.

    Windows that are open do not notice. They do not have to, because Dusk's dark theme is chosen
    on its Settings page, and VS Code's windows load again after that.
    """
    path = _user_settings()
    theme = _DARK_THEMES[load_appearance()["dark_theme"] or "dim"]
    try:
        # Edited as text, because VS Code allows comments in this file
        before = path.read_text(encoding="utf-8")
        after = _DARK_THEME_SETTING.sub(rf'\g<1>"{theme}"', before)
        if after != before:
            write_atomic(path, after)
    except (OSError, UnicodeDecodeError):
        pass  # only the look is affected


class VSCodeServer:
    def __init__(self) -> None:
        self._server: _Server | None = None
        self._starting = asyncio.Lock()
        self._windows: dict[str, _Window] = {}
        # Held while a window loads. With one loading at a time, a new socket can only be its own.
        self._loading = asyncio.Lock()
        self._known_sockets: set[str] = set()
        self._claimed_sockets: set[str] = set()

    # --- Process ----------------------------------------------------------------------------

    async def start(self) -> None:
        """Start code-server if it is not running."""
        await self._running_server()

    async def _running_server(self) -> _Server:
        async with self._starting:
            if self._server and self._server.alive:
                return self._server
            await self._stop()  # clears up after one that crashed
            self._server = await self._launch()
            return self._server

    async def stop(self) -> None:
        async with self._starting:
            await self._stop()

    async def restart(self) -> None:
        async with self._starting:
            await self._stop()
            self._server = await self._launch()

    async def _stop(self) -> None:
        server, self._server = self._server, None
        for window in list(self._windows.values()):
            self.close_window(window.id)
        self._known_sockets.clear()
        self._claimed_sockets.clear()
        if server:
            await self._discard(server)

    async def _discard(self, server: _Server) -> None:
        await asyncio.to_thread(self._kill, server.proc)
        await server.http.aclose()
        await server.sessions.aclose()
        server.session_socket.unlink(missing_ok=True)
        server.record.unlink(missing_ok=True)

    @staticmethod
    def _kill(proc: subprocess.Popen[bytes]) -> None:
        # Children can outlive a code-server that crashed, so look for them either way.
        terminate(lambda table: _family(proc.pid, table), _STOP_TIMEOUT, group=proc.pid)
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass

    async def _launch(self) -> _Server:
        binary = resolve_vscode_binary(str(load_settings()["editor"].get("vscode_binary") or ""))
        if not binary:
            raise DuskError("code-server is not installed or not found on PATH")
        log = get_vscode_dir() / "server.log"
        for attempt in (1, 2):
            server = await asyncio.to_thread(self._spawn, binary, log)
            if await self._answers(server):
                return server
            await self._discard(server)
            tail = await asyncio.to_thread(_log_tail, log)
            # Another program can take the free port before code-server does
            if attempt == 1 and "EADDRINUSE" in tail:
                continue
            raise DuskError(f"code-server did not start. The end of its log ({log}):\n{tail}")
        raise AssertionError("unreachable")

    @staticmethod
    def _spawn(binary: str, log: Path) -> _Server:
        home = get_vscode_dir()
        data, extensions, run = home / "data", home / "extensions", home / "run"
        for folder in (data / "User", extensions, run):
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        user_settings = _user_settings()
        if not user_settings.exists():
            write_atomic(user_settings, json.dumps(_FIRST_SETTINGS, indent=2) + "\n")

        port = _free_port()
        # code-server compares its login cookie with this value, so knowing it is the login.
        secret = secrets.token_hex(32)
        # Not in Dusk's folder: the path of a socket can only be about 100 characters long.
        session_socket = Path(tempfile.gettempdir()) / f"dusk-vscode-{uuid.uuid4().hex[:10]}.sock"
        command = [
            binary,
            "--bind-addr", f"127.0.0.1:{port}",
            "--auth", "password",
            "--user-data-dir", str(data),
            "--extensions-dir", str(extensions),
            "--session-socket", str(session_socket),
            "--disable-telemetry",
            "--disable-update-check",
            "--ignore-last-opened",
            "--disable-proxy",  # would serve every local port under Dusk's address
        ]  # fmt: skip
        with log.open("wb") as output:
            try:
                proc = subprocess.Popen(
                    command,
                    cwd=Path.home(),
                    env={**vscode_env(), "HASHED_PASSWORD": secret},
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            except OSError as error:
                raise DuskError(f"Failed to start code-server: {error}") from error

        record = run / f"{proc.pid}.json"
        table = process_table()
        if proc.pid in table and os.getpid() in table:
            write_atomic(
                record,
                json.dumps(
                    {
                        "pid": proc.pid,
                        "started": table[proc.pid].started,
                        "owner": os.getpid(),
                        "owner_started": table[os.getpid()].started,
                        "session_socket": str(session_socket),
                    }
                ),
            )
        return _Server(
            proc=proc,
            binary=binary,
            port=port,
            secret=secret,
            session_socket=session_socket,
            record=record,
            # No timeout: VS Code holds some requests open. trust_env would send these to a web proxy.
            http=httpx.AsyncClient(
                timeout=httpx.Timeout(None, connect=5), limits=httpx.Limits(), trust_env=False
            ),
            sessions=httpx.AsyncClient(
                transport=httpx.AsyncHTTPTransport(uds=str(session_socket)), timeout=5, trust_env=False
            ),
        )

    @staticmethod
    async def _answers(server: _Server) -> bool:
        deadline = time.monotonic() + _START_TIMEOUT
        while server.alive and time.monotonic() < deadline:
            try:
                reply = await server.http.get(f"http://127.0.0.1:{server.port}/healthz", timeout=2)
                # Checking the process again rules out an answer from another program on that port
                if reply.status_code == 200 and server.alive:
                    return True
            except httpx.HTTPError:
                pass
            await asyncio.sleep(_POLL)
        return False

    # --- Windows ----------------------------------------------------------------------------

    async def open_window(self, folder: Path) -> str:
        """Register a window that is about to load `folder`, and return its id.

        Waits while another window is loading.
        """
        await self._running_server()
        await self._loading.acquire()
        try:
            server = await self._running_server()
            await asyncio.to_thread(_match_dark_theme)
            # Anything the lookup finds now belongs to an older window
            existing = await self._find_socket(server, folder)
            if existing:
                self._known_sockets.add(existing)
            window = _Window(id=uuid.uuid4().hex[:12], folder=folder)
            self._windows[window.id] = window
            window.claim = asyncio.create_task(self._claim_socket(server, window))
        except BaseException:
            self._loading.release()
            raise
        # Also runs when the task is cancelled before it starts, which a `finally` inside would not.
        window.claim.add_done_callback(lambda _task: self._loading.release())
        return window.id

    async def _claim_socket(self, server: _Server, window: _Window) -> None:
        deadline = time.monotonic() + _WINDOW_TIMEOUT
        while server.alive and time.monotonic() < deadline:
            found = await self._find_socket(server, window.folder)
            if found and found not in self._known_sockets:
                self._assign(window, found)
                return
            await asyncio.sleep(_POLL)
        self._windows.pop(window.id, None)

    def _assign(self, window: _Window, found: str) -> None:
        window.socket = found
        window.lost_at = None
        self._known_sockets.add(found)
        self._claimed_sockets.add(found)

    @staticmethod
    async def _find_socket(server: _Server, folder: Path) -> str | None:
        """The socket of the newest window that has `folder` open, or of any window if none has."""
        try:
            reply = await server.sessions.get(
                "http://code-server/session", params={"filePath": str(folder / "file")}
            )
            return reply.json().get("socketPath")
        except (httpx.HTTPError, ValueError, AttributeError):
            return None

    def close_window(self, window_id: str) -> bool:
        window = self._windows.pop(window_id, None)
        if window is None:
            return False
        if window.claim:
            window.claim.cancel()
        return True

    async def open_file(self, window_id: str, folder: Path, file: Path) -> None:
        """Open a file in a window. Raises WindowLoading or WindowGone if it cannot take one."""
        server = self._server
        window = self._windows.get(window_id)
        if server is None or not server.alive or window is None or window.folder != folder:
            raise WindowGone("This VS Code window is closed")
        if window.socket is None:
            raise WindowLoading("VS Code is still loading")
        if await self._send_file(server, window.socket, file):
            return

        # Reloading the window from inside VS Code gives it a new socket
        window.lost_at = window.lost_at or time.monotonic()
        if not self._loading.locked():
            async with self._loading:
                found = await self._find_socket(server, folder)
                if found and found not in self._claimed_sockets:
                    self._assign(window, found)
                    if await self._send_file(server, found, file):
                        return
        if window.lost_at and time.monotonic() - window.lost_at > _WINDOW_TIMEOUT:
            self.close_window(window_id)
            raise WindowGone("This VS Code window stopped answering")
        raise WindowLoading("VS Code is reloading")

    @staticmethod
    async def _send_file(server: _Server, window_socket: str, file: Path) -> bool:
        """Naming the socket is what keeps code-server from picking a window by itself."""

        def run() -> bool:
            try:
                done = subprocess.run(
                    [server.binary, "--reuse-window", str(file)],
                    env={**vscode_env(), "VSCODE_IPC_HOOK_CLI": window_socket},
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    check=False,
                    timeout=10,
                )
            except (OSError, subprocess.SubprocessError):
                return False
            return done.returncode == 0

        return await asyncio.to_thread(run)

    # --- Proxy ------------------------------------------------------------------------------

    async def proxy_http(self, request: Request) -> StreamingResponse:
        if not _is_local_host(request.headers.get("host")):
            raise HTTPException(status_code=403, detail="VS Code is only available through localhost")
        path = request.scope["raw_path"].removeprefix(URL_PREFIX.encode())
        if request.method == "GET" and path == b"/":
            require_vscode_chosen()
            try:
                server = await self._running_server()
            except DuskError as error:
                raise HTTPException(status_code=502, detail=str(error)) from error
        else:
            server = self._server
            if server is None or not server.alive:
                raise HTTPException(status_code=503, detail="VS Code is not running")

        dropped = _CONNECTION_HEADERS | {b"cookie"}
        headers = [(name, value) for name, value in request.headers.raw if name.lower() not in dropped]
        headers.append((b"cookie", f"{_COOKIE}={server.secret}".encode()))
        has_body = "content-length" in request.headers or "transfer-encoding" in request.headers
        query = request.scope["query_string"]
        upstream = httpx.Request(
            request.method,
            httpx.URL(scheme="http", host="127.0.0.1", port=server.port).copy_with(
                raw_path=path + (b"?" + query if query else b"")
            ),
            headers=headers,
            content=request.stream() if has_body else None,
        )
        try:
            reply = await server.http.send(upstream, stream=True)
        except httpx.HTTPError as error:
            raise HTTPException(status_code=502, detail="VS Code did not answer") from error

        async def body() -> AsyncIterator[bytes]:
            try:
                async for chunk in reply.aiter_raw():
                    yield chunk
            finally:
                await reply.aclose()

        response = StreamingResponse(body(), status_code=reply.status_code)
        # Raw bytes and headers: code-server compresses its files and marks them as cacheable
        dropped = _CONNECTION_HEADERS | {b"set-cookie"}
        response.raw_headers = [
            (name.lower(), value) for name, value in reply.headers.raw if name.lower() not in dropped
        ]
        return response

    async def proxy_websocket(self, browser: WebSocket) -> None:
        server = self._server
        if (
            server is None
            or not server.alive
            or not _is_local_host(browser.headers.get("host"))
            or not _is_same_address(browser.headers.get("origin"), browser.headers.get("host"))
        ):
            await browser.close(code=1008)
            return
        path = browser.scope["raw_path"].decode("ascii").removeprefix(URL_PREFIX)
        query = browser.scope["query_string"].decode("ascii")
        try:
            upstream = await websockets.connect(
                f"ws://127.0.0.1:{server.port}{path}{'?' + query if query else ''}",
                additional_headers={"Cookie": f"{_COOKIE}={server.secret}"},
                subprotocols=browser.scope.get("subprotocols") or None,
                max_size=None,
                compression=None,
                proxy=None,
                close_timeout=1,  # code-server does not always confirm, which would hold up a shutdown
            )
        except (OSError, TimeoutError, websockets.WebSocketException):
            await browser.close(code=1011)
            return

        async def to_browser() -> None:
            async for message in upstream:
                if isinstance(message, bytes):
                    await browser.send_bytes(message)
                else:
                    await browser.send_text(message)

        async def to_server() -> None:
            while (message := await browser.receive())["type"] != "websocket.disconnect":
                data = message.get("bytes")
                await upstream.send(data if data is not None else message["text"])

        try:
            await browser.accept(subprotocol=upstream.subprotocol)
            tasks = [asyncio.create_task(to_browser()), asyncio.create_task(to_server())]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            await upstream.close()
        try:
            await browser.close()
        except (RuntimeError, WebSocketDisconnect):
            pass  # the browser closed it first


def require_vscode_chosen() -> None:
    if load_settings()["editor"]["code_editor"] != "vscode":
        raise HTTPException(
            status_code=400, detail="VS Code is not the chosen editor. Select it in Dusk Settings first."
        )


def _is_local_host(host: str | None) -> bool:
    try:
        return urlparse(f"//{host or ''}").hostname in ("localhost", "127.0.0.1", "::1")
    except ValueError:
        return False


def _is_same_address(origin: str | None, host: str | None) -> bool:
    try:
        return bool(origin) and urlparse(origin).netloc.lower() == (host or "").lower()
    except ValueError:
        return False

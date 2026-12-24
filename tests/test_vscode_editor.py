"""Tests for VS Code as an editor: code-server's process, its proxy, and which window gets a file.

A small fake code-server covers most of it. The last test uses the real one, if it is installed or
DUSK_TEST_CODE_SERVER points to it.
"""

from __future__ import annotations

import asyncio
import http.server
import json
import os
import re
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin

import httpx
import pytest
import uvicorn
from alembic import command
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from dusk import settings as dusk_settings
from dusk.cli import WS_MAX_SIZE
from dusk.db import db_path
from dusk.db.engine import get_engine
from dusk.db.upgrade import alembic_config
from dusk.desktop import bundle
from dusk.registry import Registry
from dusk.runtime.processes import process_table
from dusk.scaffold import init_project
from dusk.settings import (
    detect_vscode,
    get_vscode_dir,
    load_settings,
    save_appearance,
    save_settings,
    vscode_env,
)
from dusk.ui import vscode
from dusk.ui.app import create_app

OPEN = "/api/projects/demo/vscode/open"


@pytest.fixture(autouse=True)
def dusk_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "dusk-home"
    monkeypatch.setenv("DUSK_HOME", str(home))
    return home


@pytest.fixture
def fake(tmp_path: Path) -> Path:
    """A folder with the fake code-server, chosen as the editor. It also holds what the fake noted."""
    folder = tmp_path / "fake"
    folder.mkdir()
    shutil.copy(Path(__file__).parent / "fake_code_server.py", folder / "fake.py")
    binary = folder / "code-server"
    binary.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{folder}/fake.py" "$@"\n')
    binary.chmod(0o755)
    save_settings({"editor": {"code_editor": "vscode", "vscode_binary": str(binary)}})
    return folder


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository with a worktree inside its own folder."""
    path = tmp_path / "repo"
    path.mkdir()
    for name in ("one.txt", "two.txt"):
        (path / name).write_text(name)

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
            cwd=path, check=True, capture_output=True,
        )  # fmt: skip

    git("init", "-b", "main")
    git("add", ".")
    git("commit", "-m", "first")
    git("worktree", "add", str(path / "nested"), "-b", "nested")
    return path.resolve()


@pytest.fixture
def dusk(repo: Path, fake: Path) -> Iterator[httpx.Client]:
    with run_dusk(repo) as client:
        yield client


class run_dusk:
    """A real server, because the in-process test client has no WebSocket limits or streaming."""

    def __init__(self, repo: Path) -> None:
        registry = Registry()
        init_project(
            registry, name="demo", sources={"repo": repo}, init_git=False, auto_detect_source=False
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.server = uvicorn.Server(
            uvicorn.Config(
                create_app(registry=registry), host="127.0.0.1", port=self.port,
                log_level="warning", ws_max_size=WS_MAX_SIZE, timeout_graceful_shutdown=2,
            )  # fmt: skip
        )
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self) -> httpx.Client:
        self.thread.start()
        wait_for(lambda: self.server.started)
        self.client = httpx.Client(base_url=f"http://127.0.0.1:{self.port}", timeout=30)
        return self.client

    def __exit__(self, *_: object) -> None:
        self.client.close()
        self.server.should_exit = True
        self.thread.join(timeout=20)
        assert not self.thread.is_alive()


def wait_for(check: Callable[[], object], timeout: float = 10) -> None:
    deadline = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.02)


def noted(fake: Path, name: str) -> list[str]:
    path = fake / name
    return path.read_text().split("\n")[:-1] if path.exists() else []


def new_window(dusk: httpx.Client, worktree: Path) -> str:
    reply = dusk.post(OPEN, json={"repo": "repo", "worktree": str(worktree)})
    assert reply.status_code == 200, reply.text
    return reply.json()["window"]


def load(dusk: httpx.Client, folder: Path) -> str:
    """What the browser does with a new window. Returns the window's socket."""
    return dusk.get("/api/vscode/fake/load", params={"folder": str(folder)}).json()["socket"]


def send(dusk: httpx.Client, window: str, worktree: Path, path: str) -> httpx.Response:
    return dusk.post(
        OPEN, json={"repo": "repo", "worktree": str(worktree), "path": path, "window": window}
    )


def send_when_ready(dusk: httpx.Client, window: str, worktree: Path, path: str) -> None:
    def sent() -> bool:
        reply = send(dusk, window, worktree, path)
        assert reply.status_code in (200, 409), reply.text
        return reply.status_code == 200

    wait_for(sent)


def files_by_socket(dusk: httpx.Client) -> dict[str, list[str]]:
    return {w["socket"]: w["files"] for w in dusk.get("/api/vscode/fake/windows").json()}


# --- Settings -------------------------------------------------------------------------------


def test_vscode_can_be_chosen(dusk_home: Path) -> None:
    saved = save_settings({"editor": {"code_editor": "vscode", "vscode_binary": " /opt/cs "}})
    assert saved["editor"]["code_editor"] == "vscode"
    assert saved["editor"]["neovim_enabled"] is False
    assert load_settings() == saved
    assert load_settings()["editor"]["vscode_binary"] == "/opt/cs"


def test_the_migration_keeps_saved_settings_both_ways(dusk_home: Path) -> None:
    saved = save_settings({"editor": {"code_editor": "neovim", "terminal_font_size": 17}})
    dusk_settings.save_appearance({"theme": "dark", "dark_theme": "dim"})

    def migrate(step: Callable[..., None], revision: str) -> None:
        with get_engine(db_path()).connect() as conn:
            step(alembic_config(conn), revision)
            conn.commit()

    migrate(command.downgrade, "0008")
    migrate(command.upgrade, "0009")
    assert load_settings() == saved
    assert dusk_settings.load_appearance() == {"theme": "dark", "dark_theme": "dim"}

    # An older Dusk does not know VS Code
    save_settings({"editor": {"code_editor": "vscode"}})
    migrate(command.downgrade, "0008")
    migrate(command.upgrade, "0009")
    assert load_settings()["editor"]["code_editor"] == "codemirror"


def test_detection_reports_the_version_and_a_missing_program(fake: Path) -> None:
    found = detect_vscode(str(fake / "code-server"))
    assert found == {
        "available": True, "binary": str(fake / "code-server"), "version": "code-server 4.151.0",
    }  # fmt: skip
    assert detect_vscode("/no/such/code-server")["available"] is False


def test_code_server_does_not_inherit_what_would_change_it(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("VSCODE_IPC_HOOK_CLI", "GITHUB_TOKEN", "PASSWORD", "PORT", "CODE_SERVER_COOKIE_SUFFIX"):
        monkeypatch.setenv(name, "x")
    env = vscode_env()
    assert not {"VSCODE_IPC_HOOK_CLI", "GITHUB_TOKEN", "PASSWORD", "PORT", "CODE_SERVER_COOKIE_SUFFIX"} & set(env)
    assert env["CODE_SERVER_CONFIG"].startswith(str(dusk_settings.get_vscode_dir()))
    assert env["PATH"] == os.environ["PATH"]


def test_every_way_to_start_dusk_uses_the_same_message_limit() -> None:
    assert f'"--ws-max-size", "{WS_MAX_SIZE}"' in (bundle.SHELL_DIR / "main.js").read_text()


# --- Proxy ----------------------------------------------------------------------------------


def test_the_page_opens_without_a_login_but_code_server_still_asks_for_one(
    dusk: httpx.Client, fake: Path
) -> None:
    page = dusk.get("/api/vscode/")
    assert (page.status_code, page.text) == (200, "workbench")
    port = next(iter(_listening_ports(int(noted(fake, "starts")[0]))))
    assert httpx.get(f"http://127.0.0.1:{port}/").status_code == 302


def _listening_ports(pid: int) -> set[int]:
    out = subprocess.run(
        ["lsof", "-nP", "-a", "-p", str(pid), "-iTCP", "-sTCP:LISTEN", "-Fn"], capture_output=True, text=True
    ).stdout
    return {int(line.rsplit(":", 1)[1]) for line in out.splitlines() if line.startswith("n")}


def test_requests_arrive_unchanged_except_for_cookies(dusk: httpx.Client) -> None:
    dusk.get("/api/vscode/")
    seen = dusk.post(
        "/api/vscode/echo/a%20b%2Fc?path=%2Ftmp&x=1",
        content=b"hello",
        headers={"Cookie": "dusk=private", "X-Custom": "kept"},
    ).json()
    assert (seen["method"], seen["path"], seen["query"]) == ("POST", "/echo/a%20b%2Fc", "path=%2Ftmp&x=1")
    assert seen["body"] == "hello"
    assert seen["headers"]["x-custom"] == "kept"
    assert seen["headers"]["host"] == dusk.base_url.netloc.decode()
    assert "private" not in seen["headers"]["cookie"]


def test_caching_and_compression_survive_and_cookies_do_not_come_back(dusk: httpx.Client) -> None:
    dusk.get("/api/vscode/")
    with dusk.stream("GET", "/api/vscode/asset.js") as reply:
        raw = b"".join(reply.iter_raw())
    assert reply.headers["content-encoding"] == "gzip"
    assert reply.headers["cache-control"] == "public, max-age=31536000"
    assert reply.headers["etag"] == '"abc"'
    assert "set-cookie" not in reply.headers
    assert len(raw) == int(reply.headers["content-length"]) < 1000


def test_other_hosts_and_origins_are_refused(dusk: httpx.Client) -> None:
    dusk.get("/api/vscode/")
    assert dusk.get("/api/vscode/", headers={"Host": "evil.example"}).status_code == 403
    address = dusk.base_url.netloc.decode()
    for origin in ("http://evil.example", "http://127.0.0.1:1", None):
        with pytest.raises(InvalidStatus):
            connect(f"ws://{address}/api/vscode/", origin=origin, proxy=None, close_timeout=0.2)


def test_websocket_messages_pass_both_ways_even_above_uvicorns_default_limit(dusk: httpx.Client) -> None:
    dusk.get("/api/vscode/")
    address = dusk.base_url.netloc.decode()
    big = os.urandom(17 * 1024 * 1024)
    with connect(
        f"ws://{address}/api/vscode/stable?token=a%2Fb", origin=f"http://{address}",
        max_size=None, compression=None, proxy=None,
    ) as ws:  # fmt: skip
        assert ws.recv() == "/stable?token=a%2Fb"
        for message in (b"small", big):
            ws.send(message)
            assert ws.recv(timeout=20) == message


# --- Process --------------------------------------------------------------------------------


def test_two_requests_at_once_start_one_server(dusk: httpx.Client, fake: Path) -> None:
    with ThreadPoolExecutor() as pool:
        replies = list(pool.map(lambda _: dusk.get("/api/vscode/").status_code, range(4)))
    assert replies == [200] * 4
    assert len(noted(fake, "starts")) == 1


def test_a_failed_start_reports_the_log(dusk: httpx.Client, fake: Path, repo: Path) -> None:
    (fake / "mode").write_text("broken")
    reply = dusk.post(OPEN, json={"repo": "repo"})
    assert reply.status_code == 400
    assert "something is wrong with this install" in reply.json()["detail"]
    # and it can be repaired without restarting Dusk
    (fake / "mode").write_text("")
    assert dusk.get("/api/vscode/").status_code == 200


def test_a_port_taken_by_another_program_is_retried_once(dusk: httpx.Client, fake: Path) -> None:
    (fake / "mode").write_text("port-taken-once")
    assert dusk.get("/api/vscode/").status_code == 200
    assert len(noted(fake, "starts")) == 2


def test_nothing_is_left_running_after_a_restart_or_shutdown(
    repo: Path, fake: Path, dusk_home: Path
) -> None:
    with run_dusk(repo) as dusk:
        window = new_window(dusk, repo)
        assert dusk.post("/api/vscode/restart").status_code == 200
        assert send(dusk, window, repo, "one.txt").status_code == 404  # its server is gone
        first, second = noted(fake, "starts")
        table = process_table()
        assert int(first) not in table and int(second) in table
    pids = {int(pid) for pid in noted(fake, "starts") + noted(fake, "children")}
    assert len(pids) == 4 and not pids & set(process_table())
    assert not list((dusk_home / "vscode" / "run").iterdir())


@pytest.mark.parametrize("owner_alive", [False, True])
def test_a_server_whose_dusk_was_killed_is_stopped(dusk_home: Path, owner_alive: bool) -> None:
    leftover = subprocess.Popen(["sleep", "300"], start_new_session=True)
    try:
        table = process_table()
        run = dusk_home / "vscode" / "run"
        run.mkdir(parents=True)
        record = run / "x.json"
        record.write_text(
            json.dumps(
                {
                    "pid": leftover.pid,
                    "started": table[leftover.pid].started,
                    "owner": os.getpid(),
                    # another start time: the PID now belongs to a different program
                    "owner_started": table[os.getpid()].started - (0 if owner_alive else 1000),
                    "session_socket": str(run / "none.sock"),
                }
            )
        )
        vscode.stop_leftover_servers()
        assert (leftover.pid in process_table()) is owner_alive
        assert record.exists() is owner_alive
    finally:
        leftover.kill()
        leftover.wait()


# --- Windows --------------------------------------------------------------------------------


def test_a_file_waits_for_its_window_and_never_opens_in_another(dusk: httpx.Client, repo: Path) -> None:
    nested = repo / "nested"
    parent_window = new_window(dusk, repo)
    parent_socket = load(dusk, repo)
    send_when_ready(dusk, parent_window, repo, "one.txt")

    nested_window = new_window(dusk, nested)
    for _ in range(3):  # its page has not loaded yet
        assert send(dusk, nested_window, nested, "two.txt").status_code == 409
    nested_socket = load(dusk, nested)
    send_when_ready(dusk, nested_window, nested, "two.txt")

    assert files_by_socket(dusk) == {
        parent_socket: [str(repo / "one.txt")],
        nested_socket: [str(nested / "two.txt")],
    }


def test_windows_load_one_at_a_time(dusk: httpx.Client, repo: Path) -> None:
    first = new_window(dusk, repo)
    with ThreadPoolExecutor() as pool:
        second = pool.submit(new_window, dusk, repo)
        time.sleep(0.5)
        assert not second.done()
        first_socket = load(dusk, repo)
        window = second.result(timeout=10)
    second_socket = load(dusk, repo)
    send_when_ready(dusk, first, repo, "one.txt")
    send_when_ready(dusk, window, repo, "two.txt")
    assert files_by_socket(dusk) == {
        first_socket: [str(repo / "one.txt")], second_socket: [str(repo / "two.txt")],
    }  # fmt: skip


def test_a_closed_window_takes_no_files_and_lets_the_next_one_load(dusk: httpx.Client, repo: Path) -> None:
    closed = new_window(dusk, repo)
    assert dusk.delete(f"/api/vscode/windows/{closed}").status_code == 200
    assert send(dusk, closed, repo, "one.txt").status_code == 404
    assert dusk.delete(f"/api/vscode/windows/{closed}").status_code == 404
    started = time.monotonic()
    new_window(dusk, repo)
    assert time.monotonic() - started < 5


def test_a_window_that_never_loads_gives_up(
    dusk: httpx.Client, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(vscode, "_WINDOW_TIMEOUT", 0.5)
    failed = new_window(dusk, repo)
    new_window(dusk, repo)  # waits for the failed one to give up
    assert send(dusk, failed, repo, "one.txt").status_code == 404


def test_a_window_reloaded_from_inside_vs_code_is_found_again(dusk: httpx.Client, repo: Path) -> None:
    window = new_window(dusk, repo)
    old = load(dusk, repo)
    send_when_ready(dusk, window, repo, "one.txt")
    new = dusk.get("/api/vscode/fake/reload", params={"socket": old}).json()["socket"]
    send_when_ready(dusk, window, repo, "two.txt")
    assert files_by_socket(dusk)[new] == [str(repo / "two.txt")]


def test_a_reloading_window_does_not_take_over_another_ones_socket(dusk: httpx.Client, repo: Path) -> None:
    other = new_window(dusk, repo)
    other_socket = load(dusk, repo)
    send_when_ready(dusk, other, repo, "one.txt")
    window = new_window(dusk, repo)
    socket_path = load(dusk, repo)
    send_when_ready(dusk, window, repo, "one.txt")
    Path(socket_path).unlink()  # closed, and not back yet
    assert send(dusk, window, repo, "two.txt").status_code == 409
    assert files_by_socket(dusk)[other_socket] == [str(repo / "one.txt")]


def test_a_new_window_gets_the_dark_theme_like_dusks(dusk: httpx.Client, repo: Path) -> None:
    settings = get_vscode_dir() / "data" / "User" / "settings.json"

    def theme_after(dusk_theme: str) -> str:
        save_appearance({"dark_theme": dusk_theme})
        new_window(dusk, repo)
        load(dusk, repo)
        return settings.read_text()

    assert '"workbench.preferredDarkColorTheme": "Dark 2026"' in theme_after("dark")
    # The rest of the file stays as the user left it
    edited = settings.read_text().replace("{", "{\n  // mine\n", 1)
    settings.write_text(edited)
    assert theme_after("dim") == edited.replace("Dark 2026", "Dark Modern")
    # and so does a theme the user chose in VS Code
    chosen = edited.replace("Dark 2026", "Monokai")
    settings.write_text(chosen)
    assert theme_after("dim") == theme_after("dark") == chosen


def test_bad_requests_are_refused(dusk: httpx.Client, repo: Path, tmp_path: Path) -> None:
    (tmp_path / "secret.txt").write_text("x")
    for body, message in (
        ({"repo": "repo", "path": "../secret.txt"}, "escapes"),
        ({"repo": "repo", "path": "missing.txt"}, "does not exist"),
        ({"repo": "repo", "worktree": str(tmp_path)}, "not linked"),
        ({}, "repo is required"),
    ):
        reply = dusk.post(OPEN, json=body)
        assert reply.status_code == 400 and message in reply.json()["detail"]
    window = new_window(dusk, repo)
    assert send(dusk, window, repo / "nested", "one.txt").status_code == 404  # another worktree's window

    save_settings({"editor": {"code_editor": "neovim"}})
    assert dusk.post(OPEN, json={"repo": "repo"}).status_code == 400
    assert dusk.get("/api/vscode/").status_code == 400


# --- The real code-server -------------------------------------------------------------------

REAL = os.environ.get("DUSK_TEST_CODE_SERVER") or shutil.which("code-server")


def _themes(binary: str) -> set[str]:
    """The names of the themes that come with code-server."""
    extensions = Path(binary).resolve().parents[1] / "lib" / "vscode" / "extensions"
    packages = [json.loads(p.read_text()) for p in extensions.glob("theme-*/package.json")]
    return {t.get("id") for p in packages for t in p.get("contributes", {}).get("themes", [])}


@pytest.mark.skipif(not REAL, reason="code-server is not installed")
def test_real_code_server_still_works_the_way_dusk_expects(repo: Path) -> None:
    save_settings({"editor": {"code_editor": "vscode", "vscode_binary": REAL}})
    taken: list[dict] = []

    class Window(http.server.BaseHTTPRequestHandler):
        """Stands in for a VS Code window, which needs a browser."""

        def do_POST(self) -> None:
            taken.append(json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or "{}")
                         if self.headers.get("content-length") else self._chunked())  # fmt: skip
            self.send_response(200)
            self.end_headers()

        def _chunked(self) -> dict:
            body = b""
            while size := int(self.rfile.readline(), 16):
                body += self.rfile.read(size)
                self.rfile.readline()
            return json.loads(body)

        def address_string(self) -> str:
            return "window"

        def log_message(self, *_: object) -> None:
            pass

    async def check() -> None:
        server = vscode.VSCodeServer()
        window_socket = tempfile.mktemp(prefix="dusk-test-", suffix=".sock")
        try:
            await server.start()
            running = server._server
            assert running is not None
            address = f"http://127.0.0.1:{running.port}/"
            async with httpx.AsyncClient() as browser:
                assert (await browser.get(address)).status_code == 302
                cookie = {"Cookie": f"code-server-session={running.secret}"}
                page = await browser.get(address, headers=cookie)
                assert page.status_code == 200 and "workbench" in page.text
                # VS Code ignores a setting it does not know, so a renamed one would go unnoticed
                script = re.search(r'src="([^"]+/workbench\.js)"', page.text)
                assert script, "the page no longer loads workbench.js"
                code = (await browser.get(urljoin(address, script[1]), headers=cookie)).text
                assert [name for name in vscode._FIRST_SETTINGS if f'"{name}"' not in code] == []
                assert [name for name in vscode._DARK_THEMES.values() if name not in _themes(REAL)] == []

            window = await server.open_window(repo)
            with socketserver.ThreadingUnixStreamServer(window_socket, Window) as listener:
                threading.Thread(target=listener.serve_forever, daemon=True).start()
                entry = {"workspace": {"folders": [{"uri": {"path": str(repo)}}]}, "socketPath": window_socket}
                await running.sessions.post("http://code-server/add-session", json={"entry": entry})
                for _ in range(100):
                    try:
                        await server.open_file(window, repo, repo / "one.txt")
                        break
                    except vscode.WindowLoading:
                        await asyncio.sleep(0.1)
                listener.shutdown()
            assert [request["fileURIs"] for request in taken] == [[str(repo / "one.txt")]]
        finally:
            await server.stop()
            Path(window_socket).unlink(missing_ok=True)

    asyncio.run(check())

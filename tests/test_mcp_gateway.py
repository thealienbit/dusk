"""A project's own MCP servers, from `_meta/mcp.yaml` to a tool call by an agent."""

from __future__ import annotations

import asyncio
import functools
import io
import json
import os
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time
import urllib.request
import webbrowser
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest
from mcp import Client, StdioServerParameters
from mcp_types import CallToolResult

from dusk.cli import main as cli_main
from dusk.common.errors import DuskError
from dusk.mcp.gateway import connection, manifest, secrets, servers
from dusk.mcp.gateway.login import can_log_in
from dusk.mcp.gateway.manifest import McpServerSpec, parse_manifest
from dusk.mcp.server import build_server
from dusk.registry import ProjectEntry, Registry
from dusk.scaffold import init_project

UPSTREAM = str(Path(__file__).with_name("upstream_mcp_server.py"))


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ProjectEntry:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    init_project(Registry(), name="demo", sources={"app": repo}, init_git=False, auto_detect_source=False)
    return Registry().get("demo")


@pytest.fixture
def starts(tmp_path: Path) -> Callable[[], list[int]]:
    """The process id of every start of the stdio server."""
    path = tmp_path / "starts"
    return lambda: [int(line) for line in path.read_text().split()] if path.exists() else []


def _write(project: ProjectEntry, text: str) -> None:
    manifest.manifest_path(project.vault_path).write_text(text, encoding="utf-8")


def _spec(tmp_path: Path, name: str = "tickets", **env: str) -> McpServerSpec:
    return McpServerSpec(
        name=name,
        command=sys.executable,
        args=[UPSTREAM],
        env={"STARTS": str(tmp_path / "starts"), "EXTRA": str(tmp_path / "extra"), **env},
        hide=["drop_table"],
    )


def _approved(project: ProjectEntry, spec: McpServerSpec) -> None:
    servers.add_server(project, spec)
    servers.approve(project, spec)


def _talk(
    project: ProjectEntry, talk: Callable[[Client], Coroutine[Any, Any, Any]], mode: str = "auto", **options: Any
) -> Any:
    async def run() -> Any:
        async with Client(build_server(project=project), mode=mode, **options) as agent:
            return await talk(agent)

    return asyncio.run(run())


def _text(result: CallToolResult) -> str:
    return "".join(block.text for block in result.content)


def _alive(pid: int) -> bool:
    return subprocess.run(["kill", "-0", str(pid)], capture_output=True).returncode == 0


def _wait_until(condition: Callable[[], bool], seconds: float = 10) -> bool:
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


# --- _meta/mcp.yaml


@pytest.mark.parametrize(
    ("entry", "problem"),
    [
        ("{}", "needs either"),
        ("{url: 'https://x.dev', command: npx}", "not both"),
        ("{url: 'ftp://x.dev'}", "http"),
        ("{url: 'https://x.dev', args: [a]}", "only work with `command`"),
        ("{command: npx, headers: {A: b}}", "only works with `url`"),
        ("{command: npx, hidden: [a]}", "unknown setting hidden"),
        ("{command: npx, env: {DEBUG: yes}}", "put quotes"),
        ("{command: npx, args: '-y'}", "must be a list"),
        ("{command: npx, args: ['${MY-KEY}']}", "a secret must be written"),
        ("npx", "must be a mapping"),
    ],
)
def test_a_wrong_entry_is_reported_and_the_others_still_work(entry: str, problem: str) -> None:
    parsed = parse_manifest(f"servers:\n  bad: {entry}\n  good: {{command: npx, env: {{PORT: 1}}}}\n")
    assert problem in parsed.errors["bad"]
    assert parsed.servers["good"].env == {"PORT": "1"}


@pytest.mark.parametrize("name", ["a__b", "Tickets", "a b", "a_", "-a", ""])
def test_names_that_would_break_tool_names_are_refused(name: str) -> None:
    assert parse_manifest(json.dumps({"servers": {name: {"command": "npx"}}})).errors


def test_every_setting_needs_a_new_approval_when_it_changes() -> None:
    web = McpServerSpec(name="a", url="https://x.dev", headers={"A": "b"}, hide=["drop"])
    local = McpServerSpec(name="a", command="npx", args=["b"], env={"C": "d"})
    changed = [
        McpServerSpec(name="a", url="https://y.dev", headers={"A": "b"}, hide=["drop"]),
        McpServerSpec(name="a", url="https://x.dev", headers={"A": "c"}, hide=["drop"]),
        McpServerSpec(name="a", url="https://x.dev", headers={"A": "b"}),
        McpServerSpec(name="a", command="npx", args=["c"], env={"C": "d"}),
        McpServerSpec(name="a", command="npx", args=["b"], env={"C": "e"}),
    ]
    assert len({spec.fingerprint for spec in [web, local, *changed]}) == 7


def test_editing_keeps_comments_and_layout(project: ProjectEntry) -> None:
    before = (
        "# Ask Dana before changing this\nversion: 1\nservers:\n"
        "    # used by support\n    tickets: {url: 'https://x.dev'}  # hosted\n\n    # local only\n"
        "    database:\n        command: npx\n        args:\n        - db\n\n# the end\n"
    )
    _write(project, before)
    servers.add_server(project, McpServerSpec(name="search", command="uvx", args=["find", "a: b"], hide=["x"]))
    path = manifest.manifest_path(project.vault_path)
    assert path.read_text() == before.replace(
        "        - db\n",
        "        - db\n    search:\n      command: uvx\n      args: [find, 'a: b']\n      hide: [x]\n",
    )
    servers.remove_server(project, "search")
    assert path.read_text() == before
    servers.remove_server(project, "tickets")
    assert path.read_text() == before.replace("    tickets: {url: 'https://x.dev'}  # hosted\n", "")


@pytest.mark.parametrize("before", ["", "version: 1\n", "version: 1\nservers:\n", "servers: {}", "servers:\n# none\n"])
def test_the_first_server_can_be_added_and_removed(project: ProjectEntry, before: str) -> None:
    if before:
        _write(project, before)
    spec = McpServerSpec(name="tickets", url="https://x.dev", headers={"Authorization": "Bearer ${TOKEN}"})
    servers.add_server(project, spec)
    assert manifest.load_manifest(project.vault_path).servers == {"tickets": spec}
    with pytest.raises(DuskError, match="already has"):
        servers.add_server(project, spec)
    servers.remove_server(project, "tickets")
    assert manifest.load_manifest(project.vault_path).servers == {}


def test_a_layout_that_cannot_be_edited_is_left_alone(project: ProjectEntry) -> None:
    before = "servers: {a: {command: npx},\n  b: {command: npx}}\n"
    _write(project, before)
    with pytest.raises(DuskError, match="by hand"):
        servers.add_server(project, McpServerSpec(name="c", command="npx"))
    assert manifest.manifest_path(project.vault_path).read_text() == before


# --- secrets


@pytest.mark.parametrize("value", ["abc", "a=b#c", 'say "hi"', '"quoted"', "'quoted'", " spaced ", "two\nlines", "é$x"])
def test_secrets_are_kept_as_entered_and_private(project: ProjectEntry, value: str) -> None:
    path = secrets.secrets_path("demo")
    secrets.set_secret("demo", "OTHER", "1")
    path.write_text("# mine\n" + path.read_text())
    secrets.set_secret("demo", "TOKEN", "old")
    secrets.set_secret("demo", "TOKEN", value)
    assert secrets.read_secrets("demo") == {"OTHER": "1", "TOKEN": value}
    assert path.read_text().startswith("# mine\n")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    secrets.remove_secret("demo", "TOKEN")
    assert secrets.read_secrets("demo") == {"OTHER": "1"}


# --- approval


def test_a_server_is_off_until_its_exact_settings_are_approved(project: ProjectEntry, tmp_path: Path) -> None:
    spec = _spec(tmp_path, TOKEN="${TICKETS_TOKEN}")
    servers.add_server(project, spec)

    def status() -> str:
        return servers.list_servers(project)[0].status

    assert status() == "missing secret"
    with pytest.raises(DuskError, match="dusk mcp secret TICKETS_TOKEN -p demo"):
        servers.approve(project, spec)
    secrets.set_secret("demo", "TICKETS_TOKEN", "s3cret")
    assert status() == "not approved"
    with pytest.raises(DuskError, match="not approved"):
        servers.check(project, "tickets")
    assert "tickets__search" in servers.approve(project, spec).tools
    assert status() == "ready"

    # Someone else's change arrives with `dusk pull`.
    path = manifest.manifest_path(project.vault_path)
    path.write_text(path.read_text().replace("hide: [drop_table]", "hide: []"))
    assert status() == "changed"

    async def tools(agent: Client) -> tuple[list[str], str]:
        return [tool.name for tool in (await agent.list_tools()).tools], agent.instructions or ""

    names, instructions = _talk(project, tools)
    assert len(names) == 26
    assert "dusk mcp approve tickets -p demo" in instructions


def test_a_server_that_does_not_work_is_not_approved(project: ProjectEntry) -> None:
    spec = McpServerSpec(name="gone", command="no-such-command")
    servers.add_server(project, spec)
    with pytest.raises(DuskError, match="'no-such-command' was not found"):
        servers.approve(project, spec)
    assert servers.list_servers(project)[0].status == "not approved"


def test_tools_agents_cannot_use_are_left_out_with_a_note() -> None:
    spec = McpServerSpec(name="tickets", command="npx", hide=["drop", "dorp"])
    visible, notes = servers.visible_tools(spec, [{"name": n} for n in ("ok", "drop", "a b", "x" * 50)])
    assert list(visible) == ["tickets__ok"]
    assert ["a b" in notes[0], "too long" in notes[1], "'dorp'" in notes[2], len(notes)] == [True, True, True, 3]


# --- agents


@pytest.mark.parametrize("mode", ["legacy", "auto"])
def test_agents_use_the_projects_tools_next_to_dusks(
    project: ProjectEntry, tmp_path: Path, starts: Callable[[], list[int]], mode: str
) -> None:
    secrets.set_secret("demo", "TICKETS_TOKEN", "s3cret")
    _approved(project, _spec(tmp_path, TOKEN="${TICKETS_TOKEN}"))
    before = len(starts())
    progress: list[tuple[float, float | None, str | None]] = []

    async def note_progress(*step: Any) -> None:
        progress.append(step)

    async def talk(agent: Client) -> None:
        assert "Search before you change anything." in (agent.instructions or "")
        tools = {tool.name: tool for tool in (await agent.list_tools()).tools}
        assert len(tools) == 26 + 7
        assert "tickets__drop_table" not in tools
        assert tools["tickets__search"].annotations.read_only_hint is True
        assert len(starts()) == before  # listing starts nothing

        results = await asyncio.gather(*(agent.call_tool("tickets__search", {"text": str(n)}) for n in range(5)))
        assert [_text(r).split()[1] for r in results] == ["0", "1", "2", "3", "4"]
        assert len(starts()) == before + 1

        assert _text(await agent.call_tool("tickets__token", {})) == "s3cret"
        numbers = await agent.call_tool("tickets__numbers", {})
        assert json.loads(_text(numbers)) == [1, 2]
        failed = await agent.call_tool("tickets__fail", {})
        assert failed.is_error and "no such ticket" in _text(failed)
        await agent.call_tool("tickets__steps", {}, progress_callback=note_progress)
        assert progress == [(1, 2, "half way")]

        for hidden in ("tickets__drop_table", "drop_table"):
            refused = await agent.call_tool(hidden, {})
            assert refused.is_error and "Unknown tool" in _text(refused)

        order = []

        async def call(tool: str) -> None:
            await agent.call_tool(tool, {})
            order.append(tool)

        await asyncio.gather(call("tickets__slow"), call("list_projects"))
        assert order == ["list_projects", "tickets__slow"]

    _talk(project, talk, mode)
    assert _wait_until(lambda: not any(_alive(pid) for pid in starts()))


def test_a_crashed_server_is_started_again_on_the_next_call(
    project: ProjectEntry, tmp_path: Path, starts: Callable[[], list[int]]
) -> None:
    _approved(project, _spec(tmp_path))

    async def talk(agent: Client) -> None:
        crashed = await agent.call_tool("tickets__crash", {})
        assert crashed.is_error and "may or may not have finished" in _text(crashed)
        assert not (await agent.call_tool("tickets__search", {"text": "a"})).is_error
        os.kill(starts()[-1], signal.SIGKILL)
        await asyncio.sleep(0.2)
        results = [await agent.call_tool("tickets__search", {"text": "a"}) for _ in range(2)]
        assert [r.is_error for r in results] == [True, False]

    _talk(project, talk)
    assert len(starts()) == 4  # approve, then three runs


@pytest.mark.parametrize("mode", ["legacy", "auto"])
def test_a_changed_tool_list_is_saved_and_announced(project: ProjectEntry, tmp_path: Path, mode: str) -> None:
    _approved(project, _spec(tmp_path))
    (tmp_path / "extra").touch()
    heard = []

    async def listen(message: Any) -> None:
        heard.append(type(message).__name__)

    async def talk(agent: Client) -> None:
        names = {tool.name for tool in (await agent.list_tools()).tools}
        assert "tickets__added_later" not in names
        await agent.call_tool("tickets__search", {"text": "a"})
        names = {tool.name for tool in (await agent.list_tools(cache_mode="bypass")).tools}
        assert "tickets__added_later" in names
        assert _text(await agent.call_tool("tickets__added_later", {})) == "new"

    _talk(project, talk, mode, message_handler=listen)
    if mode == "legacy":
        assert "ToolListChangedNotification" in heard
    assert "tickets__added_later" in servers.list_servers(project)[0].tools


def test_a_server_that_never_answers_is_stopped(
    project: ProjectEntry, tmp_path: Path, starts: Callable[[], list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connection, "START_TIMEOUT", 1)
    with pytest.raises(DuskError, match="did not answer within 1 seconds"):
        servers.approve(project, _spec(tmp_path, HANG="1"))
    assert len(starts()) == 1 and not _alive(starts()[0])


def test_servers_stop_when_the_agent_disconnects(
    project: ProjectEntry, tmp_path: Path, starts: Callable[[], list[int]]
) -> None:
    _approved(project, _spec(tmp_path))

    async def run() -> None:
        async with Client(build_server(project=project)) as agent:
            await agent.call_tool("tickets__search", {"text": "a"})
            assert _alive(starts()[-1])
        # Checked before the event loop ends, which would stop them too.
        assert not _alive(starts()[-1])

    asyncio.run(run())


# --- HTTP servers


def test_errors_do_not_show_secrets(project: ProjectEntry) -> None:
    secrets.set_secret("demo", "TOKEN", "s3cret")
    spec = McpServerSpec(name="tickets", url="http://127.0.0.1:${TOKEN}/mcp", headers={"Authorization": "x"})
    with pytest.raises(DuskError, match=r"\*\*\*") as failed:
        servers.approve(project, spec)
    assert "s3cret" not in str(failed.value)


@pytest.fixture
def http_server() -> Any:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    running: list[subprocess.Popen[bytes]] = []

    def stop() -> None:
        while running:
            process = running.pop()
            process.kill()
            process.wait()

    def start(**env: str) -> str:
        env = env or {"TOKEN": "s3cret"}
        running.append(subprocess.Popen([sys.executable, UPSTREAM, str(port)], env={**os.environ, **env}))

        def listening() -> bool:
            with socket.socket() as client:
                return client.connect_ex(("127.0.0.1", port)) == 0

        assert _wait_until(listening)
        return f"http://127.0.0.1:{port}/mcp"

    start.stop = stop  # type: ignore[attr-defined]
    start.url = f"http://127.0.0.1:{port}/mcp"  # type: ignore[attr-defined]
    yield start
    stop()


def test_a_call_refused_for_a_lost_session_is_repeated(
    project: ProjectEntry, http_server: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Only servers on older protocols have sessions.
    monkeypatch.setattr(connection, "Client", functools.partial(Client, mode="legacy"))
    spec = McpServerSpec(name="tickets", url=http_server(), headers={"Authorization": "Bearer ${TOKEN}"})
    secrets.set_secret("demo", "TOKEN", "s3cret")
    _approved(project, spec)

    async def talk(agent: Client) -> None:
        assert _text(await agent.call_tool("tickets__token", {})) == "s3cret"
        http_server.stop()
        http_server()
        assert _text(await agent.call_tool("tickets__token", {})) == "s3cret"

    _talk(project, talk)


def test_an_http_server_gets_its_token_and_survives_a_restart(project: ProjectEntry, http_server: Any) -> None:
    spec = McpServerSpec(
        name="tickets", url=http_server(), headers={"Authorization": "Bearer ${TOKEN}"}, hide=["drop_table"]
    )
    servers.add_server(project, spec)
    secrets.set_secret("demo", "TOKEN", "wr0ng")
    with pytest.raises(DuskError, match=r"HTTP 401") as refused:
        servers.approve(project, spec)
    assert "wr0ng" not in str(refused.value)
    secrets.set_secret("demo", "TOKEN", "s3cret")
    servers.approve(project, spec)

    async def talk(agent: Client) -> None:
        assert _text(await agent.call_tool("tickets__token", {})) == "s3cret"
        http_server.stop()
        down = await agent.call_tool("tickets__token", {})
        assert down.is_error and "tickets" in _text(down)
        still_down = await agent.call_tool("tickets__token", {})
        assert still_down.is_error and "could not be reached" in _text(still_down)
        assert not (await agent.call_tool("list_projects", {})).is_error
        http_server()
        assert _text(await agent.call_tool("tickets__token", {})) == "s3cret"

    _talk(project, talk)


# --- logins


@pytest.fixture
def browser(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Stands in for the user's browser, and allows every login. Lists the pages opened."""
    opened: list[str] = []

    def open_page(url: str) -> bool:
        opened.append(url)
        urllib.request.urlopen(url, timeout=10).read()
        return True

    monkeypatch.setattr(webbrowser, "open", open_page)
    return opened


@pytest.fixture
def events(tmp_path: Path) -> Callable[[], list[str]]:
    path = tmp_path / "events"
    path.touch()
    return lambda: path.read_text().splitlines()


def _tickets(url: str) -> McpServerSpec:
    return McpServerSpec(name="tickets", url=url, hide=["drop_table"])


def test_approve_logs_in_and_agents_use_that_login(
    project: ProjectEntry, tmp_path: Path, http_server: Any, browser: list[str], events: Callable[[], list[str]]
) -> None:
    url = http_server(EVENTS=str(tmp_path / "events"))
    _approved(project, _tickets(url))
    assert events()[0] == "register Dusk" and len(browser) == 1
    saved = Path(os.environ["DUSK_HOME"], "mcp", "oauth.sqlite3")
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600

    async def talk(agent: Client) -> None:
        assert not (await agent.call_tool("tickets__search", {"text": "a"})).is_error
        # The service forgets every login while the agent is running.
        http_server.stop()
        http_server(EVENTS=str(tmp_path / "events"))
        lost = await agent.call_tool("tickets__search", {"text": "a"})
        assert lost.is_error and "dusk mcp login tickets -p demo" in _text(lost)
        assert len(browser) == 1  # an agent never opens the browser
        assert servers.list_servers(project)[0].status == "login needed"
        await asyncio.to_thread(servers.log_in, project, "tickets")
        assert not (await agent.call_tool("tickets__search", {"text": "a"})).is_error

    _talk(project, talk)
    assert len(browser) == 2
    assert servers.list_servers(project)[0].status == "ready"


def test_a_session_started_with_an_expired_login_still_has_the_tools(
    project: ProjectEntry, tmp_path: Path, http_server: Any, browser: list[str], events: Callable[[], list[str]]
) -> None:
    _approved(project, _tickets(http_server(EVENTS=str(tmp_path / "events"))))
    http_server.stop()
    http_server(EVENTS=str(tmp_path / "events"))
    with pytest.raises(DuskError, match="log in"):
        servers.check(project, "tickets")

    async def talk(agent: Client) -> None:
        assert "tickets__search" in {tool.name for tool in (await agent.list_tools()).tools}
        assert "but first run `dusk mcp login tickets -p demo`" in (agent.instructions or "")

    _talk(project, talk)


def test_an_expired_token_is_renewed_once_for_all_agents(
    project: ProjectEntry, tmp_path: Path, http_server: Any, browser: list[str], events: Callable[[], list[str]]
) -> None:
    _approved(project, _tickets(http_server(EVENTS=str(tmp_path / "events"), TTL="3")))
    time.sleep(3.2)
    before = events().count("refresh")

    async def one() -> bool:
        async with Client(build_server(project=project)) as agent:
            return bool((await agent.call_tool("tickets__search", {"text": "a"})).is_error)

    async def all_at_once() -> list[bool]:
        return await asyncio.gather(*(one() for _ in range(4)))

    assert asyncio.run(all_at_once()) == [False] * 4
    assert events().count("refresh") == before + 1 and len(browser) == 1


def test_each_project_has_its_own_login(
    project: ProjectEntry, tmp_path: Path, http_server: Any, browser: list[str], events: Callable[[], list[str]]
) -> None:
    init_project(Registry(), name="other", init_git=False, auto_detect_source=False)
    other = Registry().get("other")
    spec = _tickets(http_server(EVENTS=str(tmp_path / "events")))
    _approved(project, spec)
    _approved(other, spec)
    assert len(browser) == 2
    # log_out and remove_server both delete only this project's login
    servers.remove_server(other, "tickets")
    assert servers.list_servers(project)[0].status == "ready"
    with pytest.raises(DuskError, match="no saved login"):
        servers.add_server(other, spec)
        servers.log_out(other, "tickets")


def test_logout_cancels_the_login_and_turns_the_tools_off(
    project: ProjectEntry, tmp_path: Path, http_server: Any, browser: list[str], events: Callable[[], list[str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    _approved(project, _tickets(http_server(EVENTS=str(tmp_path / "events"))))
    assert cli_main(["mcp", "login", "tickets", "-p", "demo"]) == 0
    assert len(browser) == 2
    assert cli_main(["mcp", "logout", "tickets", "-p", "demo"]) == 0
    assert "revoke" in events() and "did not confirm" not in capsys.readouterr().out
    assert servers.list_servers(project)[0].status == "not approved"
    assert b"access-" not in Path(os.environ["DUSK_HOME"], "mcp", "oauth.sqlite3").read_bytes()


def test_more_permissions_are_asked_for_by_name(
    project: ProjectEntry, tmp_path: Path, http_server: Any, browser: list[str], events: Callable[[], list[str]]
) -> None:
    _approved(project, _tickets(http_server(EVENTS=str(tmp_path / "events"))))
    before = len(events())
    servers.log_in(project, "tickets", ["write"])
    assert "write" in next(event for event in events()[before:] if event.startswith("login")).split()


def test_the_agent_is_told_which_permissions_are_missing(
    project: ProjectEntry, tmp_path: Path, http_server: Any, browser: list[str], events: Callable[[], list[str]]
) -> None:
    http_server(EVENTS=str(tmp_path / "events"))
    spec = _tickets(http_server.url)
    _approved(project, spec)
    (tmp_path / "events").write_text("")
    http_server.stop()
    http_server(EVENTS=str(tmp_path / "events"), STEP_UP="1")

    async def talk(agent: Client) -> None:
        refused = await agent.call_tool("tickets__search", {"text": "a"})
        assert "more permissions" in _text(refused) and "--scope write" in _text(refused)

    _talk(project, talk)


@pytest.mark.parametrize(
    ("env", "problem"), [({"DENY": "1"}, "not completed"), ({"NO_SIGN_UP": "1"}, "put that in `headers`")]
)
def test_a_login_that_fails_says_why(
    project: ProjectEntry, tmp_path: Path, http_server: Any, browser: list[str],
    events: Callable[[], list[str]], env: dict[str, str], problem: str,
) -> None:
    spec = _tickets(http_server(EVENTS=str(tmp_path / "events"), **env))
    servers.add_server(project, spec)
    with pytest.raises(DuskError, match=problem):
        servers.approve(project, spec)
    assert servers.list_servers(project)[0].status == "not approved"


def test_a_server_that_wants_a_key_does_not_open_the_browser(
    project: ProjectEntry, http_server: Any, browser: list[str]
) -> None:
    with pytest.raises(DuskError, match="API key or access token"):
        servers.approve(project, _tickets(http_server()))
    assert browser == []


def test_a_public_server_needs_no_login(project: ProjectEntry, http_server: Any, browser: list[str]) -> None:
    _approved(project, _tickets(http_server(PUBLIC="1")))
    with pytest.raises(DuskError, match="works without a login"):
        servers.log_in(project, "tickets")
    assert browser == []


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        (McpServerSpec(name="a", url="https://x.dev/mcp"), True),
        (McpServerSpec(name="a", url="http://localhost:1/mcp"), True),
        (McpServerSpec(name="a", url="http://[::1]:1/mcp"), True),
        (McpServerSpec(name="a", url="http://192.168.1.5/mcp"), False),
        (McpServerSpec(name="a", url="https://x.dev/mcp", headers={"authorization": "Bearer x"}), False),
        (McpServerSpec(name="a", command="npx"), False),
    ],
)
def test_which_servers_can_get_a_login(spec: McpServerSpec, expected: bool) -> None:
    assert can_log_in(spec) is expected


# --- Dusk's own tools never depend on these servers


@pytest.mark.parametrize("problem", ["bad yaml", "bad entry", "bad secrets", "bad database"])
def test_dusks_tools_work_whatever_is_wrong(project: ProjectEntry, problem: str) -> None:
    _write(project, "servers:\n  tickets: {command: npx, args: ['${TOKEN}']}\n")
    if problem == "bad yaml":
        _write(project, "servers: [")
    elif problem == "bad entry":
        _write(project, "servers: {tickets: {}}")
    elif problem == "bad secrets":
        secrets.set_secret("demo", "TOKEN", "x")
        secrets.secrets_path("demo").write_text('TOKEN="x')
    else:
        _break_database()

    async def talk(agent: Client) -> None:
        assert len((await agent.list_tools()).tools) == 26
        assert "unavailable" in (agent.instructions or "")
        if problem != "bad database":  # projects are in the database too
            assert not (await agent.call_tool("select_project", {"project": "demo"})).is_error

    _talk(project, talk)


def _break_database() -> None:
    for path in Path(os.environ["DUSK_HOME"]).glob("dusk.db*"):
        path.unlink()
    Path(os.environ["DUSK_HOME"], "dusk.db").write_text("not a database, just some text" * 50)


def test_dusk_mcp_starts_without_a_readable_database(project: ProjectEntry) -> None:
    _break_database()
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "dusk.cli", "mcp"],
        env={"DUSK_HOME": os.environ["DUSK_HOME"], "PYTHONPATH": str(Path(__file__).parents[1] / "src")},
        cwd=project.sources["app"],
    )

    async def count() -> int:
        async with Client(server) as agent:
            return len((await agent.list_tools()).tools)

    assert asyncio.run(count()) == 26


def test_a_project_without_its_vault_is_not_selected(project: ProjectEntry) -> None:
    shutil.rmtree(project.vault_path)

    async def talk(agent: Client) -> None:
        assert "is already" not in (agent.instructions or "")
        assert (await agent.call_tool("project_status", {})).is_error

    _talk(project, talk)


def test_removing_a_project_removes_its_approvals(project: ProjectEntry, tmp_path: Path) -> None:
    _approved(project, _spec(tmp_path))
    Registry().remove("demo")
    Registry().upsert(project)
    assert servers.list_servers(Registry().get("demo"))[0].status == "not approved"


def test_dusk_mcp_finds_the_project_from_the_folder(
    project: ProjectEntry, tmp_path: Path, starts: Callable[[], list[int]]
) -> None:
    _approved(project, _spec(tmp_path))
    folder = project.sources["app"] / "src"
    folder.mkdir()

    async def names(cwd: Path, *args: str) -> set[str]:
        server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "dusk.cli", "mcp", *args],
            env={"DUSK_HOME": os.environ["DUSK_HOME"], "PYTHONPATH": str(Path(__file__).parents[1] / "src")},
            cwd=cwd,
        )
        async with Client(server) as agent:
            found = {tool.name for tool in (await agent.list_tools()).tools}
            if "tickets__search" in found:
                where = _text(await agent.call_tool("tickets__search", {"text": "x"}))
                assert where.endswith(str(cwd.resolve()))
            return found

    async def all_names() -> list[set[str]]:
        return await asyncio.gather(names(folder), names(tmp_path), names(tmp_path, "--project", "demo"))

    async def start(cwd: Path) -> tuple[str, bool]:
        server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "dusk.cli", "mcp"],
            env={"DUSK_HOME": os.environ["DUSK_HOME"], "PYTHONPATH": str(Path(__file__).parents[1] / "src")},
            cwd=cwd,
        )
        async with Client(server) as agent:
            return agent.instructions or "", (await agent.call_tool("project_status", {})).is_error

    # The project is selected too, so its vault tools work at once.
    instructions, failed = asyncio.run(start(folder))
    assert "Project `demo` is already" in instructions and not failed
    instructions, failed = asyncio.run(start(tmp_path))
    assert "`select_project(project=..., path=...)` first" in instructions and failed

    inside, outside, chosen = asyncio.run(all_names())
    assert "tickets__search" in inside and "tickets__search" in chosen
    assert len(outside) == 26
    assert _wait_until(lambda: not any(_alive(pid) for pid in starts()))


# --- CLI


def test_the_commands_from_adding_to_removing(
    project: ProjectEntry, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def run(*args: str, stdin: str = "") -> tuple[int, str]:
        monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
        code = cli_main(["mcp", *args])
        output = capsys.readouterr()
        return code, output.out + output.err

    assert "no MCP servers" in run("list", "-p", "demo")[1]
    monkeypatch.chdir(project.sources["app"])
    code, output = run(
        "add", "tickets", "--command", f"{sys.executable} {UPSTREAM}", "--env", "TOKEN=${T}",
        "--env", "API_KEY=abc", "--hide", "drop_table",
    )
    assert code == 0 and "API_KEY is written in" in output and "dusk mcp secret T -p demo" in output
    assert "missing secret" in run("list")[1]
    assert run("secret", "T", stdin="s3cret\n")[0] == 0
    assert secrets.read_secrets("demo") == {"T": "s3cret"}

    code, output = run("approve", "tickets")
    assert code == 1 and "--yes" in output and '"${T}"' in output
    code, output = run("approve", "tickets", "--yes")
    assert code == 0 and "works, 7 tools" in output and "s3cret" not in output
    assert json.loads(run("--project", "demo", "list", "--format", "json")[1])[0]["status"] == "ready"
    assert run("check")[0] == 0
    assert run("remove", "tickets")[0] == 0
    assert "no MCP servers" in run("list")[1]
    assert run("add", "both", "--url", "https://x.dev", "--command", "npx")[0] == 1

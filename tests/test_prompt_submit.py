"""Submitting prompts to an agent as typed input, and listing the files it can be pointed to."""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.ui.app import create_app
from dusk.ui.terminal import prompt_keystrokes

# Reads raw keys like a real agent, slowly at first so the terminal's buffer fills up,
# and saves everything received up to Enter.
FAKE_CLAUDE = """#!/usr/bin/env python3
import os, sys, time, tty
tty.setraw(0)
os.write(1, b"READY")
time.sleep(0.5)
received = b""
while not received.endswith(b"\\r"):
    received += os.read(0, 4096)
with open("received.tmp", "wb") as fh:
    fh.write(received)
os.rename("received.tmp", "received.bin")
time.sleep(30)
"""


@pytest.fixture
def claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, str, Path]]:
    """A client with one running fake Claude session: (client, session URL, working directory)."""
    import os

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "claude"
    script.write_text(FAKE_CLAUDE, encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))

    reg = Registry()
    repo = tmp_path / "demo-repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    init_project(reg, name="demo", sources={"demo-repo": repo}, init_git=False, auto_detect_source=False)
    with TestClient(create_app(registry=reg)) as client:
        created = client.post("/api/projects/demo/terminals", json={"preset": "claude", "cwd": "demo-repo"})
        assert created.status_code == 200, created.text
        yield client, f"/api/projects/demo/terminals/{created.json()['session']['id']}", repo


def _submit(client: TestClient, url: str, text: str) -> dict[str, object]:
    with client.websocket_connect(f"{url}/ws") as ws:
        output = b""
        while b"READY" not in output:
            output += ws.receive_bytes()
        ws.send_text(json.dumps({"type": "submit", "id": 7, "text": text}))
        while True:
            message = ws.receive()
            if message.get("text"):
                return json.loads(message["text"])


def _received(repo: Path) -> bytes:
    deadline = time.monotonic() + 10
    while not (repo / "received.bin").exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    return (repo / "received.bin").read_bytes()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("one\ntwo\r\nthree\n\n", "one\ntwo\nthree"),
        ("a\tb", "a    b"),
        ("\x1b[31mred\x07\x7f\x85", "[31mred"),
        ("naïve 日本 👍", "naïve 日本 👍"),
        ("path C:\\", "path C:\\ "),
        ("read @src/app.py", "read @src/app.py "),
        ('@"my notes.md"\n', '@"my notes.md" '),
        ("@src/app.py explain", "@src/app.py explain"),
        ("mail me@example.com", "mail me@example.com"),
        ("  \n ", ""),
    ],
)
def test_prompt_keystrokes(text: str, expected: str) -> None:
    assert prompt_keystrokes(text) == expected


def test_submit_types_the_prompt_and_presses_enter(claude: tuple[TestClient, str, Path]) -> None:
    client, url, repo = claude
    assert _submit(client, url, "Fix @src/app.py\n{\"not\": \"control\"}") == {
        "type": "submitted",
        "id": 7,
        "ok": True,
    }
    assert _received(repo) == b'Fix @src/app.py\n{"not": "control"}\r'


def test_submit_delivers_a_long_prompt_whole(claude: tuple[TestClient, str, Path]) -> None:
    client, url, repo = claude
    text = "\n".join(f"line {i} é日本" for i in range(4000))
    assert len(text.encode()) > 64 * 1024
    assert _submit(client, url, text)["ok"] is True
    assert _received(repo) == text.encode() + b"\r"


def test_submit_reports_an_empty_prompt(claude: tuple[TestClient, str, Path]) -> None:
    client, url, _ = claude
    assert _submit(client, url, " \n ")["ok"] is False


def test_terminal_files_are_relative_and_skip_ignored_and_deleted(
    claude: tuple[TestClient, str, Path],
) -> None:
    client, url, repo = claude
    (repo / "src").mkdir()
    for name in ("src/app.py", "gone.py", "build.log", "café notes.md"):
        (repo / name).write_text("x", encoding="utf-8")
    (repo / ".gitignore").write_text("*.log\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    (repo / "gone.py").unlink()
    (repo / "new.py").write_text("x", encoding="utf-8")

    body = client.get(f"{url}/files").json()
    assert body == {
        "cwd": str(repo),
        "files": [".gitignore", "café notes.md", "new.py", "src/app.py"],
        "truncated": False,
    }

    nested = client.post("/api/projects/demo/terminals", json={"preset": "shell", "cwd": str(repo / "src")})
    nested_url = f"/api/projects/demo/terminals/{nested.json()['session']['id']}"
    assert client.get(f"{nested_url}/files").json()["files"] == ["app.py"]
    assert client.get("/api/projects/demo/terminals/unknown/files").status_code == 404


def test_vault_terminal_files_include_work_in_progress(claude: tuple[TestClient, str, Path]) -> None:
    client, _, _ = claude
    vault = Path(client.get("/api/projects/demo").json()["project"]["vault_path"])
    subprocess.run(["git", "init", "-q", str(vault)], check=True)
    (vault / "work" / "epic").mkdir(parents=True)
    (vault / "work" / "epic" / "epic.md").write_text("# Epic\n", encoding="utf-8")
    session = client.post("/api/projects/demo/terminals", json={"preset": "shell", "cwd": "vault"})
    url = f"/api/projects/demo/terminals/{session.json()['session']['id']}"
    files = client.get(f"{url}/files").json()["files"]
    assert "work/epic/epic.md" in files
    assert not any(path.startswith(".git/") for path in files)

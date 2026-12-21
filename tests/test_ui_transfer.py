"""What the web UI sends over the network: compression, live updates and light endpoints."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn

from dusk.registry import Registry
from dusk.scaffold import init_project
from dusk.ui.app import create_app


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Registry, Path]:
    monkeypatch.setenv("DUSK_HOME", str(tmp_path / "dusk-home"))
    reg = Registry()
    source = tmp_path / "demo-repo"
    source.mkdir()
    init_project(reg, name="demo", sources={"demo-repo": source}, init_git=False, auto_detect_source=False)
    return reg, source


@pytest.fixture
def base_url(project: tuple[Registry, Path]) -> Iterator[str]:
    """A real server: the in-process test client cannot stream an endless response."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(create_app(registry=project[0]), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server.started
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def test_project_endpoint_returns_name_and_sources_without_stats(
    base_url: str, project: tuple[Registry, Path]
) -> None:
    body = httpx.get(f"{base_url}/api/projects/demo").json()["project"]
    assert body["name"] == "demo"
    assert body["sources"] == {"demo-repo": str(project[1])}
    assert "stats" not in body
    assert httpx.get(f"{base_url}/api/projects/missing").status_code == 404


def test_large_responses_are_compressed_and_small_ones_are_not(base_url: str) -> None:
    tree = httpx.get(f"{base_url}/api/projects/demo/tree")
    assert tree.headers["content-encoding"] == "gzip"
    assert tree.json()["tree"]
    assert "content-encoding" not in httpx.get(f"{base_url}/api/health").headers

    plain = httpx.get(f"{base_url}/api/projects/demo/tree", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers
    assert plain.json() == tree.json()


def test_live_updates_are_uncompressed_and_arrive_promptly(
    base_url: str, project: tuple[Registry, Path]
) -> None:
    vault_path = project[0].get("demo").vault_path
    with httpx.stream(
        "GET",
        f"{base_url}/api/projects/demo/watch?interval=0.25",
        headers={"Accept-Encoding": "gzip"},
        timeout=5,
    ) as response:
        assert "content-encoding" not in response.headers
        lines = response.iter_lines()
        assert next(lines) == "event: ready"
        (vault_path / "systems" / "live.md").write_text("# Live\n", encoding="utf-8")
        changed_at = time.monotonic()
        assert any(line == "event: change" for line in lines)
        assert time.monotonic() - changed_at < 3

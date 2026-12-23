"""`dusk --version` and `dusk upgrade`."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from dusk import desktop, upgrade
from dusk.cli import main
from dusk.common.errors import DuskError
from dusk.upgrade import Install

OLD = Install("0.1.0", "a" * 40)
NEW = Install("0.1.0", "b" * 40)


class FakeDist:
    version = "0.1.0"

    def __init__(self, direct_url: dict | None) -> None:
        self.direct_url = direct_url

    def read_text(self, name: str) -> str | None:
        assert name == "direct_url.json"
        return json.dumps(self.direct_url) if self.direct_url else None


@pytest.fixture
def uv_tool(tmp_path, monkeypatch):
    """A uv tool install whose upgrade is faked. Returns the commands that were run."""
    env = tmp_path / "tools" / "dusk"
    env.mkdir(parents=True)
    (env / "uv-receipt.toml").write_text("")
    calls: list[tuple[list[str], str]] = []

    real_run = subprocess.run

    def fake_run(cmd, **kwargs):
        if cmd[1:] == ["-P", "-m", "dusk.cli", "app", "--no-open"]:
            calls.append((cmd, ""))
            return subprocess.CompletedProcess(cmd, 0)
        if cmd[0] != "/bin/uv":  # git, which finds the checkout's commit
            return real_run(cmd, **kwargs)
        calls.append((cmd, kwargs["env"]["UV_TOOL_DIR"]))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(upgrade.sys, "prefix", str(env))
    monkeypatch.setattr(upgrade.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(upgrade.subprocess, "run", fake_run)
    monkeypatch.setattr(upgrade, "_ui_is_running", lambda: False)
    monkeypatch.setattr(desktop, "is_installed", lambda: False)
    return calls


def installs(monkeypatch, *found: Install) -> None:
    remaining = list(found)
    monkeypatch.setattr(upgrade, "current_install", lambda: remaining.pop(0))


def test_version_of_a_checkout_shows_its_commit_and_folder(capsys):
    root = Path(__file__).resolve().parents[1]
    with pytest.raises(SystemExit) as stop:
        main(["--version"])
    assert stop.value.code == 0
    head = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout
    assert capsys.readouterr().out == f"dusk {upgrade.__version__} ({head[:7]}, from {root})\n"


@pytest.mark.parametrize(
    ("direct_url", "label"),
    [
        ({"url": "https://example.test/dusk.git", "vcs_info": {"vcs": "git", "commit_id": "c" * 40}}, "0.1.0 (ccccccc)"),
        ({"url": "file:///src/my%20dusk", "dir_info": {}}, "0.1.0 (from /src/my dusk)"),
        (None, "0.1.0"),
    ],
)
def test_version_of_an_installed_package(monkeypatch, direct_url, label):
    monkeypatch.setattr(upgrade, "_source_checkout", lambda: None)
    monkeypatch.setattr(upgrade.importlib.metadata, "distribution", lambda name: FakeDist(direct_url))
    assert upgrade.current_install().label == label


@pytest.mark.parametrize("argv", [["upgrade"], ["--upgrade"]])
def test_upgrade_reports_both_commits(uv_tool, tmp_path, monkeypatch, capsys, argv):
    installs(monkeypatch, OLD, NEW)
    try:
        code = main(argv)
    except SystemExit as stop:
        code = stop.code
    assert code == 0
    assert uv_tool == [(["/bin/uv", "tool", "upgrade", "dusk"], str(tmp_path / "tools"))]
    assert "from 0.1.0 (aaaaaaa) to 0.1.0 (bbbbbbb)" in capsys.readouterr().out


def test_upgrade_says_when_the_running_ui_needs_a_restart(uv_tool, monkeypatch, capsys):
    installs(monkeypatch, OLD, NEW)
    monkeypatch.setattr(upgrade, "_ui_is_running", lambda: True)
    upgrade.run_upgrade()
    assert "closes its agent terminals" in capsys.readouterr().out


def test_upgrade_updates_an_installed_desktop_app(uv_tool, monkeypatch, capsys):
    installs(monkeypatch, OLD, NEW)
    monkeypatch.setattr(desktop, "is_installed", lambda: True)
    monkeypatch.setattr(upgrade, "_ui_is_running", lambda: True)
    assert upgrade.run_upgrade() == 0
    assert [cmd[-2:] for cmd, _ in uv_tool] == [["upgrade", "dusk"], ["app", "--no-open"]]
    assert "quit and reopen the desktop app" in capsys.readouterr().out


def test_upgrade_with_nothing_new_does_not_ask_for_a_restart(uv_tool, monkeypatch, capsys):
    installs(monkeypatch, OLD, OLD)
    monkeypatch.setattr(upgrade, "_ui_is_running", lambda: True)
    assert upgrade.run_upgrade() == 0
    out = capsys.readouterr().out
    assert "already up to date" in out
    assert "terminals" not in out


@pytest.mark.parametrize("argv", [["upgrade"], ["--upgrade"]])
def test_upgrade_refuses_a_checkout_and_says_how_to_switch(uv_tool, capsys, argv):
    assert main(argv) == 1
    assert "uv tool install --force git+https://" in capsys.readouterr().err
    assert uv_tool == []


def test_upgrade_refuses_an_install_uv_does_not_manage(uv_tool, tmp_path, monkeypatch):
    installs(monkeypatch, OLD)
    monkeypatch.setattr(upgrade.sys, "prefix", str(tmp_path))
    with pytest.raises(DuskError, match="not installed with `uv tool install`"):
        upgrade.run_upgrade()
    assert uv_tool == []


def test_upgrade_reports_a_uv_failure(uv_tool, monkeypatch):
    installs(monkeypatch, OLD)
    monkeypatch.setattr(
        upgrade.subprocess, "run", lambda cmd, **_: subprocess.CompletedProcess(cmd, 2)
    )
    with pytest.raises(DuskError, match="could not upgrade"):
        upgrade.run_upgrade()

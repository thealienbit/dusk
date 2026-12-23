"""`dusk app`: assembling, updating and opening the desktop app, with Electron and macOS faked."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import plistlib
import subprocess
from pathlib import Path

import pytest

from dusk.cli import main
from dusk.common.errors import DuskError
from dusk.desktop import bundle
from dusk.upgrade import Install

ZIP = b"electron"


class FakeMac:
    """Stands in for curl, ditto, cp, codesign, ps and open."""

    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.open_env: dict[str, str] = {}
        self.running: Path | None = None
        self.download = ZIP
        self.sign_ok = True

    def names(self) -> list[str]:
        return [cmd[0] for cmd in self.commands if cmd[0] != "ps"]

    def run(self, cmd, **kwargs):
        self.commands.append(cmd)
        code, out = 0, ""
        if cmd[0] == "curl":
            Path(cmd[cmd.index("--output") + 1]).write_bytes(self.download)
        elif cmd[0] == "ditto":
            contents = Path(cmd[-1]) / "Electron.app/Contents"
            (contents / "Resources").mkdir(parents=True)
            (contents / "Resources/default_app.asar").write_text("")
            (contents / "Info.plist").write_bytes(
                plistlib.dumps({"CFBundleName": "Electron", "ElectronAsarIntegrity": {}, "Kept": "yes"})
            )
        elif cmd[0] == "cp":
            subprocess_copy(Path(cmd[-2]), Path(cmd[-1]))
        elif cmd[0] == "codesign":
            code = 0 if self.sign_ok else 1
        elif cmd[0] == "ps":
            out = f"/sbin/launchd\n{self.running / bundle.EXECUTABLE} --x\n" if self.running else "/sbin/launchd\n"
        elif cmd[0] == "open":
            self.open_env = kwargs["env"]
        return subprocess.CompletedProcess(cmd, code, out, "failed" if code else "")


def subprocess_copy(source: Path, target: Path) -> None:
    import shutil

    shutil.copytree(source, target)


@pytest.fixture
def mac(tmp_path, monkeypatch):
    fake = FakeMac()
    digest = hashlib.sha256(ZIP).hexdigest()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("DUSK_HOME", raising=False)
    monkeypatch.setattr(bundle.sys, "platform", "darwin")
    monkeypatch.setattr(bundle, "ELECTRON_SHA256", {"arm64": digest, "x64": digest})
    monkeypatch.setattr(bundle, "current_install", lambda: Install("0.1.0", "a" * 40))
    monkeypatch.setattr(bundle.subprocess, "run", fake.run)
    return fake


def config_of(app: Path) -> dict:
    return json.loads((app / bundle.CONFIG).read_text())


def test_first_install(mac, tmp_path):
    app = bundle.install()
    assert app == tmp_path / "Applications/Dusk.app"
    assert mac.names() == ["curl", "ditto", "codesign"]
    config = config_of(app)
    assert config["url"] == "http://127.0.0.1:4173"
    assert config["dusk_home"] is None

    resources = app / bundle.RESOURCES
    assert (resources / "app/main.js").is_file()
    assert (resources / "dusk.icns").is_file()
    assert not (resources / "default_app.asar").exists()
    plist = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    assert plist["CFBundleName"] == "Dusk"
    assert plist["Kept"] == "yes"
    assert "ElectronAsarIntegrity" not in plist
    # Nothing is left behind: no download, scratch folder or waiting update.
    assert [p.name for p in app.parent.iterdir()] == ["Dusk.app"]
    assert list((tmp_path / ".dusk/desktop").iterdir()) == []


def test_nothing_is_rebuilt_when_the_app_is_current(mac):
    bundle.install()
    mac.commands.clear()
    bundle.install()
    assert mac.names() == []


def test_update_reuses_the_installed_electron(mac, monkeypatch):
    bundle.install()
    mac.commands.clear()
    monkeypatch.setattr(bundle, "_build_id", lambda config: "new")
    app = bundle.install()
    assert mac.names() == ["cp", "codesign"]
    assert config_of(app)["build"] == "new"


def test_update_waits_while_the_app_is_open(mac, monkeypatch, capsys):
    app = bundle.install()
    before = config_of(app)["build"]
    mac.running = app
    monkeypatch.setattr(bundle, "_build_id", lambda config: "new")
    bundle.install()
    update = app.with_name(".Dusk-update.app")
    assert config_of(app)["build"] == before
    assert config_of(update)["build"] == "new"
    assert "when you quit it" in capsys.readouterr().out

    # The app was closed without installing it, so the next run does, without assembling again.
    mac.running = None
    mac.commands.clear()
    bundle.install()
    assert mac.names() == []
    assert config_of(app)["build"] == "new"
    assert not update.exists()


def test_a_download_with_the_wrong_hash_is_deleted(mac, tmp_path):
    mac.download = b"tampered"
    with pytest.raises(DuskError, match="expected hash"):
        bundle.install()
    assert list((tmp_path / ".dusk/desktop").iterdir()) == []
    assert not (tmp_path / "Applications/Dusk.app").exists()


def test_a_failed_update_keeps_the_working_app_and_the_download(mac, tmp_path, monkeypatch):
    app = bundle.install()
    before = config_of(app)["build"]
    monkeypatch.setattr(bundle, "ELECTRON_VERSION", "99.0.0")
    mac.sign_ok = False
    with pytest.raises(DuskError, match="could not sign"):
        bundle.install()
    assert config_of(app)["build"] == before
    assert len(list((tmp_path / ".dusk/desktop").iterdir())) == 1


def test_a_source_checkout_gets_a_separate_app(mac, tmp_path, monkeypatch):
    monkeypatch.setattr(bundle, "current_install", lambda: Install("0.1.0", None, tmp_path))
    app = bundle.install()
    assert app.name == "Dusk Dev.app"
    config = config_of(app)
    assert config["url"] == "http://127.0.0.1:4174"
    assert config["dusk_home"] == str(tmp_path / ".dusk-dev")
    assert config["bundle_id"] != "dev.dusk.desktop"


def test_open_passes_a_clean_environment(mac, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    assert main(["app"]) == 0
    assert mac.commands[-1][0] == "open"
    assert "CLAUDECODE" not in mac.open_env
    assert "HOME" in mac.open_env


def test_no_open_only_installs(mac):
    assert main(["app", "--no-open"]) == 0
    assert "open" not in mac.names()


def test_url_opens_a_separate_window(mac):
    assert main(["app", "--url", "http://127.0.0.1:5173/"]) == 0
    assert mac.commands[-1][-2:] == ["--args", "--url=http://127.0.0.1:5173"]


@pytest.mark.parametrize("url", ["https://example.test", "http://example.test:4173", "127.0.0.1:5173"])
def test_url_must_be_local(mac, url):
    with pytest.raises(DuskError, match="local address"):
        bundle.open_app(Path("/x.app"), url)


def test_other_systems_are_sent_to_the_browser(mac, monkeypatch, capsys):
    monkeypatch.setattr(bundle.sys, "platform", "linux")
    assert main(["app"]) == 1
    assert "dusk ui --open" in capsys.readouterr().err


def test_every_setting_reaches_the_window_script():
    script = (bundle.SHELL_DIR / "main.js").read_text()
    used = {f.name for f in dataclasses.fields(bundle.AppConfig)} - {"bundle_id"}
    assert all(f"config.{name}" in script for name in used)

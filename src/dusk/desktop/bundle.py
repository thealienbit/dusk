"""Assemble, update and open Dusk.app.

There is no separate release of the desktop app. `dusk app` downloads the official Electron
build, adds the window script from `shell/`, and signs the result for this Mac:

1. The Electron download is checked against the hash pinned here.
2. The app is assembled in a hidden folder next to where it will live.
3. It is moved into place. If the app is open, that waits until it quits (`shell/main.js`
   does it then), because replacing an open app can break it.

The app holds no Dusk code apart from the window script, so most upgrades leave it unchanged.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from dusk.common.errors import DuskError
from dusk.constants import DEFAULT_UI_HOST, DEFAULT_UI_PORT, ENV_HOME, __version__, get_home
from dusk.upgrade import current_install

ELECTRON_VERSION = "45.8.2"
# From SHASUMS256.txt in the Electron release. Update these together with the version.
ELECTRON_SHA256 = {
    "arm64": "4b70082b29acbb746d1a0d4f20290ca7f988f2c07a29a2082b2b3b88bac79b1e",
    "x64": "5f24b6b10fdc4c40ca1ff4927cc4f7f29a3743f63230a4970d10c282f5b8ab2f",
}
ELECTRON_URL = "https://github.com/electron/electron/releases/download/v{version}/{name}"

SHELL_DIR = Path(__file__).parent / "shell"
RESOURCES = Path("Contents/Resources")
EXECUTABLE = Path("Contents/MacOS/Electron")
CONFIG = RESOURCES / "app/config.json"

# A source checkout gets its own app, so trying a change cannot replace the daily app or
# migrate its database. The port and folder match the dev copy in Dusk's own runtime.yaml.
DEV_PORT = 4174
DEV_HOME = "~/.dusk-dev"


@dataclasses.dataclass(frozen=True)
class AppConfig:
    """What the window script needs to know. Saved in the app as config.json."""

    name: str
    bundle_id: str
    url: str
    python: str
    python_path: str | None = None
    dusk_home: str | None = None


def app_config() -> AppConfig:
    python = str(Path(sys.prefix) / "bin" / "python")
    home = os.environ.get(ENV_HOME)
    if current_install().local_path:
        return AppConfig(
            name="Dusk Dev",
            bundle_id="dev.dusk.desktop.dev",
            url=f"http://{DEFAULT_UI_HOST}:{DEV_PORT}",
            python=python,
            python_path=str(Path(__file__).resolve().parents[2]),
            dusk_home=str(Path(home or DEV_HOME).expanduser()),
        )
    return AppConfig(
        name="Dusk",
        bundle_id="dev.dusk.desktop",
        url=f"http://{DEFAULT_UI_HOST}:{DEFAULT_UI_PORT}",
        python=python,
        dusk_home=str(Path(home).expanduser()) if home else None,
    )


def app_path(config: AppConfig | None = None) -> Path:
    config = config or app_config()
    return Path.home() / "Applications" / f"{config.name}.app"


def _update_path(app: Path) -> Path:
    """Where an update waits while the app is open. shell/main.js uses the same name."""
    return app.with_name(f".{app.stem}-update.app")


def is_installed() -> bool:
    return sys.platform == "darwin" and app_path().is_dir()


def _build_id(config: AppConfig) -> str:
    """Changes whenever the assembled app would."""
    digest = hashlib.sha256(ELECTRON_VERSION.encode())
    digest.update(json.dumps(dataclasses.asdict(config), sort_keys=True).encode())
    for path in sorted([*SHELL_DIR.iterdir(), Path(__file__)]):
        if path.is_file():
            digest.update(path.name.encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()[:16]


def _read_config(app: Path) -> dict[str, str]:
    try:
        return json.loads((app / CONFIG).read_text())
    except (OSError, ValueError):
        return {}


def _is_running(app: Path) -> bool:
    listing = subprocess.run(["ps", "-axo", "command="], capture_output=True, text=True, check=False)
    return any(line.startswith(str(app / EXECUTABLE)) for line in listing.stdout.splitlines())


def _run(cmd: list[str], failure: str) -> None:
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise DuskError(f"{failure}: {(result.stderr or result.stdout).strip()}")


def _sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _download_electron() -> Path:
    """Return the verified Electron zip, downloading it unless a finished download is there."""
    arch = "arm64" if platform.machine() == "arm64" else "x64"
    name = f"electron-v{ELECTRON_VERSION}-darwin-{arch}.zip"
    target = get_home() / "desktop" / name
    if target.is_file() and _sha256(target) == ELECTRON_SHA256[arch]:
        return target

    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    url = ELECTRON_URL.format(version=ELECTRON_VERSION, name=name)
    print(f"Downloading Electron {ELECTRON_VERSION} (about 120 MB, only needed once per version)", flush=True)
    result = subprocess.run(
        ["curl", "--fail", "--location", "--retry", "3", "--progress-bar", "--output", str(partial), url],
        check=False,
    )
    if result.returncode != 0:
        partial.unlink(missing_ok=True)
        raise DuskError(f"could not download {url}")
    if _sha256(partial) != ELECTRON_SHA256[arch]:
        partial.unlink()
        raise DuskError("the Electron download does not match its expected hash, so it was deleted")
    partial.replace(target)
    return target


def _assemble(app: Path, installed: Path, config: AppConfig, build: str) -> None:
    """Build the app at `app`, reusing Electron from the installed one when it is the same version."""
    download = None
    if _read_config(installed).get("electron") == ELECTRON_VERSION:
        # -c makes a copy-on-write clone, which is instant and takes no extra space.
        _run(["cp", "-cR", str(installed), str(app)], "could not copy the installed app")
    else:
        download = _download_electron()
        unpacked = app.parent / "electron"
        _run(["ditto", "-xk", str(download), str(unpacked)], "could not unpack Electron")
        (unpacked / "Electron.app").rename(app)

    resources = app / RESOURCES
    (resources / "default_app.asar").unlink(missing_ok=True)
    shutil.rmtree(resources / "app", ignore_errors=True)
    shutil.copytree(SHELL_DIR, resources / "app", ignore=shutil.ignore_patterns("icon.*"))
    shutil.copyfile(SHELL_DIR / "icon.icns", resources / "dusk.icns")
    (app / CONFIG).write_text(
        json.dumps({**dataclasses.asdict(config), "build": build, "electron": ELECTRON_VERSION}, indent=2)
    )

    plist_path = app / "Contents/Info.plist"
    plist = plistlib.loads(plist_path.read_bytes())
    plist.update(
        CFBundleName=config.name,
        CFBundleDisplayName=config.name,
        CFBundleIdentifier=config.bundle_id,
        CFBundleIconFile="dusk.icns",
        CFBundleShortVersionString=__version__,
        CFBundleVersion=__version__,
    )
    plist.pop("ElectronAsarIntegrity", None)  # it describes default_app.asar, removed above
    plist_path.write_bytes(plistlib.dumps(plist))

    # Changing the app broke its signature, and macOS does not run unsigned code on Apple silicon.
    _run(["codesign", "--force", "--deep", "--sign", "-", str(app)], "could not sign the app")
    if download:
        download.unlink()


def _replace(app: Path, new: Path) -> None:
    """Move the new app into place, putting the old one back if that fails."""
    old = app.with_name(f".{app.stem}-old.app")
    shutil.rmtree(old, ignore_errors=True)
    if app.exists():
        app.rename(old)
    try:
        new.rename(app)
    except OSError:
        if old.exists():
            old.rename(app)
        raise
    shutil.rmtree(old, ignore_errors=True)


def install() -> Path:
    """Install or update the app, and return where it is."""
    if sys.platform != "darwin":
        raise DuskError("the desktop app is only available on macOS; use `dusk ui --open` instead")
    config = app_config()
    app = app_path(config)
    update = _update_path(app)
    build = _build_id(config)
    if _read_config(app).get("build") == build:
        # A waiting update is older than this, or it would have been installed.
        shutil.rmtree(update, ignore_errors=True)
        return app

    first_time = not app.exists()
    if _read_config(update).get("build") != build:
        app.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".dusk-app-", dir=app.parent) as scratch:
            built = Path(scratch) / app.name
            _assemble(built, app, config, build)
            shutil.rmtree(update, ignore_errors=True)
            built.rename(update)

    if _is_running(app):
        print(f"The {config.name} app is open. Its update will be installed when you quit it.")
        return app
    _replace(app, update)
    print(f"{'Installed' if first_time else 'Updated'} {app}")
    if first_time and config.dusk_home and current_install().local_path:
        print(
            f"This Dusk runs from a source folder, so its app is separate from the normal one: "
            f"it uses {config.url} and keeps its data in {config.dusk_home}."
        )
    return app


def _check_local(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "http" or parsed.hostname not in ("localhost", "127.0.0.1"):
        raise DuskError(f"--url must be a local address such as http://127.0.0.1:5173, got {url!r}")
    return f"http://{parsed.netloc}"


def open_app(app: Path, url: str | None = None) -> None:
    """Open the app, or bring it to the front. With a URL, open that Dusk in a window of its own."""
    cmd = ["open", str(app)]
    if url:
        cmd = ["open", "-n", str(app), "--args", f"--url={_check_local(url)}"]
    # `open` hands its environment to the app, and so to every agent terminal. Pass only the
    # basics: the app reads the rest from the login shell, as it does when opened from the Dock.
    keep = ("HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "SSH_AUTH_SOCK")
    env = {name: os.environ[name] for name in keep if name in os.environ}
    env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
    result = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise DuskError(f"could not open {app}: {result.stderr.strip()}")

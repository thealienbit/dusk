"""Find out how this copy of Dusk was installed, and upgrade it.

Dusk is normally installed with `uv tool install git+<repository>@main`. uv records the commit it
installed, which `dusk --version` shows, and `uv tool upgrade` moves it to the latest commit.

A copy that runs from a source checkout is not upgraded here: git already controls that code.
"""

from __future__ import annotations

import dataclasses
import importlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

from dusk.common.errors import DuskError
from dusk.common.git import run_git
from dusk.constants import APP_NAME, DEFAULT_UI_HOST, DEFAULT_UI_PORT, __version__

INSTALL_URL = "git+https://github.com/thealienbit/dusk.git@main"
SHORT_COMMIT = 7


@dataclasses.dataclass(frozen=True)
class Install:
    """The copy of Dusk that is running."""

    version: str
    commit: str | None = None
    # The folder the code came from, when it was not installed from a repository or an index.
    local_path: Path | None = None

    @property
    def label(self) -> str:
        details = [self.commit[:SHORT_COMMIT]] if self.commit else []
        if self.local_path:
            details.append(f"from {self.local_path}")
        return f"{self.version} ({', '.join(details)})" if details else self.version


def _source_checkout() -> Path | None:
    """The checkout this module was imported from, if it was not installed as a package."""
    root = Path(__file__).resolve().parents[2]
    # .git is a file, not a folder, in a git worktree.
    if (root / "pyproject.toml").is_file() and (root / ".git").exists():
        return root
    return None


def current_install() -> Install:
    # The checkout comes first: the dev server runs a worktree's code with another
    # checkout's virtualenv, so the installed metadata can describe different code.
    checkout = _source_checkout()
    if checkout:
        head = run_git(checkout, ["rev-parse", "HEAD"])
        commit = head.stdout.strip() if head.returncode == 0 else None
        return Install(__version__, commit or None, checkout)

    try:
        dist = importlib.metadata.distribution(APP_NAME)
    except importlib.metadata.PackageNotFoundError:
        return Install(__version__)
    origin = json.loads(dist.read_text("direct_url.json") or "{}")
    local_path = None
    if "dir_info" in origin:
        local_path = Path(urllib.request.url2pathname(origin["url"].removeprefix("file://")))
    return Install(dist.version, origin.get("vcs_info", {}).get("commit_id"), local_path)


def version_text() -> str:
    return f"{APP_NAME} {current_install().label}"


def _ui_is_running() -> bool:
    """Whether a Dusk web UI answers on the default port."""
    url = f"http://{DEFAULT_UI_HOST}:{DEFAULT_UI_PORT}/api/health"
    # No proxies: this must reach the local machine even when http_proxy is set.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=1) as response:
            health = json.load(response)
    except (OSError, ValueError):
        return False
    return isinstance(health, dict) and health.get("app") == APP_NAME


def run_upgrade() -> int:
    """Upgrade a uv tool install to the latest version, and say what needs a restart."""
    # Imported here because dusk.desktop uses this module, and before uv replaces the files.
    from dusk.desktop import is_installed

    before = current_install()
    if before.local_path:
        raise DuskError(
            f"this Dusk runs from {before.local_path}, so `{APP_NAME} upgrade` does not manage it.\n"
            f"To update it, update that folder with git.\n"
            f"To switch to the version on GitHub, which this command can upgrade, run:\n"
            f"  uv tool install --force {INSTALL_URL}"
        )
    tool_env = Path(sys.prefix)
    if not (tool_env / "uv-receipt.toml").is_file():
        raise DuskError(
            f"this Dusk was not installed with `uv tool install`. Upgrade it with the tool that "
            f"installed it, or run:\n  uv tool install --force {INSTALL_URL}"
        )
    uv = shutil.which("uv")
    if not uv:
        raise DuskError("uv was not found on PATH; install it from https://docs.astral.sh/uv/")

    print(f"Current version: {before.label}", flush=True)
    # UV_TOOL_DIR makes uv upgrade this copy, even if it is not in uv's default folder.
    result = subprocess.run(
        [uv, "tool", "upgrade", APP_NAME],
        env={**os.environ, "UV_TOOL_DIR": str(tool_env.parent)},
        check=False,
    )
    if result.returncode != 0:
        raise DuskError("uv could not upgrade Dusk; its output above says why")

    importlib.invalidate_caches()
    after = current_install()
    if after == before:
        print(f"Dusk is already up to date at {after.label}.")
        return 0

    print(f"Upgraded Dusk from {before.label} to {after.label}.", flush=True)
    has_app = is_installed()
    if has_app:
        # In a new process, because this one is still running the old code.
        python = str(tool_env / "bin" / "python")
        prepared = subprocess.run([python, "-P", "-m", "dusk.cli", "app", "--no-open"], check=False)
        if prepared.returncode != 0:
            print(f"The desktop app was not updated. Run `{APP_NAME} app` to try again.")
    if _ui_is_running():
        restart = f"stop it and run `{APP_NAME} ui --open` again"
        if has_app:
            restart = f"quit and reopen the desktop app, or if you started it with `{APP_NAME} ui`, {restart}"
        print(
            f"Dusk is running at http://{DEFAULT_UI_HOST}:{DEFAULT_UI_PORT}. To use the new version, "
            f"{restart}. This closes its agent terminals."
        )
    else:
        print(f"Restart `{APP_NAME} ui` if it is running on another port.")
    print("Agent sessions that are already open use the old MCP server until you restart them.")
    return 0

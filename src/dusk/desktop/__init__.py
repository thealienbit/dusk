"""The macOS desktop app: a window for the web UI, assembled on this machine by `dusk app`."""

from dusk.desktop.bundle import app_path, install, is_installed, open_app

__all__ = ["app_path", "install", "is_installed", "open_app"]

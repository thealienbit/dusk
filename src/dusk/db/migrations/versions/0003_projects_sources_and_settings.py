"""Projects, sources, settings and Dusk-wide layout, imported from registry.json and settings.json.

Revision ID: 0003
Revises: 0002
Created: 2026-12-23

Adds `projects`, `project_sources`, `app_settings` and `app_ui`, then:
- imports `<DUSK_HOME>/registry.json` and `<DUSK_HOME>/settings.json` (both left in place,
  and listed in `meta.imported_files`; Dusk no longer reads or writes them);
- moves phase 1's `ui_state` row ('', 'agent_panel') into `app_ui`.

Self-contained on purpose: it must not import Dusk's models or settings code, which will
change later.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from alembic import op

from dusk.constants import get_home

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

DEFAULT_FONT_FAMILY = (
    '"JetBrains Mono", "JetBrainsMono Nerd Font", "AdwaitaMono Nerd Font", '
    '"Symbols Nerd Font Mono", "MesloLGS NF", "SF Mono", Menlo, Monaco, Consolas, monospace'
)
CODE_EDITORS = ("codemirror", "neovim")
NVIM_CONFIG_MODES = ("default", "appname", "custom_init", "clean")


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("vault_path", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.UniqueConstraint("slug", name=op.f("uq_projects_slug")),
    )
    op.create_table(
        "project_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("branch", sa.Text(), nullable=False),
        sa.Column("remote", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            ondelete="CASCADE",
            name=op.f("fk_project_sources_project_id_projects"),
        ),
        sa.UniqueConstraint("project_id", "name", name=op.f("uq_project_sources_project_id_name")),
    )
    op.create_table(
        "app_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code_editor", sa.Text(), nullable=False),
        sa.Column("neovim_binary", sa.Text(), nullable=False),
        sa.Column("neovim_config_mode", sa.Text(), nullable=False),
        sa.Column("neovim_appname", sa.Text(), nullable=False),
        sa.Column("neovim_config_path", sa.Text(), nullable=False),
        sa.Column("neovim_restore_session", sa.Integer(), nullable=False),
        sa.Column("terminal_font_family", sa.Text(), nullable=False),
        sa.Column("terminal_font_size", sa.Integer(), nullable=False),
        sa.Column("default_agent_preset", sa.Text(), nullable=False),
        sa.Column("theme", sa.Text(), nullable=True),
        sa.Column("dark_theme", sa.Text(), nullable=True),
        sa.CheckConstraint("id = 1", name=op.f("ck_app_settings_single_row")),
        sa.CheckConstraint(
            "code_editor IN ('codemirror', 'neovim')", name=op.f("ck_app_settings_code_editor")
        ),
        sa.CheckConstraint(
            "neovim_config_mode IN ('default', 'appname', 'custom_init', 'clean')",
            name=op.f("ck_app_settings_neovim_config_mode"),
        ),
        sa.CheckConstraint(
            "neovim_restore_session IN (0, 1)", name=op.f("ck_app_settings_neovim_restore_session")
        ),
        sa.CheckConstraint(
            "terminal_font_size BETWEEN 10 AND 22", name=op.f("ck_app_settings_terminal_font_size")
        ),
        sa.CheckConstraint(
            "theme IS NULL OR theme IN ('light', 'dark')", name=op.f("ck_app_settings_theme")
        ),
        sa.CheckConstraint(
            "dark_theme IS NULL OR dark_theme IN ('dark', 'dim')",
            name=op.f("ck_app_settings_dark_theme"),
        ),
    )
    op.create_table(
        "app_ui",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("agent_panel_open", sa.Integer(), nullable=True),
        sa.Column("agent_panel_width", sa.Integer(), nullable=True),
        sa.Column("side_panel_width", sa.Integer(), nullable=True),
        sa.Column("side_panel_collapsed", sa.Integer(), nullable=True),
        sa.CheckConstraint("id = 1", name=op.f("ck_app_ui_single_row")),
        sa.CheckConstraint("agent_panel_open IN (0, 1)", name=op.f("ck_app_ui_agent_panel_open")),
        sa.CheckConstraint(
            "agent_panel_width BETWEEN 1 AND 10000", name=op.f("ck_app_ui_agent_panel_width")
        ),
        sa.CheckConstraint(
            "side_panel_width BETWEEN 1 AND 10000", name=op.f("ck_app_ui_side_panel_width")
        ),
        sa.CheckConstraint(
            "side_panel_collapsed IN (0, 1)", name=op.f("ck_app_ui_side_panel_collapsed")
        ),
    )

    conn = op.get_bind()
    home = get_home()
    imported: list[str] = []
    if _import_registry(conn, home / "registry.json"):
        imported.append(str(home / "registry.json"))
    if _import_settings(conn, home / "settings.json"):
        imported.append(str(home / "settings.json"))
    _move_agent_panel(conn)
    if imported:
        _note_imported(conn, imported)


def downgrade() -> None:
    op.drop_table("app_ui")
    op.drop_table("app_settings")
    op.drop_table("project_sources")
    op.drop_table("projects")


# --- data ---------------------------------------------------------------------------


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _resolved(raw: Any) -> str:
    return str(Path(str(raw)).expanduser().resolve())


def _import_registry(conn: sa.Connection, path: Path) -> bool:
    data = _read_json(path)
    projects = data.get("projects") if isinstance(data, dict) else None
    if not isinstance(projects, dict):
        return False
    today = dt.date.today().isoformat()
    for slug, entry in sorted(projects.items()):
        if not isinstance(entry, dict) or not entry.get("vault_path"):
            continue
        project_id = conn.execute(
            sa.text(
                "INSERT INTO projects (slug, name, vault_path, created_at) "
                "VALUES (:slug, :name, :vault_path, :created_at) RETURNING id"
            ),
            {
                "slug": str(slug),
                "name": str(entry.get("name") or slug),
                "vault_path": _resolved(entry["vault_path"]),
                "created_at": str(entry.get("created_at") or today),
            },
        ).scalar_one()
        sources = entry.get("sources") or {}
        if not isinstance(sources, dict):
            continue
        for name, spec in sorted(sources.items()):
            # Old registries stored a plain path; later ones {path, branch, remote}.
            if isinstance(spec, dict):
                if not spec.get("path"):
                    continue
                path_value, branch, remote = spec["path"], spec.get("branch"), spec.get("remote")
            else:
                path_value, branch, remote = spec, None, None
            conn.execute(
                sa.text(
                    "INSERT INTO project_sources (project_id, name, path, branch, remote) "
                    "VALUES (:project_id, :name, :path, :branch, :remote)"
                ),
                {
                    "project_id": project_id,
                    "name": str(name),
                    "path": _resolved(path_value),
                    "branch": str(branch or "main"),
                    "remote": str(remote or "origin"),
                },
            )
    return True


def _import_settings(conn: sa.Connection, path: Path) -> bool:
    row: dict[str, Any] = {
        "code_editor": "codemirror",
        "neovim_binary": "",
        "neovim_config_mode": "default",
        "neovim_appname": "",
        "neovim_config_path": "",
        "neovim_restore_session": 1,
        "terminal_font_family": DEFAULT_FONT_FAMILY,
        "terminal_font_size": 13,
        "default_agent_preset": "agy",
    }
    data = _read_json(path)
    found = isinstance(data, dict)
    editor = data.get("editor") if found else None
    if isinstance(editor, dict):
        if "code_editor" in editor:
            choice = str(editor["code_editor"] or "").strip().lower()
            if choice in CODE_EDITORS:
                row["code_editor"] = choice
        elif "neovim_enabled" in editor:
            row["code_editor"] = "neovim" if editor["neovim_enabled"] else "codemirror"
        for key in ("neovim_binary", "neovim_appname", "neovim_config_path"):
            if key in editor:
                row[key] = str(editor[key] or "").strip()
        mode = str(editor.get("neovim_config_mode") or "").strip()
        if mode in NVIM_CONFIG_MODES:
            row["neovim_config_mode"] = mode
        if "neovim_restore_session" in editor:
            row["neovim_restore_session"] = 1 if editor["neovim_restore_session"] else 0
        family = str(editor.get("terminal_font_family") or "").strip()
        if family:
            row["terminal_font_family"] = family
        try:
            row["terminal_font_size"] = max(10, min(int(editor["terminal_font_size"]), 22))
        except (KeyError, TypeError, ValueError):
            pass
    defaults = data.get("defaults") if found else None
    if isinstance(defaults, dict) and str(defaults.get("agent_preset") or "").strip():
        row["default_agent_preset"] = str(defaults["agent_preset"]).strip()
    conn.execute(
        sa.text(
            "INSERT INTO app_settings (id, code_editor, neovim_binary, neovim_config_mode, "
            "neovim_appname, neovim_config_path, neovim_restore_session, terminal_font_family, "
            "terminal_font_size, default_agent_preset) VALUES (1, :code_editor, :neovim_binary, "
            ":neovim_config_mode, :neovim_appname, :neovim_config_path, :neovim_restore_session, "
            ":terminal_font_family, :terminal_font_size, :default_agent_preset)"
        ),
        row,
    )
    return found


def _move_agent_panel(conn: sa.Connection) -> None:
    value = conn.execute(
        sa.text("SELECT value FROM ui_state WHERE scope = '' AND section = 'agent_panel'")
    ).scalar()
    panel: Any = None
    if value is not None:
        try:
            panel = json.loads(value)
        except ValueError:
            panel = None
    if not isinstance(panel, dict):
        panel = {}
    is_open = panel.get("open")
    width = panel.get("width")
    conn.execute(
        sa.text("INSERT INTO app_ui (id, agent_panel_open, agent_panel_width) VALUES (1, :open, :width)"),
        {
            "open": (1 if is_open else 0) if isinstance(is_open, bool) else None,
            "width": width
            if isinstance(width, int) and not isinstance(width, bool) and 0 < width <= 10_000
            else None,
        },
    )
    conn.execute(sa.text("DELETE FROM ui_state WHERE scope = '' AND section = 'agent_panel'"))


def _note_imported(conn: sa.Connection, files: list[str]) -> None:
    current = conn.execute(sa.text("SELECT value FROM meta WHERE key = 'imported_files'")).scalar()
    try:
        listed = json.loads(current) if current else []
    except ValueError:
        listed = []
    if not isinstance(listed, list):
        listed = []
    listed += [f for f in files if f not in listed]
    conn.execute(
        sa.text("INSERT OR REPLACE INTO meta (key, value) VALUES ('imported_files', :value)"),
        {"value": json.dumps(listed)},
    )

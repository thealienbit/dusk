"""Import the JSON files earlier versions wrote: sessions/*.json and the ui-state files.

Revision ID: 0002
Revises: 0001
Created: 2026-12-23

A data migration. The files are left where they are; `meta.imported_files` lists them.
Self-contained on purpose: it must not import Dusk's models, which will change later.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from alembic import op

from dusk.constants import get_home

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def upgrade() -> None:
    conn = op.get_bind()
    home = get_home()
    imported: list[str] = []
    stamp = dt.datetime.now(dt.timezone.utc).isoformat()

    for path in sorted((home / "sessions").glob("*.json")):
        data = _read_json(path)
        records = data.get("sessions") if isinstance(data, dict) else data
        if not isinstance(records, list):
            continue
        for rec in records:
            if not isinstance(rec, dict) or not rec.get("id") or not rec.get("cwd"):
                continue
            conn.execute(
                sa.text(
                    """INSERT OR IGNORE INTO agent_sessions
                       (id, project, preset, preset_label, name, cwd, cwd_label, cli_session_id,
                        resumable, created_at, last_used_at, is_open)
                       VALUES (:id, :project, :preset, :preset_label, :name, :cwd, :cwd_label,
                               :cli_session_id, :resumable, :created_at, :last_used_at, 0)"""
                ),
                {
                    "id": str(rec["id"]),
                    "project": str(rec.get("project") or path.stem),
                    "preset": str(rec.get("preset") or ""),
                    "preset_label": str(rec.get("preset_label") or rec.get("preset") or ""),
                    "name": str(rec.get("name") or ""),
                    "cwd": str(rec["cwd"]),
                    "cwd_label": str(rec.get("cwd_label") or ""),
                    "cli_session_id": rec.get("cli_session_id") or None,
                    "resumable": 1 if rec.get("resumable") else 0,
                    "created_at": str(rec.get("created_at") or stamp),
                    "last_used_at": str(rec.get("last_used_at") or rec.get("created_at") or stamp),
                },
            )
        imported.append(str(path))

    ui_files = [("", home / "ui-state.json")]
    ui_files += [(p.stem, p) for p in sorted((home / "ui-state").glob("*.json"))]
    for scope, path in ui_files:
        data = _read_json(path)
        if not isinstance(data, dict):
            continue
        for section, value in data.items():
            conn.execute(
                sa.text(
                    "INSERT OR IGNORE INTO ui_state (scope, section, value, updated_at) "
                    "VALUES (:scope, :section, :value, :updated_at)"
                ),
                {"scope": scope, "section": str(section), "value": json.dumps(value), "updated_at": stamp},
            )
        imported.append(str(path))

    conn.execute(
        sa.text("INSERT OR REPLACE INTO meta (key, value) VALUES ('imported_files', :value)"),
        {"value": json.dumps(imported)},
    )


def downgrade() -> None:
    # Imported rows are indistinguishable from later ones; nothing to undo.
    pass

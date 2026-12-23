"""Bring dusk.db up to this version of Dusk on first use.

After an update, the first Dusk process to open the database upgrades it:
1. It takes a lock file, so the web UI, CLI and MCP servers starting together do not all try.
2. A database from before Alembic (phase 1, PRAGMA user_version = 1) is marked as being at
   migration 0002, since it already has those tables and the import.
3. A database newer than this code (Dusk was downgraded) is refused rather than written to.
4. If migrations are due, the file is first copied to <DUSK_HOME>/backups/, then each
   migration runs in its own transaction. A failure stops at the last good migration and
   names the backup.

A process that keeps running across an update (an MCP server started by an agent, say) finds
the database newer than its code on its next use and asks to be restarted instead of writing.
"""

from __future__ import annotations

import datetime as dt
import fcntl
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from dusk.common.errors import DuskError
from dusk.constants import get_home
from dusk.db.engine import get_engine

MIGRATIONS_DIR = Path(__file__).with_name("migrations")
# The last migration a database created by phase 1 (before Alembic) already has.
PHASE_1_REVISION = "0002"
BACKUPS_KEPT = 10

_ready: dict[Path, str] = {}
_ready_lock = threading.Lock()


def alembic_config(connection=None) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["connection"] = connection
    return config


def scripts() -> ScriptDirectory:
    return ScriptDirectory.from_config(alembic_config())


def head_revision() -> str:
    head = scripts().get_current_head()
    assert head is not None
    return head


def current_revision(path: Path) -> str | None:
    """The migration the database is at, or None if it has none recorded."""
    with get_engine(path).connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


@contextmanager
def _file_lock(path: Path) -> Iterator[None]:
    lock_path = path.with_name(path.name + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def backup(path: Path, label: str) -> Path:
    """Copy the database with SQLite's backup API, which is safe while others use it."""
    folder = get_home() / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = folder / f"dusk-{label}-{stamp}.db"
    source = sqlite3.connect(path)
    try:
        dest = sqlite3.connect(target)
        try:
            source.backup(dest)
        finally:
            dest.close()
    finally:
        source.close()
    for old in sorted(folder.glob("dusk-*.db"))[:-BACKUPS_KEPT]:
        old.unlink(missing_ok=True)
    return target


def _known(revision: str) -> bool:
    try:
        return scripts().get_revision(revision) is not None
    except Exception:
        return False


def _inspect_unversioned(path: Path) -> tuple[bool, bool]:
    """For a database with no migration record: (is a phase 1 database, has any tables)."""
    with get_engine(path).connect() as conn:
        tables = set(inspect(conn).get_table_names())
        user_version = conn.exec_driver_sql("PRAGMA user_version").scalar()
    return user_version == 1 and "agent_sessions" in tables, bool(tables)


def ensure_ready(path: Path) -> str:
    """Upgrade the database to this code's latest migration if needed; return that migration."""
    path = path.resolve()
    with _ready_lock:
        if path in _ready:
            return _ready[path]
        head = head_revision()
        with _file_lock(path):
            engine = get_engine(path)
            current = current_revision(path)
            if current is None:
                phase_1, has_tables = _inspect_unversioned(path)
                if phase_1:
                    with engine.connect() as conn:
                        command.stamp(alembic_config(conn), PHASE_1_REVISION)
                        conn.commit()
                    current = PHASE_1_REVISION
                elif has_tables:
                    raise DuskError(
                        f"{path} has tables Dusk does not recognise and no migration record; "
                        "move it aside to let Dusk create a new one"
                    )
            if current is not None and not _known(current):
                raise DuskError(
                    f"{path} was upgraded by a newer version of Dusk (migration {current}); "
                    "update Dusk, or restore an older copy from "
                    f"{get_home() / 'backups'}"
                )
            if current != head:
                saved = backup(path, current) if current is not None else None
                try:
                    with engine.connect() as conn:
                        command.upgrade(alembic_config(conn), "head")
                        conn.commit()
                except Exception as exc:
                    where = f"; the database before the upgrade is saved at {saved}" if saved else ""
                    raise DuskError(
                        f"upgrading {path} to migration {head} failed: {exc}{where}"
                    ) from exc
        _ready[path] = head
        return head


def check_not_stale(session: Session, path: Path) -> None:
    """Refuse to work on a database that a newer Dusk upgraded after this process started."""
    expected = _ready.get(path.resolve())
    if expected is None:
        return
    found = session.execute(text("SELECT version_num FROM alembic_version")).scalar()
    if found != expected and not _known(found or ""):
        raise DuskError(
            f"{path} was upgraded by a newer version of Dusk (migration {found}) while this "
            "process was running; restart it"
        )


def status(path: Path) -> dict[str, object]:
    """Where the database stands, without changing it."""
    path = path.resolve()
    exists = path.exists()
    current = current_revision(path) if exists else None
    head = head_revision()
    # A phase 1 database has no migration record; its first use adopts it at PHASE_1_REVISION.
    adopt_at = None
    unrecognised = False
    if exists and current is None:
        phase_1, has_tables = _inspect_unversioned(path)
        if phase_1:
            adopt_at = PHASE_1_REVISION
        else:
            unrecognised = has_tables
    start = adopt_at or current
    pending: list[str] = []
    if start != head and not unrecognised:
        for script in scripts().iterate_revisions(head, start or "base"):
            pending.append(f"{script.revision}: {script.doc}")
        pending.reverse()
    return {
        "path": str(path),
        "exists": exists,
        "current": current,
        "head": head,
        "adopt_at": adopt_at,
        "unrecognised": unrecognised,
        "pending": pending,
        "known": current is None or _known(current),
    }

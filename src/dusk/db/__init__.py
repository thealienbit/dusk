"""Dusk's state database: <DUSK_HOME>/dusk.db (SQLite), through SQLAlchemy.

Use `session()` to read and `transaction()` to write. Both make sure the database exists and
is upgraded to this version of Dusk first (see `dusk.db.upgrade`).

Layout:
    engine.py      the SQLite engine and its settings
    models/        one module per entity (SQLAlchemy classes)
    migrations/    Alembic migrations, applied in order; never edit one that has shipped
    upgrade.py     upgrades the database on first use, with a lock and a backup
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy.orm import Session

from dusk.constants import get_home

DB_FILENAME = "dusk.db"

# Alembic logs each step at INFO, some while it is imported. Processes that turn logging on,
# as the MCP library does, would print them on every start, so only its warnings are kept.
logging.getLogger("alembic").setLevel(logging.WARNING)


def db_path() -> Path:
    return get_home() / DB_FILENAME


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


@contextmanager
def session(path: Path | None = None) -> Iterator[Session]:
    """A session for reading. Changes are not saved unless the caller commits.

    `path` defaults to the database of the current <DUSK_HOME>."""
    from dusk.db.engine import get_engine
    from dusk.db.upgrade import check_not_stale, ensure_ready

    path = path or db_path()
    ensure_ready(path)
    with Session(get_engine(path), expire_on_commit=False) as s:
        check_not_stale(s, path)
        yield s


@contextmanager
def transaction(path: Path | None = None) -> Iterator[Session]:
    """A session that writes: it takes the write lock up front and commits on success."""
    from dusk.db.engine import get_engine
    from dusk.db.upgrade import check_not_stale, ensure_ready

    path = path or db_path()
    ensure_ready(path)
    engine = get_engine(path).execution_options(dusk_write=True)
    with Session(engine, expire_on_commit=False) as s, s.begin():
        check_not_stale(s, path)
        yield s

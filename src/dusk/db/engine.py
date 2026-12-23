"""The SQLite engine for a database file, shared by every session in this process."""

from __future__ import annotations

import threading
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.pool import NullPool

_engines: dict[Path, Engine] = {}
_lock = threading.Lock()


def get_engine(path: Path) -> Engine:
    """The engine for `path`. Every use opens a fresh SQLite connection (no pooling), so it is
    safe from the web server's worker threads, MCP servers and the CLI at the same time."""
    path = path.resolve()
    with _lock:
        engine = _engines.get(path)
        if engine is None:
            path.parent.mkdir(parents=True, exist_ok=True)
            engine = create_engine(
                f"sqlite:///{path}", poolclass=NullPool, connect_args={"timeout": 10}
            )
            event.listen(engine, "connect", _on_connect)
            event.listen(engine, "begin", _on_begin)
            _engines[path] = engine
        return engine


def _on_connect(dbapi_connection, _record) -> None:
    # Let SQLAlchemy, not the sqlite3 module, decide when transactions start (see _on_begin).
    dbapi_connection.isolation_level = None
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA busy_timeout = 10000")
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.execute("PRAGMA journal_mode = WAL")
    cursor.close()


def _on_begin(connection) -> None:
    # Writers take the lock up front, so two writers queue instead of failing half way.
    immediate = connection.get_execution_options().get("dusk_write", False)
    connection.exec_driver_sql("BEGIN IMMEDIATE" if immediate else "BEGIN")

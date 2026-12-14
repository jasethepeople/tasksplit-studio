from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from .config import MIGRATIONS_DIR, db_path


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id() -> str:
    return str(uuid.uuid4())


def dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load(value, fallback=None):
    if fallback is None:
        fallback = {}
    try:
        return json.loads(value) if value else fallback
    except (json.JSONDecodeError, TypeError):
        return fallback


def connect() -> sqlite3.Connection:
    path = db_path()
    connection = sqlite3.connect(path, timeout=15, isolation_level="DEFERRED", check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=15000")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=FULL")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return connection


@contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def close(connection: sqlite3.Connection) -> None:
    try:
        connection.close()
    except Exception:
        pass


def init_db() -> None:
    connection = connect()
    try:
        connection.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
        connection.commit()
        for migration in sorted(Path(MIGRATIONS_DIR).glob("[0-9][0-9][0-9]_*.sql")):
            version = int(migration.name.split("_", 1)[0])
            if connection.execute("SELECT 1 FROM schema_migrations WHERE version=?", (version,)).fetchone():
                continue
            sql = migration.read_text(encoding="utf-8")
            connection.executescript("BEGIN IMMEDIATE;\n" + sql + f"\nINSERT INTO schema_migrations(version,applied_at) VALUES({version},'{now()}');\nCOMMIT;")
        connection.commit()
    finally:
        connection.close()

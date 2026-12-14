from __future__ import annotations

import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
FRONTEND_DIR = APP_DIR / "frontend"
MIGRATIONS_DIR = APP_DIR / "backend" / "migrations"
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 12_000
MAX_ARCHIVE_RATIO = 200
MAX_ARCHIVE_ENTRY_BYTES = 20 * 1024 * 1024
MAX_COMPRESSION_RATIO = MAX_ARCHIVE_RATIO
MAX_SOURCE_TEXT_CHARS = 350_000
MAX_ANALYSIS_CHARS = 350_000
MAX_BACKUP_BYTES = 250 * 1024 * 1024
MAX_REQUEST_BYTES = 30 * 1024 * 1024


def data_dir() -> Path:
    configured = os.environ.get("TASKSPLIT_DATA_DIR")
    path = Path(configured).expanduser() if configured else APP_DIR / "data"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        path.chmod(0o700)
    except OSError:
        pass
    return path.resolve()


def db_path() -> Path:
    return data_dir() / "tasksplit.sqlite3"


def host() -> str:
    value = os.environ.get("TASKSPLIT_HOST", "127.0.0.1").strip()
    if value != "127.0.0.1":
        raise ValueError("TaskSplit Studio binds to 127.0.0.1 only; network exposure is not supported")
    return value


def port() -> int:
    value = int(os.environ.get("TASKSPLIT_PORT", "8765"))
    if value < 1024 or value > 65535:
        raise ValueError("TASKSPLIT_PORT must be between 1024 and 65535")
    return value

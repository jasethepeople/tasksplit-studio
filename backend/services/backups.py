from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from ..config import data_dir, db_path
from ..db import connect, now
from ..security import ensure_within, sha256

MAX_BACKUP_BYTES = 300 * 1024 * 1024
MAX_BACKUP_ENTRIES = 50_000


def _source_entries(connection: sqlite3.Connection) -> dict[str, bytes]:
    entries = {}
    for row in connection.execute("SELECT storage_path,sha256 FROM project_sources").fetchall():
        relative = PurePosixPath(row["storage_path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Stored source path is invalid")
        path = ensure_within(data_dir(), data_dir() / Path(*relative.parts))
        if not path.is_file():
            raise ValueError(f"Source file is missing: {relative.name}")
        payload = path.read_bytes()
        if sha256(payload) != row["sha256"]:
            raise ValueError(f"Source integrity check failed: {relative.name}")
        entries[f"data/{relative.as_posix()}"] = payload
    return entries


def create_backup(connection: sqlite3.Connection) -> dict[str, Any]:
    root = data_dir()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temp_name = tempfile.mkstemp(prefix="tasksplit-backup-", suffix=".sqlite3", dir=root)
    os.close(fd)
    temp_db = Path(temp_name)
    try:
        source = sqlite3.connect(db_path())
        destination = sqlite3.connect(temp_db)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
        files = {"database.sqlite3": temp_db.read_bytes(), **_source_entries(connection)}
        manifest = {"created_at": now(), "algorithm": "sha256", "files": [{"path": path, "size_bytes": len(payload), "sha256": sha256(payload)} for path, payload in sorted(files.items())]}
        files["manifest.json"] = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        backup_path = root / "backups" / f"tasksplit-backup-{now().replace(':','').replace('-','')}.zip"
        backup_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with zipfile.ZipFile(backup_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=4) as archive:
            for path, payload in files.items():
                archive.writestr(path, payload)
        backup_path.chmod(0o600)
        payload = backup_path.read_bytes()
        return {"path": str(backup_path), "size_bytes": len(payload), "sha256": sha256(payload), "manifest": manifest}
    finally:
        temp_db.unlink(missing_ok=True)


def inspect_backup(payload: bytes) -> tuple[dict[str, bytes], dict[str, Any]]:
    if not payload or len(payload) > MAX_BACKUP_BYTES:
        raise ValueError(f"Backup must be between 1 byte and {MAX_BACKUP_BYTES // (1024*1024)} MB")
    try:
        archive = zipfile.ZipFile(__import__("io").BytesIO(payload))
    except zipfile.BadZipFile:
        raise ValueError("The uploaded file is not a valid ZIP backup") from None
    infos = archive.infolist()
    if len(infos) > MAX_BACKUP_ENTRIES:
        raise ValueError("Backup contains too many files")
    total_size = 0
    seen = set()
    for info in infos:
        path = PurePosixPath(info.filename)
        mode = (info.external_attr >> 16) & 0o170000
        if path.is_absolute() or ".." in path.parts or "\\" in info.filename or mode == 0o120000:
            raise ValueError("Backup contains an unsafe path or link")
        if info.filename in seen:
            raise ValueError("Backup contains duplicate paths")
        seen.add(info.filename)
        total_size += info.file_size
        if total_size > MAX_BACKUP_BYTES:
            raise ValueError("Uncompressed backup exceeds the size limit")
    if "manifest.json" not in seen or "database.sqlite3" not in seen:
        raise ValueError("Backup is missing its manifest or database")
    files = {info.filename: archive.read(info) for info in infos if info.filename != "manifest.json"}
    try:
        manifest = json.loads(archive.read("manifest.json"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("Backup manifest is invalid") from None
    expected = {item["path"]: item for item in manifest.get("files", []) if isinstance(item, dict) and "path" in item}
    if set(expected) != set(files):
        raise ValueError("Backup manifest does not match its file list")
    for path, content in files.items():
        item = expected[path]
        if int(item.get("size_bytes", -1)) != len(content) or item.get("sha256") != sha256(content):
            raise ValueError(f"Backup integrity check failed for {path}")
    fd, temp_name = tempfile.mkstemp(prefix="tasksplit-verify-", suffix=".sqlite3", dir=data_dir())
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        temp_path.write_bytes(files["database.sqlite3"])
        verify = sqlite3.connect(temp_path)
        try:
            result = verify.execute("PRAGMA integrity_check").fetchone()[0]
            if result != "ok":
                raise ValueError("Backup database failed SQLite integrity check")
            if verify.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Backup database contains broken foreign-key references")
        finally:
            verify.close()
    finally:
        temp_path.unlink(missing_ok=True)
    return files, manifest


def restore_backup(payload: bytes) -> dict[str, Any]:
    files, manifest = inspect_backup(payload)
    root = data_dir()
    database = db_path()
    stage = Path(tempfile.mkdtemp(prefix="tasksplit-restore-", dir=root))
    stage_sources = stage / "sources"
    stage_sources.mkdir(mode=0o700)
    try:
        for name, content in files.items():
            if name == "database.sqlite3":
                continue
            if not name.startswith("data/sources/"):
                raise ValueError("Backup contains an unsupported file path")
            rel = PurePosixPath(name).relative_to("data")
            target = ensure_within(stage, stage / Path(*rel.parts))
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            target.write_bytes(content)
            try:
                target.chmod(0o600)
            except OSError:
                pass
        staged_db = stage / "database.sqlite3"
        staged_db.write_bytes(files["database.sqlite3"])
        shutil.copy2(staged_db, stage / "database-validated.sqlite3")
        existing_source = root / "sources"
        old_source = stage / "old-sources"
        if existing_source.exists():
            os.replace(existing_source, old_source)
        os.replace(stage_sources, existing_source)
        try:
            for suffix in ("-wal", "-shm"):
                Path(str(database) + suffix).unlink(missing_ok=True)
            os.replace(staged_db, database)
        except Exception:
            if existing_source.exists():
                shutil.rmtree(existing_source, ignore_errors=True)
            if old_source.exists():
                os.replace(old_source, existing_source)
            raise
        with connect() as connection:
            connection.execute("PRAGMA integrity_check").fetchone()
        return {"restored": True, "file_count": len(files), "created_at": manifest.get("created_at"), "database_path": str(database)}
    finally:
        shutil.rmtree(stage, ignore_errors=True)

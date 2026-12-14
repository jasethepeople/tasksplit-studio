from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import stat
import subprocess
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any
from xml.etree import ElementTree

from ..config import MAX_ARCHIVE_BYTES, MAX_ARCHIVE_ENTRIES, MAX_ARCHIVE_ENTRY_BYTES, MAX_COMPRESSION_RATIO, MAX_UPLOAD_BYTES
from ..db import dump, new_id, now
from ..security import safe_filename, sha256, within

TEXT_EXTENSIONS = {
    ".md", ".markdown", ".txt", ".text", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf",
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".java", ".kt", ".go", ".rs", ".c", ".h",
    ".cpp", ".hpp", ".cs", ".php", ".rb", ".swift", ".sh", ".bash", ".zsh", ".sql", ".html", ".css",
    ".scss", ".xml", ".csv", ".geojson", ".graphql", ".proto", ".dockerfile", ".makefile", ".tf", ".r", ".jl",
}
LANGUAGES = {
    ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript/React", ".ts": "TypeScript", ".tsx": "TypeScript/React",
    ".java": "Java", ".kt": "Kotlin", ".go": "Go", ".rs": "Rust", ".c": "C", ".cpp": "C++", ".cs": "C#",
    ".php": "PHP", ".rb": "Ruby", ".swift": "Swift", ".sh": "Shell", ".sql": "SQL", ".html": "HTML", ".css": "CSS",
    ".r": "R", ".jl": "Julia", ".tf": "Terraform",
}
KEY_FILES = {
    "readme.md", "pyproject.toml", "requirements.txt", "package.json", "package-lock.json", "bun.lockb", "bun.lock",
    "go.mod", "cargo.toml", "pom.xml", "build.gradle", "dockerfile", "compose.yaml", "docker-compose.yml",
    "makefile", "pytest.ini", "tox.ini", "jest.config.js", "vitest.config.ts", "tsconfig.json", "openapi.yaml", "openapi.yml",
}


def _decode(data: bytes) -> str:
    for encoding in ("utf-8", "utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _docx_text(data: bytes) -> tuple[str, dict[str, Any]]:
    try:
        import io
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > MAX_ARCHIVE_ENTRY_BYTES:
                raise ValueError("DOCX document XML exceeds the extraction size limit")
            xml = archive.read("word/document.xml")
        root = ElementTree.fromstring(xml)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paragraphs = []
        for paragraph in root.findall(".//w:p", ns):
            value = "".join(node.text or "" for node in paragraph.findall(".//w:t", ns))
            if value.strip():
                paragraphs.append(value)
        return "\n".join(paragraphs), {"format": "docx", "paragraphs": len(paragraphs)}
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as exc:
        raise ValueError(f"Unable to read DOCX document: {exc}") from exc


def _pdf_text(data: bytes) -> tuple[str, str, dict[str, Any]]:
    executable = shutil.which("pdftotext")
    if not executable:
        return "", "not_inspected", {"format": "pdf", "reason": "pdftotext is not installed; original PDF preserved"}
    try:
        result = subprocess.run(
            [executable, "-", "-"], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=15, check=False, env={"PATH": os.environ.get("PATH", "")},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "", "not_inspected", {"format": "pdf", "reason": f"PDF text extraction failed: {type(exc).__name__}"}
    if result.returncode != 0:
        return "", "not_inspected", {"format": "pdf", "reason": "pdftotext could not extract this PDF; original preserved"}
    return _decode(result.stdout[:5 * 1024 * 1024]), "inspected", {"format": "pdf", "extractor": "pdftotext"}


def _safe_zip_path(name: str) -> bool:
    if "\\" in name or name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        return False
    normalized = PurePosixPath(name)
    if any(part in {"..", "."} for part in normalized.parts):
        return False
    return True


def _repo_inventory(data: bytes) -> tuple[str, str, dict[str, Any]]:
    import io
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError("Uploaded ZIP archive is malformed") from exc
    with archive:
        entries = archive.infolist()
        if len(entries) > MAX_ARCHIVE_ENTRIES:
            raise ValueError(f"ZIP contains more than {MAX_ARCHIVE_ENTRIES} entries")
        total_size = 0
        file_entries = []
        for info in entries:
            if not _safe_zip_path(info.filename):
                raise ValueError(f"Unsafe path in ZIP archive: {safe_filename(info.filename)}")
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise ValueError("ZIP archive contains a symbolic link; upload rejected")
            if info.is_dir():
                continue
            if info.file_size > MAX_ARCHIVE_ENTRY_BYTES:
                raise ValueError(f"ZIP entry exceeds the per-file size limit: {safe_filename(info.filename)}")
            total_size += info.file_size
            if total_size > MAX_ARCHIVE_BYTES:
                raise ValueError("ZIP expanded size exceeds the archive inspection limit")
            if info.file_size and (info.compress_size == 0 or info.file_size / max(info.compress_size, 1) > MAX_COMPRESSION_RATIO):
                raise ValueError("ZIP compression ratio exceeds the safe inspection limit")
            file_entries.append(info)

        languages: dict[str, int] = {}
        categories: dict[str, int] = {"documentation": 0, "tests": 0, "configuration": 0, "source": 0, "other": 0}
        inventory = []
        highlights = []
        for info in file_entries:
            path = PurePosixPath(info.filename)
            ext = path.suffix.lower()
            lang = LANGUAGES.get(ext)
            if lang:
                languages[lang] = languages.get(lang, 0) + 1
            lower = path.name.lower()
            parts_lower = [part.lower() for part in path.parts]
            if lower.startswith("readme") or lower in {"contributing.md", "architecture.md"}:
                kind = "documentation"
            elif any(part in {"test", "tests", "spec", "specs"} for part in parts_lower) or re.search(r"(test|spec)[_.-]", lower):
                kind = "tests"
            elif lower in KEY_FILES or lower.endswith((".yaml", ".yml", ".toml", ".ini", ".cfg")):
                kind = "configuration"
            elif lang:
                kind = "source"
            else:
                kind = "other"
            categories[kind] += 1
            entry = {"path": info.filename, "size_bytes": info.file_size, "language": lang or "", "kind": kind}
            inventory.append(entry)
            if lower in KEY_FILES or lower.startswith("readme"):
                if info.file_size <= 128 * 1024 and len(highlights) < 30:
                    try:
                        content = _decode(archive.read(info))
                        highlights.append({"path": info.filename, "text": content[:12_000]})
                    except (OSError, RuntimeError, zipfile.BadZipFile):
                        pass

    summary = [
        "Repository archive inventory (no extraction and no code execution):",
        f"Files: {len(file_entries)}; expanded bytes: {total_size}.",
        "Languages: " + (", ".join(f"{name} ({count})" for name, count in sorted(languages.items())) or "not identified"),
        "File groups: " + ", ".join(f"{name} ({count})" for name, count in categories.items()),
        "Selected documentation and dependency/configuration files follow.",
    ]
    for item in highlights:
        summary.append(f"\n--- {item['path']} ---\n{item['text']}")
    return "\n".join(summary), "inspected", {
        "format": "zip", "entry_count": len(file_entries), "expanded_bytes": total_size,
        "languages": languages, "categories": categories, "files": inventory,
        "highlights": [{"path": item["path"], "sha256": sha256(item["text"]), "bytes": len(item["text"].encode("utf-8"))} for item in highlights],
        "execution": "not performed",
    }


def inspect_source(filename: str, data: bytes) -> tuple[str, str, str, dict[str, Any]]:
    clean_name = safe_filename(filename)
    suffix = Path(clean_name).suffix.lower()
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError(f"File exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MiB upload limit")
    if suffix == ".zip":
        text, status, inventory = _repo_inventory(data)
        return "application/zip", "repository", text, {**inventory, "inspected_status": status}
    if suffix == ".docx":
        text, inventory = _docx_text(data)
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "document", text, {**inventory, "inspected_status": "inspected"}
    if suffix == ".pdf":
        text, status, inventory = _pdf_text(data)
        return "application/pdf", "document", text, {**inventory, "inspected_status": status}
    if suffix not in TEXT_EXTENSIONS and len(data) > 0:
        if b"\x00" in data[:8192]:
            return "application/octet-stream", "document", "", {"format": suffix or "unknown", "inspected_status": "unsupported", "reason": "Binary file retained without text extraction"}
    if suffix == ".json":
        decoded = _decode(data)
        try:
            parsed = json.loads(decoded)
            inventory = {"format": "json", "valid": True, "top_level_type": type(parsed).__name__}
        except json.JSONDecodeError as exc:
            inventory = {"format": "json", "valid": False, "error": f"Line {exc.lineno}, column {exc.colno}: {exc.msg}"}
        return "application/json", "document", decoded, inventory
    media_type = mimetypes.guess_type(clean_name)[0] or "text/plain"
    return media_type, "document", _decode(data), {"format": suffix.lstrip(".") or "text", "inspected_status": "inspected"}


def persist_source(project_id: str, filename: str, data: bytes) -> dict[str, Any]:
    clean_name = safe_filename(filename)
    media_type, source_kind, extracted, inventory = inspect_source(clean_name, data)
    from ..config import data_dir
    root = data_dir().resolve()
    source_dir = within(root / "sources", root / "sources" / project_id)
    source_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    source_id = new_id()
    stored = within(source_dir, source_dir / f"{source_id}-{clean_name}")
    with stored.open("xb") as handle:
        handle.write(data)
    try:
        stored.chmod(0o600)
    except OSError:
        pass
    return {
        "id": source_id, "filename": clean_name, "media_type": media_type, "source_kind": source_kind,
        "size_bytes": len(data), "sha256": sha256(data), "storage_path": stored.relative_to(root).as_posix(),
        "extracted_text": extracted, "inspected_status": inventory.get("inspected_status", "inspected"),
        "inventory_json": dump(inventory), "created_at": now(),
    }

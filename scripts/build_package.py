"""Package-building utility for TaskSplit Studio.

Writes dist/tasksplit-studio.zip from the current source tree, excluding
runtime and generated content: the local database and anything else under
data/ (except the tracked .gitkeep placeholder), provider secrets, Python
caches, generated exports, and the dist/ output directory itself.

Usage: python3 scripts/build_package.py [output-path]
Standard library only, matching the rest of the project.
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "dist" / "tasksplit-studio.zip"

EXCLUDED_DIRS = {"__pycache__", ".git", ".pytest_cache", "dist"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".sqlite3", ".sqlite3-shm", ".sqlite3-wal", ".tmp"}


def iter_package_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if any(part in EXCLUDED_DIRS for part in relative.parts):
            continue
        if not path.is_file():
            continue
        # data/ holds runtime state (database, sources, exports, backups,
        # secrets); only the tracked placeholder ships in the package.
        if relative.parts[0] == "data" and relative.name != ".gitkeep":
            continue
        if path.suffix in EXCLUDED_SUFFIXES:
            continue
        files.append(relative)
    return files


def build(output: Path) -> Path:
    files = iter_package_files(ROOT)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for relative in files:
            archive.write(ROOT / relative, relative.as_posix())
    print(f"Wrote {output} ({len(files)} files, {output.stat().st_size} bytes)")
    return output


if __name__ == "__main__":
    target = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_OUTPUT
    build(target)

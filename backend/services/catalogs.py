from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

CATALOG_DIR = Path(__file__).resolve().parent.parent / "catalogs"
_COMPONENT_FIELDS = {"key", "name", "category", "purpose", "patterns"}
_CATALOG_FIELDS = {"id", "name", "description", "components"}
_ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _built_in_keys() -> set[str]:
    from .analyzer import COMPONENTS

    return {item["key"] for item in COMPONENTS}


def _validate_catalog(value: Any, path: Path, built_in_keys: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("catalog must be a JSON object")
    if set(value) != _CATALOG_FIELDS:
        missing = sorted(_CATALOG_FIELDS - set(value))
        extra = sorted(set(value) - _CATALOG_FIELDS)
        details = []
        if missing:
            details.append("missing fields: " + ", ".join(missing))
        if extra:
            details.append("unsupported fields: " + ", ".join(extra))
        raise ValueError("catalog fields are invalid (" + "; ".join(details) + ")")
    catalog_id = value["id"]
    if not isinstance(catalog_id, str) or not _ID_PATTERN.fullmatch(catalog_id):
        raise ValueError("id must be a lowercase hyphenated identifier")
    if catalog_id != path.stem:
        raise ValueError("id must match the JSON filename")
    for field in ("name", "description"):
        if not isinstance(value[field], str) or not value[field].strip():
            raise ValueError(f"{field} must be a non-empty string")
    components = value["components"]
    if not isinstance(components, list) or not components:
        raise ValueError("components must be a non-empty list")
    seen: set[str] = set()
    clean_components = []
    for index, item in enumerate(components):
        if not isinstance(item, dict) or set(item) != _COMPONENT_FIELDS:
            raise ValueError(f"component {index + 1} must contain exactly: " + ", ".join(sorted(_COMPONENT_FIELDS)))
        for field in _COMPONENT_FIELDS:
            if not isinstance(item[field], str) or not item[field].strip():
                raise ValueError(f"component {index + 1} field {field!r} must be a non-empty string")
        key = item["key"]
        if key in seen:
            raise ValueError(f"duplicate component key {key!r}")
        if key in built_in_keys:
            raise ValueError(f"component key {key!r} collides with a built-in key")
        seen.add(key)
        try:
            re.compile(item["patterns"])
        except re.error as exc:
            raise ValueError(f"component {key!r} has an invalid regex: {exc}") from None
        clean_components.append({field: item[field] for field in ("key", "name", "category", "purpose", "patterns")})
    return {
        "id": catalog_id,
        "name": value["name"].strip(),
        "description": value["description"].strip(),
        "components": clean_components,
    }


def load_catalogs(directory: str | Path | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """Load and validate local JSON catalogs; invalid files are skipped with warnings."""
    catalog_dir = Path(directory) if directory is not None else CATALOG_DIR
    if not catalog_dir.exists():
        return [], []
    built_in_keys = _built_in_keys()
    catalogs: list[dict[str, Any]] = []
    warnings: list[str] = []
    seen_ids: set[str] = set()
    for path in sorted(catalog_dir.glob("*.json"), key=lambda item: item.name.casefold()):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            catalog = _validate_catalog(value, path, built_in_keys)
            if catalog["id"] in seen_ids:
                raise ValueError(f"duplicate catalog id {catalog['id']!r}")
            seen_ids.add(catalog["id"])
            catalogs.append(catalog)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            warnings.append(f"Catalog {path.name!r} was skipped: {exc}")
    return catalogs, warnings


def find_catalog(catalog_id: str, directory: str | Path | None = None) -> tuple[dict[str, Any] | None, list[str]]:
    catalogs, warnings = load_catalogs(directory)
    return next((item for item in catalogs if item["id"] == catalog_id), None), warnings


def catalog_options(directory: str | Path | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    from .analyzer import COMPONENTS

    catalogs, warnings = load_catalogs(directory)
    options = [{
        "id": None,
        "name": "Generic built-in",
        "description": "Use the built-in general-purpose component vocabulary.",
        "components": [item["name"] for item in COMPONENTS],
    }]
    options.extend({
        "id": catalog["id"],
        "name": catalog["name"],
        "description": catalog["description"],
        "components": [item["name"] for item in catalog["components"]],
    } for catalog in catalogs)
    return options, warnings

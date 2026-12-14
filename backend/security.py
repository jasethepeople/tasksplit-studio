from __future__ import annotations

import hashlib
import ipaddress
import os
import re
import uuid
from pathlib import Path
from urllib.parse import urlsplit


def sha256(payload: bytes | str) -> str:
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def safe_filename(name: str, max_length: int = 140) -> str:
    name = str(name or "upload").replace("\\", "/").split("/")[-1]
    name = "".join(char for char in name if char.isprintable() and char not in "\x00")
    name = re.sub(r"[^\w.() -]", "_", name, flags=re.UNICODE).strip(" .")
    if name in {"", ".", ".."}:
        name = "upload"
    if len(name) > max_length:
        suffix = Path(name).suffix[:20]
        name = name[: max(1, max_length - len(suffix))] + suffix
    return name


def ensure_within(root: Path, target: Path) -> Path:
    root = root.resolve()
    resolved = target.resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError:
        raise ValueError("Path escapes the permitted data directory") from None
    return resolved


within = ensure_within


def validate_endpoint(value: str) -> str:
    value = str(value).strip()
    if not value or len(value) > 2000 or any(char in value for char in "\r\n"):
        raise ValueError("Provider endpoint is required and must be a valid URL")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("Provider endpoint must be an HTTP(S) URL without embedded credentials or a fragment")
    try:
        port = parsed.port
    except ValueError:
        raise ValueError("Provider endpoint port is invalid") from None
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Provider endpoint port is invalid")
    return value.rstrip("/")


def write_secret(root: Path, secret: str) -> str:
    if not secret:
        return ""
    secret_dir = root / "secrets"
    secret_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        secret_dir.chmod(0o700)
    except OSError:
        pass
    secret_ref = str(uuid.uuid4())
    path = ensure_within(secret_dir, secret_dir / f"{secret_ref}.secret")
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(secret)
    return secret_ref


def read_secret(root: Path, secret_ref: str) -> str:
    try:
        secret_ref = str(uuid.UUID(str(secret_ref)))
    except (ValueError, TypeError):
        return ""
    path = ensure_within(root / "secrets", root / "secrets" / f"{secret_ref}.secret")
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def load_secret(secret_ref: str) -> str:
    from .config import data_dir
    return read_secret(data_dir(), secret_ref)


def delete_secret(root: Path, secret_ref: str) -> None:
    try:
        secret_ref = str(uuid.UUID(str(secret_ref)))
    except (ValueError, TypeError):
        return
    path = ensure_within(root / "secrets", root / "secrets" / f"{secret_ref}.secret")
    path.unlink(missing_ok=True)


_SECRET_PATTERNS = [
    (re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;\"']+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(api[_ -]?key\s*[:=]\s*)[^\s,;\"']+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(x-api-key\s*[:=]\s*)[^\s,;\"']+"), r"\1[REDACTED]"),
    (re.compile(r"\b(?:sk|rk|pk|whsec|AIza|ghp|github_pat)-[A-Za-z0-9_\-]{12,}\b"), "[REDACTED]"),
]


def redact(value: str) -> str:
    text = str(value)
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text

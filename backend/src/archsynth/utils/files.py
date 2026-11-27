"""Safe filesystem, upload validation, and hashing utilities."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Iterable, Sequence

SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]")


class PathSecurityError(ValueError):
    """Raised when a file path attempts traversal or violates allowlists."""


def ensure_safe_path(target: str | Path, allowed_roots: Sequence[Path]) -> Path:
    """Resolve target path and ensure it resides within at least one allowed root."""
    if not allowed_roots:
        raise PathSecurityError("No allowed filesystem roots configured")
    resolved = Path(target).expanduser().resolve()
    for root in allowed_roots:
        resolved_root = root.expanduser().resolve()
        try:
            resolved.relative_to(resolved_root)
            return resolved
        except ValueError:
            continue
    raise PathSecurityError(
        f"Path {target!r} escapes allowed root directories. "
        "Add its parent folder to ARCHSYNTH_ALLOWED_LOCAL_ROOTS or upload a .zip archive."
    )


def sanitize_filename(filename: str) -> str:
    """Sanitize an uploaded filename to prevent path separators and control characters."""
    base = Path(filename).name
    cleaned = SAFE_FILENAME_RE.sub("_", base).strip("._")
    if not cleaned:
        raise PathSecurityError("Invalid or empty filename")
    return cleaned[:128]


def validate_extension(filename: str, allowed_extensions: Iterable[str]) -> str:
    """Verify file extension is in the allowlist (case-insensitive) and return it."""
    ext = Path(filename).suffix.lower()
    normalized = {e.lower() if e.startswith(".") else f".{e.lower()}" for e in allowed_extensions}
    if ext not in normalized:
        raise PathSecurityError(f"Unsupported file extension {ext!r}; allowed: {sorted(normalized)}")
    return ext


def read_limited_bytes(path: Path, max_bytes: int) -> bytes:
    """Read file bytes enforcing a strict upper size limit."""
    size = path.stat().st_size
    if size > max_bytes:
        raise PathSecurityError(f"File {path.name} exceeds max size ({size} > {max_bytes} bytes)")
    return path.read_bytes()


def sha256_text(content: str) -> str:
    """Compute SHA-256 hex digest for UTF-8 text."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()

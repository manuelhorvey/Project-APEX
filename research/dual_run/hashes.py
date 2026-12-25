"""SHA-256 helpers and canonical JSON for dual-run artefacts."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from pathlib import Path

__all__ = [
    "canonical_json_dumps",
    "sha256_bytes",
    "sha256_file",
]


def sha256_bytes(data: bytes) -> str:
    """Return the SHA-256 hex digest of ``data``."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str) -> str:
    """Return the SHA-256 hex digest of a file's raw bytes."""
    file_path = Path(path)
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _json_default(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, tuple):
        return list(value)
    msg = f"Object of type {type(value).__name__} is not JSON serializable"
    raise TypeError(msg)


def canonical_json_dumps(payload: object) -> str:
    """Serialize ``payload`` as canonical JSON with a trailing newline.

    Canonical form uses ``indent=2``, ``sort_keys=True``, and UTF-8 text.
    """
    text = json.dumps(
        payload,
        indent=2,
        sort_keys=True,
        ensure_ascii=True,
        default=_json_default,
    )
    if not text.endswith("\n"):
        text += "\n"
    return text

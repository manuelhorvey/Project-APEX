"""SHA-256 helpers and canonical JSON for visual-analytics artefacts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def canonical_json_bytes(payload: object) -> bytes:
    """Serialize ``payload`` to canonical UTF-8 JSON bytes (sorted keys)."""
    text = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        default=str,
    )
    return text.encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    """Return the hex SHA-256 digest of ``data``."""
    return hashlib.sha256(data).hexdigest()


def sha256_json(payload: object) -> str:
    """Return the hex SHA-256 digest of canonical JSON for ``payload``."""
    return sha256_bytes(canonical_json_bytes(payload))


def sha256_file(path: Path) -> str:
    """Return the hex SHA-256 digest of a file's raw bytes."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write ``data`` atomically via tmp + replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def atomic_write_text(path: Path, text: str) -> str:
    """Atomically write UTF-8 text and return the SHA-256 of the bytes."""
    data = text.encode("utf-8")
    atomic_write_bytes(path, data)
    return sha256_bytes(data)


def atomic_write_json(path: Path, payload: object) -> str:
    """Atomically write canonical JSON plus a trailing newline."""
    data = canonical_json_bytes(payload) + b"\n"
    atomic_write_bytes(path, data)
    return sha256_bytes(data)

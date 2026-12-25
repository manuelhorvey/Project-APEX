"""Append-only, SHA-256 hash-chained governance audit trail (JSONL).

Each line is a canonical JSON object with entry fields plus seq, prev_hash and
entry_hash. entry_hash = sha256(canonical JSON of the record without entry_hash).
Appends are serialised across processes with an exclusive flock on a lock file.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any

from apex.domain import GovernanceError
from apex.governance.interfaces import AuditEntry
from apex.observability import get_logger

__all__ = [
    "GENESIS_HASH",
    "AuditTrailVerification",
    "HashChainedAuditTrail",
    "canonical_json",
]

GENESIS_HASH = "0" * 64

_logger = get_logger("apex.governance.audit")


def canonical_json(payload: Mapping[str, Any]) -> str:
    """Canonical JSON: sorted keys, compact separators, ASCII escapes."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _hash(record: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_json(record).encode("utf-8")).hexdigest()


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    lock = path.with_suffix(path.suffix + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


@dataclass(frozen=True, slots=True)
class AuditTrailVerification:
    """Result of verifying an audit trail chain."""

    valid: bool
    entry_count: int
    last_hash: str
    error: str | None = None


def _entry_to_record(entry: AuditEntry) -> dict[str, Any]:
    ts = entry.timestamp
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return {
        "entry_id": entry.entry_id,
        "timestamp": ts.astimezone(UTC).isoformat(),
        "actor": entry.actor,
        "action": entry.action,
        "subject_id": entry.subject_id,
        "details": dict(entry.details),
    }


class HashChainedAuditTrail:
    """AuditTrail implementation storing immutable, hash-chained entries."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, entry: AuditEntry) -> None:
        """Append an immutable governance event; refuses if the chain is corrupt."""
        if not entry.actor or not entry.action:
            raise GovernanceError("Audit entries require a non-empty actor and action")
        with _locked(self.path):
            ver = self._verify_unlocked(allow_missing=True)
            if not ver.valid:
                raise GovernanceError(
                    f"Audit trail {self.path} is corrupt; refusing append: {ver.error}"
                )
            rec = _entry_to_record(entry)
            rec["seq"] = ver.entry_count
            rec["prev_hash"] = ver.last_hash
            rec["entry_hash"] = _hash(rec)
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
            try:
                os.write(fd, (canonical_json(rec) + "\n").encode("utf-8"))
                os.fsync(fd)
            finally:
                os.close(fd)

    def read_entries(self) -> list[AuditEntry]:
        """Return all entries (raises GovernanceError if the chain is invalid)."""
        ver = self.verify()
        if not ver.valid:
            raise GovernanceError(f"Audit trail invalid: {ver.error}")
        out: list[AuditEntry] = []
        for rec in self._records():
            out.append(
                AuditEntry(
                    entry_id=str(rec["entry_id"]),
                    timestamp=datetime.fromisoformat(str(rec["timestamp"])),
                    actor=str(rec["actor"]),
                    action=str(rec["action"]),
                    subject_id=str(rec["subject_id"]),
                    details=MappingProxyType(dict(rec.get("details") or {})),
                )
            )
        return out

    def _records(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        recs: list[dict[str, Any]] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                if isinstance(rec, dict):
                    recs.append(rec)
        return recs

    def verify(self) -> AuditTrailVerification:
        """Verify sequence, linkage and hashes of every entry."""
        with _locked(self.path):
            return self._verify_unlocked(allow_missing=True)

    def _verify_unlocked(self, *, allow_missing: bool) -> AuditTrailVerification:
        if not self.path.exists():
            if allow_missing:
                return AuditTrailVerification(True, 0, GENESIS_HASH)
            return AuditTrailVerification(False, 0, GENESIS_HASH, "missing")
        raw = self.path.read_bytes()
        if raw and not raw.endswith(b"\n"):
            return AuditTrailVerification(False, 0, GENESIS_HASH, "torn final line")
        prev = GENESIS_HASH
        count = 0
        try:
            for idx, line in enumerate(raw.decode("utf-8").split("\n")):
                if not line.strip():
                    continue
                rec = json.loads(line)
                if not isinstance(rec, dict):
                    return AuditTrailVerification(False, count, prev, f"line {idx + 1}")
                if rec.get("seq") != count or rec.get("prev_hash") != prev:
                    return AuditTrailVerification(
                        False, count, prev, f"line {idx + 1}: sequence/link mismatch"
                    )
                body = {k: v for k, v in rec.items() if k != "entry_hash"}
                if rec.get("entry_hash") != _hash(body):
                    return AuditTrailVerification(
                        False, count, prev, f"line {idx + 1}: entry_hash mismatch"
                    )
                prev = str(rec["entry_hash"])
                count += 1
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return AuditTrailVerification(False, count, prev, f"parse error: {exc}")
        return AuditTrailVerification(True, count, prev)

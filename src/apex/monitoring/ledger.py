"""Append-only, SHA-256 hash-chained JSONL ledger compatible with `apexlive` ledgers.

The on-disk format is byte-compatible with `research/live/src/apexlive/ledger.py`:
one canonical JSON object per line (`sort_keys=True`, compact separators, ASCII),
fields `seq` (0-based, contiguous), `prev_hash`, `record_hash` and `record_type`,
where `record_hash = sha256(canonical_json(record without record_hash))` and the
first record is a `header` whose `prev_hash` is 64 zeros.

Appends take an exclusive `fcntl.flock` on `<ledger>.lock` and re-read the tail
under the lock, so several processes may append to the same ledger safely.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any

from apex.domain import ApexError, LedgerEvent
from apex.observability import MetricsRegistry, get_logger

__all__ = [
    "GENESIS_PREV_HASH",
    "RESERVED_RECORD_KEYS",
    "HashChainedLedgerStore",
    "LedgerIntegrityError",
    "LedgerVerification",
    "canonical_json",
    "compute_record_hash",
    "read_ledger_records",
    "verify_ledger_file",
]

GENESIS_PREV_HASH = "0" * 64
RESERVED_RECORD_KEYS = frozenset({"seq", "prev_hash", "record_hash", "record_type"})

_logger = get_logger("apex.monitoring.ledger")


class LedgerIntegrityError(ApexError):
    """Raised when a ledger cannot be appended to because its chain is invalid."""


def canonical_json(payload: Mapping[str, Any]) -> str:
    """Serialize `payload` exactly as `apexlive.ledger._canonical_json` does."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def compute_record_hash(record_without_hash: Mapping[str, Any]) -> str:
    """SHA-256 hex digest of the canonical JSON form of a record without its hash."""
    return hashlib.sha256(
        canonical_json(record_without_hash).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True, slots=True)
class LedgerVerification:
    """Outcome of verifying one hash-chained JSONL ledger."""

    path: Path
    valid: bool
    record_count: int
    decision_count: int
    forecast_commit_sha: str | None
    last_hash: str
    error: str | None = None
    record_hashes: tuple[str, ...] = field(default=())


def _fail(
    path: Path,
    count: int,
    decisions: int,
    forecast: str | None,
    last: str,
    hashes: list[str],
    error: str,
) -> LedgerVerification:
    return LedgerVerification(
        path=path,
        valid=False,
        record_count=count,
        decision_count=decisions,
        forecast_commit_sha=forecast,
        last_hash=last,
        error=error,
        record_hashes=tuple(hashes),
    )


def verify_ledger_file(path: Path) -> LedgerVerification:
    """Verify hash chain, sequence numbering, header presence and trailing newline.

    Mirrors `apexlive.ledger.verify_ledger` and additionally rejects a file whose
    final line is not newline-terminated (a torn write), which would otherwise be
    silently extended by the next append.
    """
    p = Path(path)
    if not p.exists():
        return _fail(p, 0, 0, None, GENESIS_PREV_HASH, [], "Ledger file does not exist")

    expected_prev = GENESIS_PREV_HASH
    count = 0
    decisions = 0
    forecast: str | None = None
    hashes: list[str] = []
    try:
        raw_bytes = p.read_bytes()
        if raw_bytes and not raw_bytes.endswith(b"\n"):
            return _fail(
                p,
                0,
                0,
                None,
                GENESIS_PREV_HASH,
                [],
                "Truncated final line (no newline)",
            )
        text = raw_bytes.decode("utf-8")
        for idx, raw_line in enumerate(text.split("\n")):
            line = raw_line.strip()
            if not line:
                continue
            rec: Any = json.loads(line)
            if not isinstance(rec, dict):
                return _fail(
                    p,
                    count,
                    decisions,
                    forecast,
                    expected_prev,
                    hashes,
                    f"Line {idx + 1}: record is not a JSON object",
                )
            if rec.get("seq") != count:
                return _fail(
                    p,
                    count,
                    decisions,
                    forecast,
                    expected_prev,
                    hashes,
                    f"Line {idx + 1}: expected seq={count}, got {rec.get('seq')}",
                )
            if rec.get("prev_hash") != expected_prev:
                return _fail(
                    p,
                    count,
                    decisions,
                    forecast,
                    expected_prev,
                    hashes,
                    f"Line {idx + 1}: prev_hash mismatch",
                )
            recorded_hash = rec.get("record_hash")
            without_hash = {k: v for k, v in rec.items() if k != "record_hash"}
            if recorded_hash != compute_record_hash(without_hash):
                return _fail(
                    p,
                    count,
                    decisions,
                    forecast,
                    expected_prev,
                    hashes,
                    f"Line {idx + 1}: record_hash tampered or corrupted",
                )
            if count == 0:
                if rec.get("record_type") != "header":
                    return _fail(
                        p,
                        count,
                        decisions,
                        forecast,
                        expected_prev,
                        hashes,
                        "First record must be a header",
                    )
                if rec.get("forecast_commit_sha") is not None:
                    forecast = str(rec["forecast_commit_sha"])
            elif rec.get("record_type") == "decision":
                decisions += 1
            expected_prev = str(recorded_hash)
            hashes.append(expected_prev)
            count += 1
    except (
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        KeyError,
        TypeError,
    ) as exc:
        return _fail(
            p, count, decisions, forecast, expected_prev, hashes, f"Parse error: {exc}"
        )

    if count == 0:
        return _fail(p, 0, 0, None, GENESIS_PREV_HASH, [], "Ledger is empty")
    return LedgerVerification(
        path=p,
        valid=True,
        record_count=count,
        decision_count=decisions,
        forecast_commit_sha=forecast,
        last_hash=expected_prev,
        record_hashes=tuple(hashes),
    )


def read_ledger_records(path: Path) -> list[dict[str, Any]]:
    """Read all records of a ledger (no verification)."""
    p = Path(path)
    if not p.exists():
        return []
    records: list[dict[str, Any]] = []
    with p.open("r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if s:
                rec = json.loads(s)
                if isinstance(rec, dict):
                    records.append(rec)
    return records


@contextmanager
def ledger_lock(path: Path) -> Iterator[None]:
    """Hold an exclusive inter-process lock for `path` (same lock file as apexlive)."""
    lock_path = path.with_suffix(path.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as lfh:
        fcntl.flock(lfh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lfh.fileno(), fcntl.LOCK_UN)


def _iso_utc(ts: datetime) -> str:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return ts.astimezone(UTC).isoformat()


class HashChainedLedgerStore:
    """`LedgerStore` implementation over an apexlive-compatible JSONL file.

    The store never rewrites or truncates existing content: it only appends.
    Opening an existing ledger with an invalid chain raises `LedgerIntegrityError`
    on the next append (fail closed).
    """

    def __init__(
        self,
        path: Path,
        *,
        metrics: MetricsRegistry | None = None,
        verify_on_every_append: bool = True,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._metrics = metrics
        self._verify_on_every_append = verify_on_every_append
        self._cached_head: tuple[int, str] | None = None

    # -- LedgerStore protocol -------------------------------------------------
    def append(self, event: LedgerEvent) -> LedgerEvent:
        """Append `event` as a hash-chained record and return the persisted event.

        `event.event_type` becomes `record_type`; `event.payload` keys are written
        at the top level of the record (apexlive layout). Reserved keys in the
        payload are rejected.
        """
        record_type = event.event_type
        if not record_type:
            raise ValueError("LedgerEvent.event_type must be non-empty")
        payload = dict(event.payload)
        clash = RESERVED_RECORD_KEYS.intersection(payload)
        if clash:
            raise ValueError(f"Payload may not set reserved keys: {sorted(clash)}")
        body: dict[str, Any] = dict(payload)
        body["record_type"] = record_type
        body.setdefault("written_at_utc", _iso_utc(event.timestamp))
        if event.correlation_id:
            body.setdefault("correlation_id", event.correlation_id)
        rec = self.append_record(record_type, body, _body_complete=True)
        return LedgerEvent(
            sequence=int(rec["seq"]),
            event_type=record_type,
            timestamp=event.timestamp,
            payload=MappingProxyType(
                {
                    k: v
                    for k, v in rec.items()
                    if k not in ("seq", "prev_hash", "record_hash")
                }
            ),
            prev_hash=str(rec["prev_hash"]),
            event_hash=str(rec["record_hash"]),
            correlation_id=event.correlation_id,
        )

    def verify_chain(self) -> bool:
        """Return True iff the stored chain verifies."""
        return verify_ledger_file(self.path).valid

    # -- apexlive-compatible helpers -----------------------------------------
    def write_header(self, header: Mapping[str, Any]) -> dict[str, Any]:
        """Write the genesis header if the ledger is empty; idempotent otherwise."""
        with ledger_lock(self.path):
            if self.path.exists() and self.path.stat().st_size > 0:
                return read_ledger_records(self.path)[0]
            body = {k: v for k, v in header.items() if k not in RESERVED_RECORD_KEYS}
            body["record_type"] = "header"
            body.setdefault("written_at_utc", datetime.now(UTC).isoformat())
            body.setdefault("mode", "LIVE_SHADOW_NO_ORDERS")
            body["seq"] = 0
            body["prev_hash"] = GENESIS_PREV_HASH
            full = self._write_locked(body)
            self._cached_head = (1, str(full["record_hash"]))
            return full

    def append_record(
        self,
        record_type: str,
        payload: Mapping[str, Any],
        *,
        _body_complete: bool = False,
    ) -> dict[str, Any]:
        """Append a non-header record chained to the tail (multi-process safe)."""
        if record_type == "header":
            raise ValueError("Use write_header() for the header record")
        with ledger_lock(self.path):
            if self._verify_on_every_append or self._cached_head is None:
                ver = verify_ledger_file(self.path)
                if not ver.valid:
                    _logger.error(
                        "Refusing append to invalid ledger %s: %s", self.path, ver.error
                    )
                    raise LedgerIntegrityError(
                        f"Cannot append to ledger {self.path}: {ver.error}"
                    )
                seq = ver.record_count
                prev_hash = ver.last_hash
            else:
                seq, prev_hash = self._cached_head
            if _body_complete:
                body = dict(payload)
            else:
                clash = RESERVED_RECORD_KEYS.intersection(payload)
                if clash:
                    raise ValueError(
                        f"Payload may not set reserved keys: {sorted(clash)}"
                    )
                body = dict(payload)
                body["record_type"] = record_type
                body.setdefault("written_at_utc", datetime.now(UTC).isoformat())
            body["seq"] = seq
            body["prev_hash"] = prev_hash
            full = self._write_locked(body)
            self._cached_head = (seq + 1, str(full["record_hash"]))
            return full

    def read_records(self) -> list[dict[str, Any]]:
        """Return all records."""
        return read_ledger_records(self.path)

    def head(self) -> tuple[int, str]:
        """Return `(record_count, head_hash)` of the verified ledger."""
        ver = verify_ledger_file(self.path)
        if not ver.valid:
            raise LedgerIntegrityError(f"Ledger {self.path} invalid: {ver.error}")
        return ver.record_count, ver.last_hash

    def _write_locked(self, record_without_hash: dict[str, Any]) -> dict[str, Any]:
        record_hash = compute_record_hash(record_without_hash)
        full = dict(record_without_hash)
        full["record_hash"] = record_hash
        line = (canonical_json(full) + "\n").encode("utf-8")
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(fd, line)
            os.fsync(fd)
        finally:
            os.close(fd)
        if self._metrics is not None:
            self._metrics.inc("apex_ledger_records_appended_total")
        return full

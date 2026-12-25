"""Append-only, SHA-256 hash-chained JSONL decision ledger for tamper-evident shadow proof."""

from __future__ import annotations

import fcntl
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GENESIS_PREV_HASH = "0" * 64


def _canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def compute_record_hash(record_without_hash: dict[str, Any]) -> str:
    """Compute SHA-256 hex digest of a canonical JSON ledger record."""
    raw = _canonical_json(record_without_hash).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True, slots=True)
class LedgerVerificationResult:
    """Outcome of verifying a hash-chained JSONL decision ledger."""

    path: Path
    valid: bool
    record_count: int
    decision_count: int
    forecast_commit_sha: str | None
    last_hash: str
    error: str | None = None


class HashChainLedger:
    """Append-only JSONL ledger where each entry commits to the SHA-256 hash of its predecessor."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._seq: int = -1
        self._last_hash: str = GENESIS_PREV_HASH
        self._has_header: bool = False
        self._last_size: int = 0
        self._lock_path: Path = self.path.with_suffix(self.path.suffix + ".lock")
        if self.path.exists() and self.path.stat().st_size > 0:
            self._resume()

    @property
    def seq(self) -> int:
        return self._seq

    @property
    def last_hash(self) -> str:
        return self._last_hash

    @property
    def has_header(self) -> bool:
        return self._has_header

    def _resume(self) -> None:
        result = verify_ledger(self.path)
        if not result.valid:
            raise ValueError(f"Cannot resume corrupted ledger {self.path}: {result.error}")
        self._seq = result.record_count - 1
        self._last_hash = result.last_hash
        self._has_header = result.record_count > 0
        self._last_size = self.path.stat().st_size

    def write_header(
        self,
        *,
        config_id: str,
        strategy_name: str,
        profile_id: str,
        symbol: str,
        timeframe: str,
        params: dict[str, Any],
        initial_equity_usd: float,
        forecast_commit_sha: str,
        code_commit_sha: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Write genesis header record if the ledger is empty; idempotent if already initialized."""
        if self._has_header:
            return self.read_records()[0]
        payload: dict[str, Any] = {
            "record_type": "header",
            "seq": 0,
            "prev_hash": GENESIS_PREV_HASH,
            "written_at_utc": datetime.now(UTC).isoformat(),
            "config_id": config_id,
            "strategy_name": strategy_name,
            "profile_id": profile_id,
            "symbol": symbol,
            "timeframe": timeframe,
            "params": params,
            "initial_equity_usd": initial_equity_usd,
            "forecast_commit_sha": forecast_commit_sha,
            "code_commit_sha": code_commit_sha,
            "mode": "LIVE_SHADOW_NO_ORDERS",
        }
        if extra:
            payload["extra"] = extra
        return self._append(payload)

    def _sync_tail_locked(self) -> None:
        """Refresh seq/last_hash if another process (e.g. kill_switch CLI) appended to the file."""
        if not self.path.exists():
            return
        sz = self.path.stat().st_size
        if sz == 0 or sz == self._last_size:
            return
        last_line = ""
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if s:
                    last_line = s
        if last_line:
            rec = json.loads(last_line)
            self._seq = int(rec["seq"])
            self._last_hash = str(rec["record_hash"])
            self._has_header = True
            self._last_size = sz

    def _append_locked(self, payload: dict[str, Any], *, require_header: bool) -> dict[str, Any]:
        with self._lock_path.open("a+", encoding="utf-8") as lfh:
            fcntl.flock(lfh.fileno(), fcntl.LOCK_EX)
            try:
                self._sync_tail_locked()
                if require_header and not self._has_header:
                    raise RuntimeError("Ledger header must be written before appending records")
                rec_no_hash = dict(payload)
                rec_no_hash["seq"] = self._seq + 1
                rec_no_hash["prev_hash"] = self._last_hash
                return self._append(rec_no_hash)
            finally:
                fcntl.flock(lfh.fileno(), fcntl.LOCK_UN)

    def append_decision(self, decision_payload: dict[str, Any]) -> dict[str, Any]:
        """Append a timestamped decision record chained to the previous record hash."""
        payload = dict(decision_payload)
        payload["record_type"] = "decision"
        payload.setdefault("written_at_utc", datetime.now(UTC).isoformat())
        return self._append_locked(payload, require_header=True)

    def append_event(self, record_type: str, event_payload: dict[str, Any]) -> dict[str, Any]:
        """Append a non-decision, hash-chained audit event (e.g. config_change, kill_switch)."""
        if record_type in ("header", "decision"):
            raise ValueError(f"Use dedicated method for record_type='{record_type}'")
        payload = dict(event_payload)
        payload["record_type"] = record_type
        payload.setdefault("written_at_utc", datetime.now(UTC).isoformat())
        return self._append_locked(payload, require_header=True)

    def append_config_change(
        self,
        *,
        config_id: str,
        changes: dict[str, Any],
        reason: str,
        code_commit_sha: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Append a hash-chained config_change event without rewriting prior ledger history."""
        payload: dict[str, Any] = {
            "config_id": config_id,
            "changes": changes,
            "reason": reason,
            "code_commit_sha": code_commit_sha,
        }
        if note is not None:
            payload["note"] = note
        return self.append_event("config_change", payload)

    def _append(self, record_without_hash: dict[str, Any]) -> dict[str, Any]:
        record_hash = compute_record_hash(record_without_hash)
        full = dict(record_without_hash)
        full["record_hash"] = record_hash
        line = _canonical_json(full) + "\n"
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(line)
            fh.flush()
        self._seq = int(full["seq"])
        self._last_hash = record_hash
        self._last_size = self.path.stat().st_size
        if full.get("record_type") == "header":
            self._has_header = True
        return full

    def read_records(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        records: list[dict[str, Any]] = []
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if s:
                    records.append(json.loads(s))
        return records


def verify_ledger(path: Path) -> LedgerVerificationResult:
    """Verify hash-chain integrity, sequence numbering, and header presence."""
    p = Path(path)
    if not p.exists():
        return LedgerVerificationResult(
            path=p,
            valid=False,
            record_count=0,
            decision_count=0,
            forecast_commit_sha=None,
            last_hash=GENESIS_PREV_HASH,
            error="Ledger file does not exist",
        )

    expected_prev = GENESIS_PREV_HASH
    record_count = 0
    decision_count = 0
    forecast_sha: str | None = None

    try:
        with p.open("r", encoding="utf-8") as fh:
            for idx, raw_line in enumerate(fh):
                line = raw_line.strip()
                if not line:
                    continue
                rec: dict[str, Any] = json.loads(line)
                if rec.get("seq") != record_count:
                    return LedgerVerificationResult(
                        path=p,
                        valid=False,
                        record_count=record_count,
                        decision_count=decision_count,
                        forecast_commit_sha=forecast_sha,
                        last_hash=expected_prev,
                        error=f"Line {idx + 1}: expected seq={record_count}, got {rec.get('seq')}",
                    )
                if rec.get("prev_hash") != expected_prev:
                    return LedgerVerificationResult(
                        path=p,
                        valid=False,
                        record_count=record_count,
                        decision_count=decision_count,
                        forecast_commit_sha=forecast_sha,
                        last_hash=expected_prev,
                        error=f"Line {idx + 1}: prev_hash mismatch",
                    )
                recorded_hash = rec.get("record_hash")
                without_hash = {k: v for k, v in rec.items() if k != "record_hash"}
                recomputed = compute_record_hash(without_hash)
                if recorded_hash != recomputed:
                    return LedgerVerificationResult(
                        path=p,
                        valid=False,
                        record_count=record_count,
                        decision_count=decision_count,
                        forecast_commit_sha=forecast_sha,
                        last_hash=expected_prev,
                        error=f"Line {idx + 1}: record_hash tampered or corrupted",
                    )
                if record_count == 0:
                    if rec.get("record_type") != "header":
                        return LedgerVerificationResult(
                            path=p,
                            valid=False,
                            record_count=record_count,
                            decision_count=decision_count,
                            forecast_commit_sha=forecast_sha,
                            last_hash=expected_prev,
                            error="First record must be a header",
                        )
                    forecast_sha = (
                        str(rec["forecast_commit_sha"])
                        if rec.get("forecast_commit_sha") is not None
                        else None
                    )
                elif rec.get("record_type") == "decision":
                    decision_count += 1

                expected_prev = str(recorded_hash)
                record_count += 1
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        return LedgerVerificationResult(
            path=p,
            valid=False,
            record_count=record_count,
            decision_count=decision_count,
            forecast_commit_sha=forecast_sha,
            last_hash=expected_prev,
            error=f"Parse error: {exc}",
        )

    if record_count == 0:
        return LedgerVerificationResult(
            path=p,
            valid=False,
            record_count=0,
            decision_count=0,
            forecast_commit_sha=None,
            last_hash=GENESIS_PREV_HASH,
            error="Ledger is empty",
        )

    return LedgerVerificationResult(
        path=p,
        valid=True,
        record_count=record_count,
        decision_count=decision_count,
        forecast_commit_sha=forecast_sha,
        last_hash=expected_prev,
        error=None,
    )

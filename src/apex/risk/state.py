"""Atomic, tamper-evident durable storage for independent risk-authority state.

Uses write-temp + flush + fsync + atomic `os.replace` with advisory file locking
(`fcntl.flock`) and a SHA-256 integrity envelope so crashes, partial writes, or
out-of-band file tampering fail closed and halt trading.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock

from apex.domain import RiskVetoError
from apex.risk.interfaces import KillSwitchState, RiskState, RiskStateStore

__all__ = [
    "STATE_SCHEMA_VERSION",
    "FileRiskStateStore",
    "PersistedRiskSnapshot",
    "RiskStateCorruptionError",
    "atomic_write_json",
    "compute_payload_hash",
]

STATE_SCHEMA_VERSION = 1


class RiskStateCorruptionError(RiskVetoError):
    """Raised when persisted risk state is corrupted, tampered with, or unreadable."""


def compute_payload_hash(payload: Mapping[str, object]) -> str:
    """Compute a deterministic SHA-256 hex digest over a canonical JSON payload."""
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def atomic_write_json(path: Path, data: Mapping[str, object]) -> None:
    """Atomically write JSON to `path` via same-dir temp file + fsync + replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = (
        json.dumps(
            data,
            sort_keys=True,
            indent=2,
            ensure_ascii=True,
        )
        + "\n"
    )
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(serialized)
            fh.flush()
            os.fsync(fh.fileno())
        tmp_path.replace(path)
        _fsync_dir_best_effort(path.parent)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _fsync_dir_best_effort(directory: Path) -> None:
    """Best-effort directory fsync so atomic rename survives power loss."""
    try:
        dir_fd = os.open(str(directory), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        pass
    finally:
        os.close(dir_fd)


def _parse_iso_utc(raw: object, field_name: str) -> datetime:
    if not isinstance(raw, str):
        msg = f"Corrupted timestamp field {field_name!r}: expected str"
        raise RiskStateCorruptionError(msg)
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        msg = f"Malformed ISO timestamp in {field_name!r}: {raw!r}"
        raise RiskStateCorruptionError(msg) from exc
    if dt.tzinfo is None:
        msg = f"Naive timestamp in {field_name!r}: timezone required"
        raise RiskStateCorruptionError(msg)
    return dt.astimezone(UTC)


def _parse_float(raw: object, field_name: str) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        msg = f"Corrupted numeric field {field_name!r}: expected float"
        raise RiskStateCorruptionError(msg)
    return float(raw)


@dataclass(frozen=True, slots=True)
class PersistedRiskSnapshot:
    """Full restart-recovery snapshot stored by `FileRiskStateStore`."""

    risk_state: RiskState
    daily_tracker: Mapping[str, object]
    rolling_history: tuple[tuple[str, float], ...]
    last_seen_at: datetime | None
    revision: int
    state_hash: str


class FileRiskStateStore(RiskStateStore):
    """Atomic, file-locked, tamper-evident `RiskStateStore` implementation."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock_path = path.parent / f".{path.name}.lock"
        self._thread_lock = RLock()

    @property
    def path(self) -> Path:
        """Return the underlying state file path."""
        return self._path

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._thread_lock, self._lock_path.open("a+", encoding="utf-8") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

    def exists(self) -> bool:
        """Return True if the state file currently exists on disk."""
        return self._path.exists()

    def load(self) -> RiskState:
        """Load persisted `RiskState` or fail closed with `RiskStateCorruptionError`."""
        return self.load_snapshot().risk_state

    def save(self, state: RiskState) -> None:
        """Atomically persist `RiskState` while preserving auxiliary tracker data."""
        with self._locked():
            existing_daily: Mapping[str, object] = {}
            existing_history: tuple[tuple[str, float], ...] = ()
            existing_last_seen: datetime | None = state.as_of
            next_rev = 1
            if self._path.exists():
                snap = self._read_snapshot_unlocked()
                existing_daily = snap.daily_tracker
                existing_history = snap.rolling_history
                existing_last_seen = state.as_of
                next_rev = snap.revision + 1
            self._write_snapshot_unlocked(
                risk_state=state,
                daily_tracker=existing_daily,
                rolling_history=existing_history,
                last_seen_at=existing_last_seen,
                revision=next_rev,
            )

    def load_snapshot(self) -> PersistedRiskSnapshot:
        """Load the full restart-recovery snapshot or fail closed."""
        with self._locked():
            return self._read_snapshot_unlocked()

    def save_snapshot(
        self,
        *,
        risk_state: RiskState,
        daily_tracker: Mapping[str, object],
        rolling_history: Sequence[tuple[str, float]],
        last_seen_at: datetime | None,
    ) -> PersistedRiskSnapshot:
        """Atomically persist a full snapshot with incremented revision and hash."""
        with self._locked():
            next_rev = 1
            if self._path.exists():
                prior = self._read_snapshot_unlocked()
                next_rev = prior.revision + 1
            return self._write_snapshot_unlocked(
                risk_state=risk_state,
                daily_tracker=daily_tracker,
                rolling_history=tuple(rolling_history),
                last_seen_at=last_seen_at,
                revision=next_rev,
            )

    def _write_snapshot_unlocked(
        self,
        *,
        risk_state: RiskState,
        daily_tracker: Mapping[str, object],
        rolling_history: tuple[tuple[str, float], ...],
        last_seen_at: datetime | None,
        revision: int,
    ) -> PersistedRiskSnapshot:
        ks = risk_state.kill_switch
        payload: dict[str, object] = {
            "schema_version": STATE_SCHEMA_VERSION,
            "revision": revision,
            "risk_state": {
                "as_of": risk_state.as_of.astimezone(UTC).isoformat(),
                "equity_usd": risk_state.equity_usd,
                "daily_start_equity_usd": risk_state.daily_start_equity_usd,
                "rolling_5d_peak_equity_usd": risk_state.rolling_5d_peak_equity_usd,
                "rolling_20d_peak_equity_usd": risk_state.rolling_20d_peak_equity_usd,
                "open_risk_usd": risk_state.open_risk_usd,
                "kill_switch": {
                    "global_halted": ks.global_halted,
                    "reason": ks.reason,
                    "updated_at": ks.updated_at.astimezone(UTC).isoformat(),
                    "suspended_strategies": sorted(ks.suspended_strategies),
                },
            },
            "daily_tracker": dict(daily_tracker),
            "rolling_history": [[ts, eq] for ts, eq in rolling_history],
            "last_seen_at": (
                last_seen_at.astimezone(UTC).isoformat()
                if last_seen_at is not None
                else None
            ),
        }
        digest = compute_payload_hash(payload)
        envelope: dict[str, object] = {
            "payload": payload,
            "state_hash": digest,
        }
        atomic_write_json(self._path, envelope)
        return PersistedRiskSnapshot(
            risk_state=risk_state,
            daily_tracker=dict(daily_tracker),
            rolling_history=rolling_history,
            last_seen_at=last_seen_at,
            revision=revision,
            state_hash=digest,
        )

    def _read_snapshot_unlocked(self) -> PersistedRiskSnapshot:
        if not self._path.exists():
            msg = f"Risk state file not found: {self._path}"
            raise RiskStateCorruptionError(msg)
        try:
            raw_text = self._path.read_text(encoding="utf-8")
            envelope = json.loads(raw_text)
        except (OSError, json.JSONDecodeError) as exc:
            msg = f"Failed to read/parse risk state file {self._path}: {exc}"
            raise RiskStateCorruptionError(msg) from exc

        if not isinstance(envelope, dict):
            msg = "Risk state envelope must be a JSON object"
            raise RiskStateCorruptionError(msg)

        payload = envelope.get("payload")
        stored_hash = envelope.get("state_hash")
        if not isinstance(payload, dict) or not isinstance(stored_hash, str):
            msg = "Risk state envelope missing payload or state_hash"
            raise RiskStateCorruptionError(msg)

        expected_hash = compute_payload_hash(payload)
        if stored_hash != expected_hash:
            msg = (
                f"Risk state tamper/corruption detected: stored hash "
                f"{stored_hash[:12]} != computed {expected_hash[:12]}"
            )
            raise RiskStateCorruptionError(msg)

        if payload.get("schema_version") != STATE_SCHEMA_VERSION:
            version = payload.get("schema_version")
            msg = f"Unsupported risk state schema_version: {version}"
            raise RiskStateCorruptionError(msg)

        revision = payload.get("revision")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            msg = f"Invalid risk state revision: {revision!r}"
            raise RiskStateCorruptionError(msg)

        rs_raw = payload.get("risk_state")
        if not isinstance(rs_raw, dict):
            msg = "Missing risk_state object in persisted snapshot"
            raise RiskStateCorruptionError(msg)

        ks_raw = rs_raw.get("kill_switch")
        if not isinstance(ks_raw, dict):
            msg = "Missing kill_switch object in persisted risk_state"
            raise RiskStateCorruptionError(msg)

        suspended_raw = ks_raw.get("suspended_strategies", [])
        if not isinstance(suspended_raw, list) or not all(
            isinstance(s, str) for s in suspended_raw
        ):
            msg = "Invalid suspended_strategies in persisted risk_state"
            raise RiskStateCorruptionError(msg)

        ks = KillSwitchState(
            global_halted=bool(ks_raw.get("global_halted", True)),
            reason=str(ks_raw.get("reason", "")),
            updated_at=_parse_iso_utc(
                ks_raw.get("updated_at"), "kill_switch.updated_at"
            ),
            suspended_strategies=frozenset(suspended_raw),
        )

        risk_state = RiskState(
            as_of=_parse_iso_utc(rs_raw.get("as_of"), "risk_state.as_of"),
            equity_usd=_parse_float(rs_raw.get("equity_usd"), "equity_usd"),
            daily_start_equity_usd=_parse_float(
                rs_raw.get("daily_start_equity_usd"), "daily_start_equity_usd"
            ),
            rolling_5d_peak_equity_usd=_parse_float(
                rs_raw.get("rolling_5d_peak_equity_usd"),
                "rolling_5d_peak_equity_usd",
            ),
            rolling_20d_peak_equity_usd=_parse_float(
                rs_raw.get("rolling_20d_peak_equity_usd"),
                "rolling_20d_peak_equity_usd",
            ),
            open_risk_usd=_parse_float(rs_raw.get("open_risk_usd"), "open_risk_usd"),
            kill_switch=ks,
        )

        daily_raw = payload.get("daily_tracker", {})
        if not isinstance(daily_raw, dict):
            msg = "Invalid daily_tracker object in persisted snapshot"
            raise RiskStateCorruptionError(msg)

        hist_raw = payload.get("rolling_history", [])
        if not isinstance(hist_raw, list):
            msg = "Invalid rolling_history list in persisted snapshot"
            raise RiskStateCorruptionError(msg)
        history: list[tuple[str, float]] = []
        for entry in hist_raw:
            if not isinstance(entry, list) or len(entry) != 2:
                msg = "Malformed entry in persisted rolling_history"
                raise RiskStateCorruptionError(msg)
            ts_str = _parse_iso_utc(entry[0], "rolling_history.ts").isoformat()
            eq_val = _parse_float(entry[1], "rolling_history.equity")
            history.append((ts_str, eq_val))

        last_seen_raw = payload.get("last_seen_at")
        last_seen = (
            _parse_iso_utc(last_seen_raw, "last_seen_at")
            if last_seen_raw is not None
            else None
        )

        return PersistedRiskSnapshot(
            risk_state=risk_state,
            daily_tracker=daily_raw,
            rolling_history=tuple(history),
            last_seen_at=last_seen,
            revision=revision,
            state_hash=stored_hash,
        )

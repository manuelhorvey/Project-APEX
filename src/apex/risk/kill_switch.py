"""File-backed, atomic, audited global kill switch and per-strategy suspension.

Fail-closed by design: if the kill-switch file is corrupted, tampered with, or
unreadable, `status()` returns `global_halted=True` rather than failing open.
"""

from __future__ import annotations

import fcntl
import json
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock

from apex.observability import get_logger
from apex.risk.interfaces import KillSwitch, KillSwitchState
from apex.risk.state import atomic_write_json, compute_payload_hash

__all__ = [
    "KILL_SWITCH_SCHEMA_VERSION",
    "FileKillSwitch",
    "KillSwitchAuditEntry",
]

KILL_SWITCH_SCHEMA_VERSION = 1
_LOGGER = get_logger("apex.risk.kill_switch")


@dataclass(frozen=True, slots=True)
class KillSwitchAuditEntry:
    """Append-only audit record for every kill-switch state transition."""

    timestamp: datetime
    action: str
    actor: str
    reason: str
    strategy_id: str | None
    global_halted: bool
    suspended_strategies: tuple[str, ...]
    state_hash: str


class FileKillSwitch(KillSwitch):
    """Atomic, file-locked, tamper-evident, audited `KillSwitch`."""

    def __init__(
        self,
        state_path: Path,
        *,
        audit_log_path: Path | None = None,
        clock: Callable[[], datetime] | None = None,
        default_actor: str = "system",
    ) -> None:
        self._state_path = state_path
        self._audit_path = (
            audit_log_path
            if audit_log_path is not None
            else state_path.parent / "kill_switch_audit.jsonl"
        )
        self._lock_path = state_path.parent / f".{state_path.name}.lock"
        self._clock = clock if clock is not None else lambda: datetime.now(UTC)
        self._default_actor = default_actor
        self._thread_lock = RLock()

    @property
    def state_path(self) -> Path:
        """Return the path to the kill-switch state file."""
        return self._state_path

    @property
    def audit_log_path(self) -> Path:
        """Return the path to the append-only audit log."""
        return self._audit_path

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        with self._thread_lock, self._lock_path.open("a+", encoding="utf-8") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

    def _now(self) -> datetime:
        ts = self._clock()
        if ts.tzinfo is None:
            return ts.replace(tzinfo=UTC)
        return ts.astimezone(UTC)

    def status(self) -> KillSwitchState:
        """Return current `KillSwitchState`, failing closed if file is corrupted."""
        with self._locked():
            return self._read_state_fail_closed()

    def halt_all(self, reason: str, *, actor: str | None = None) -> KillSwitchState:
        """Immediately engage the global kill switch and write an audit record."""
        clean_reason = reason.strip() or "manual_global_halt"
        eff_actor = actor or self._default_actor
        with self._locked():
            current = self._read_state_for_mutation()
            updated = KillSwitchState(
                global_halted=True,
                reason=clean_reason,
                updated_at=self._now(),
                suspended_strategies=current.suspended_strategies,
            )
            digest = self._write_state_unlocked(updated)
            self._append_audit_unlocked(
                action="HALT_ALL",
                actor=eff_actor,
                reason=clean_reason,
                strategy_id=None,
                state=updated,
                state_hash=digest,
            )
            _LOGGER.warning(
                "Global kill switch ENGAGED",
                extra={"extra": {"actor": eff_actor, "reason": clean_reason}},
            )
            return updated

    def release(self, reason: str, *, actor: str | None = None) -> KillSwitchState:
        """Release the global kill switch (implements `KillSwitch.release`)."""
        return self.clear_halt(reason, actor=actor)

    def clear_halt(self, reason: str, *, actor: str | None = None) -> KillSwitchState:
        """Clear the global kill switch with an explicit reason and audit record."""
        clean_reason = reason.strip()
        if not clean_reason:
            msg = "Clearing the global kill switch requires a non-empty reason"
            raise ValueError(msg)
        eff_actor = actor or self._default_actor
        with self._locked():
            current = self._read_state_for_mutation()
            updated = KillSwitchState(
                global_halted=False,
                reason=clean_reason,
                updated_at=self._now(),
                suspended_strategies=current.suspended_strategies,
            )
            digest = self._write_state_unlocked(updated)
            self._append_audit_unlocked(
                action="CLEAR_HALT",
                actor=eff_actor,
                reason=clean_reason,
                strategy_id=None,
                state=updated,
                state_hash=digest,
            )
            _LOGGER.info(
                "Global kill switch CLEARED",
                extra={"extra": {"actor": eff_actor, "reason": clean_reason}},
            )
            return updated

    def suspend_strategy(
        self,
        strategy_id: str,
        reason: str,
        *,
        actor: str | None = None,
    ) -> KillSwitchState:
        """Suspend new entries for a single `strategy_id`."""
        sid = strategy_id.strip()
        if not sid:
            msg = "strategy_id must be non-empty"
            raise ValueError(msg)
        clean_reason = reason.strip() or "strategy_suspended"
        eff_actor = actor or self._default_actor
        with self._locked():
            current = self._read_state_for_mutation()
            updated = KillSwitchState(
                global_halted=current.global_halted,
                reason=current.reason if current.global_halted else clean_reason,
                updated_at=self._now(),
                suspended_strategies=current.suspended_strategies | {sid},
            )
            digest = self._write_state_unlocked(updated)
            self._append_audit_unlocked(
                action="SUSPEND_STRATEGY",
                actor=eff_actor,
                reason=clean_reason,
                strategy_id=sid,
                state=updated,
                state_hash=digest,
            )
            _LOGGER.warning(
                "Strategy suspended",
                extra={
                    "extra": {
                        "strategy_id": sid,
                        "actor": eff_actor,
                        "reason": clean_reason,
                    }
                },
            )
            return updated

    def resume_strategy(
        self,
        strategy_id: str,
        reason: str,
        *,
        actor: str | None = None,
    ) -> KillSwitchState:
        """Resume a previously suspended `strategy_id`."""
        sid = strategy_id.strip()
        if not sid:
            msg = "strategy_id must be non-empty"
            raise ValueError(msg)
        clean_reason = reason.strip()
        if not clean_reason:
            msg = "Resuming a strategy requires a non-empty reason"
            raise ValueError(msg)
        eff_actor = actor or self._default_actor
        with self._locked():
            current = self._read_state_for_mutation()
            updated = KillSwitchState(
                global_halted=current.global_halted,
                reason=current.reason,
                updated_at=self._now(),
                suspended_strategies=current.suspended_strategies - {sid},
            )
            digest = self._write_state_unlocked(updated)
            self._append_audit_unlocked(
                action="RESUME_STRATEGY",
                actor=eff_actor,
                reason=clean_reason,
                strategy_id=sid,
                state=updated,
                state_hash=digest,
            )
            _LOGGER.info(
                "Strategy resumed",
                extra={
                    "extra": {
                        "strategy_id": sid,
                        "actor": eff_actor,
                        "reason": clean_reason,
                    }
                },
            )
            return updated

    def read_audit_log(self) -> tuple[KillSwitchAuditEntry, ...]:
        """Return all recorded kill-switch audit entries in chronological order."""
        with self._locked():
            if not self._audit_path.exists():
                return ()
            entries: list[KillSwitchAuditEntry] = []
            for line in self._audit_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                obj = json.loads(line)
                entries.append(
                    KillSwitchAuditEntry(
                        timestamp=datetime.fromisoformat(obj["timestamp"]),
                        action=str(obj["action"]),
                        actor=str(obj["actor"]),
                        reason=str(obj["reason"]),
                        strategy_id=obj.get("strategy_id"),
                        global_halted=bool(obj["global_halted"]),
                        suspended_strategies=tuple(obj.get("suspended_strategies", [])),
                        state_hash=str(obj["state_hash"]),
                    )
                )
            return tuple(entries)

    def _read_state_for_mutation(self) -> KillSwitchState:
        if not self._state_path.exists():
            return KillSwitchState(
                global_halted=False,
                reason="",
                updated_at=self._now(),
                suspended_strategies=frozenset(),
            )
        return self._read_state_fail_closed()

    def _read_state_fail_closed(self) -> KillSwitchState:
        if not self._state_path.exists():
            return KillSwitchState(
                global_halted=False,
                reason="",
                updated_at=self._now(),
                suspended_strategies=frozenset(),
            )
        try:
            envelope = json.loads(self._state_path.read_text(encoding="utf-8"))
            if not isinstance(envelope, dict):
                msg = "Kill-switch file root must be a JSON object"
                raise ValueError(msg)
            payload = envelope.get("payload")
            stored_hash = envelope.get("state_hash")
            if not isinstance(payload, dict) or not isinstance(stored_hash, str):
                msg = "Kill-switch envelope missing payload or state_hash"
                raise ValueError(msg)
            computed = compute_payload_hash(payload)
            if computed != stored_hash:
                msg = "Kill-switch state hash mismatch (tamper/corruption)"
                raise ValueError(msg)
            if payload.get("schema_version") != KILL_SWITCH_SCHEMA_VERSION:
                version = payload.get("schema_version")
                msg = f"Unsupported kill-switch schema_version: {version}"
                raise ValueError(msg)
            raw_updated = payload.get("updated_at")
            if not isinstance(raw_updated, str):
                msg = "Missing updated_at timestamp"
                raise ValueError(msg)
            updated_at = datetime.fromisoformat(raw_updated)
            if updated_at.tzinfo is None:
                msg = "Naive updated_at timestamp"
                raise ValueError(msg)
            suspended = payload.get("suspended_strategies", [])
            if not isinstance(suspended, list) or not all(
                isinstance(s, str) for s in suspended
            ):
                msg = "Invalid suspended_strategies list"
                raise ValueError(msg)
            return KillSwitchState(
                global_halted=bool(payload.get("global_halted", True)),
                reason=str(payload.get("reason", "")),
                updated_at=updated_at.astimezone(UTC),
                suspended_strategies=frozenset(suspended),
            )
        except Exception as exc:
            _LOGGER.error(
                "Kill-switch state corrupted; failing CLOSED (global_halted=True)",
                extra={"extra": {"path": str(self._state_path), "error": str(exc)}},
            )
            return KillSwitchState(
                global_halted=True,
                reason=f"KILL_SWITCH_CORRUPTED: {exc}",
                updated_at=self._now(),
                suspended_strategies=frozenset(),
            )

    def _write_state_unlocked(self, state: KillSwitchState) -> str:
        payload: dict[str, object] = {
            "schema_version": KILL_SWITCH_SCHEMA_VERSION,
            "global_halted": state.global_halted,
            "reason": state.reason,
            "updated_at": state.updated_at.astimezone(UTC).isoformat(),
            "suspended_strategies": sorted(state.suspended_strategies),
        }
        digest = compute_payload_hash(payload)
        atomic_write_json(
            self._state_path,
            {"payload": payload, "state_hash": digest},
        )
        return digest

    def _append_audit_unlocked(
        self,
        *,
        action: str,
        actor: str,
        reason: str,
        strategy_id: str | None,
        state: KillSwitchState,
        state_hash: str,
    ) -> None:
        self._audit_path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "timestamp": state.updated_at.astimezone(UTC).isoformat(),
            "action": action,
            "actor": actor,
            "reason": reason,
            "strategy_id": strategy_id,
            "global_halted": state.global_halted,
            "suspended_strategies": sorted(state.suspended_strategies),
            "state_hash": state_hash,
        }
        line = json.dumps(record, sort_keys=True, ensure_ascii=True) + "\n"
        with self._audit_path.open("a", encoding="utf-8") as fh:
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())

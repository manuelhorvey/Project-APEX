"""Operational control adapter: kill switch and per-strategy suspensions.

File formats are byte-compatible with research/live/src/apexlive/controls.py:
<shadow_dir>/controls/kill_switch.json and suspended_books.json, with each change
mirrored as a hash-chained event (kill_switch / book_suspension) in the affected
ledgers. Reads fail closed: an unreadable kill-switch file means HALTED, and an
unreadable suspension file means every known book is treated as suspended.

This adapter implements the narrow control interface used by the CLI and the
drift monitor. When the independent risk authority (apex.risk) provides its own
persistent kill switch, the CLI can be pointed at that implementation instead.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from apex.domain import ApexError
from apex.monitoring.ledger import HashChainedLedgerStore, LedgerIntegrityError
from apex.observability import get_logger
from apex.risk import FileKillSwitch, KillSwitch, KillSwitchState

__all__ = [
    "ControlStateError",
    "FileRiskControl",
    "KillSwitchSnapshot",
    "ShadowKillSwitchAdapter",
]

_logger = get_logger("apex.monitoring.controls")

CONTROLS_SUBDIR = "controls"
KILL_SWITCH_FILE = "kill_switch.json"
SUSPENDED_BOOKS_FILE = "suspended_books.json"
CHALLENGER_STEM = "CHALLENGERS_M3_M4"


class ControlStateError(ApexError):
    """Raised when a control-state change cannot be persisted safely."""


@dataclass(frozen=True, slots=True)
class KillSwitchSnapshot:
    """Current kill-switch state as read from disk."""

    active: bool
    flatten_paper_positions: bool
    reason: str
    updated_at_utc: str | None
    actor: str
    fail_closed: bool = False


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    Path(tmp).replace(path)


class FileRiskControl:
    """Kill switch and suspension controls persisted under a shadow directory."""

    def __init__(self, shadow_dir: Path) -> None:
        self.shadow_dir = Path(shadow_dir)

    @property
    def _kill_path(self) -> Path:
        return self.shadow_dir / CONTROLS_SUBDIR / KILL_SWITCH_FILE

    @property
    def _susp_path(self) -> Path:
        return self.shadow_dir / CONTROLS_SUBDIR / SUSPENDED_BOOKS_FILE

    # -- reads ---------------------------------------------------------------
    def kill_switch(self) -> KillSwitchSnapshot:
        """Read kill-switch state; unreadable state is reported as HALTED."""
        p = self._kill_path
        if not p.exists():
            return KillSwitchSnapshot(False, False, "", None, "system")
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("kill_switch.json is not an object")
            return KillSwitchSnapshot(
                active=bool(raw.get("active", False)),
                flatten_paper_positions=bool(raw.get("flatten_paper_positions", False)),
                reason=str(raw.get("reason", "")),
                updated_at_utc=raw.get("updated_at_utc"),
                actor=str(raw.get("actor", "unknown")),
            )
        except (OSError, ValueError) as exc:
            return KillSwitchSnapshot(
                True,
                False,
                f"Corrupted kill_switch.json (fail-closed): {exc}",
                None,
                "fail_closed",
                True,
            )

    def suspended(self) -> dict[str, dict[str, Any]]:
        """Return suspended books; raises if unreadable (fail closed)."""
        p = self._susp_path
        if not p.exists():
            return {}
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ControlStateError(f"suspended_books.json unreadable: {exc}") from exc
        if not isinstance(raw, dict):
            raise ControlStateError("suspended_books.json is not an object")
        return {
            str(k): dict(v)
            for k, v in raw.items()
            if isinstance(v, dict) and v.get("suspended", False)
        }

    # -- ledger mirroring ----------------------------------------------------
    def _mirror(
        self,
        event_type: str,
        payload: Mapping[str, Any],
        config_ids: list[str] | None = None,
    ) -> list[str]:
        ledgers_dir = self.shadow_dir / "ledgers"
        if not ledgers_dir.exists():
            return []
        targets = (
            [ledgers_dir / f"{cid}.jsonl" for cid in config_ids]
            if config_ids is not None
            else sorted(ledgers_dir.glob("*.jsonl"))
        )
        recorded: list[str] = []
        for lp in targets:
            if not lp.exists() or lp.stem == CHALLENGER_STEM:
                continue
            store = HashChainedLedgerStore(lp)
            try:
                store.append_record(event_type, {"config_id": lp.stem, **payload})
            except LedgerIntegrityError as exc:
                _logger.error("Could not mirror %s into %s: %s", event_type, lp, exc)
                continue
            recorded.append(lp.stem)
        return recorded

    # -- kill switch ---------------------------------------------------------
    def engage(
        self, reason: str, *, actor: str = "cli", flatten: bool = False
    ) -> tuple[KillSwitchSnapshot, list[str]]:
        """Engage the global kill switch and mirror the event into all ledgers."""
        if not reason.strip():
            raise ControlStateError("A reason is required to engage the kill switch")
        now = datetime.now(UTC).isoformat()
        state = {
            "active": True,
            "flatten_paper_positions": bool(flatten),
            "reason": reason,
            "updated_at_utc": now,
            "actor": actor,
        }
        _atomic_write_json(self._kill_path, state)
        ledgers = self._mirror(
            "kill_switch",
            {
                "action": "ACTIVATE",
                "flatten_paper_positions": bool(flatten),
                "reason": reason,
                "actor": actor,
                "timestamp_utc": now,
            },
        )
        _logger.warning("Kill switch ENGAGED by %s: %s", actor, reason)
        return self.kill_switch(), ledgers

    def release(
        self, reason: str, *, actor: str = "cli"
    ) -> tuple[KillSwitchSnapshot, list[str]]:
        """Manually release the global kill switch (explicit operator action only)."""
        if not reason.strip():
            raise ControlStateError("A reason is required to release the kill switch")
        now = datetime.now(UTC).isoformat()
        _atomic_write_json(
            self._kill_path,
            {
                "active": False,
                "flatten_paper_positions": False,
                "reason": reason,
                "updated_at_utc": now,
                "actor": actor,
            },
        )
        ledgers = self._mirror(
            "kill_switch",
            {
                "action": "CLEAR",
                "flatten_paper_positions": False,
                "reason": reason,
                "actor": actor,
                "timestamp_utc": now,
            },
        )
        _logger.warning("Kill switch RELEASED by %s: %s", actor, reason)
        return self.kill_switch(), ledgers

    # -- suspensions ---------------------------------------------------------
    def suspend_strategy(self, strategy_id: str, reason: str) -> None:
        """SuspensionSink implementation: suspend new entries for one strategy."""
        self.suspend(strategy_id, reason=reason, state="SUSPEND", source="monitor")

    def suspend(
        self,
        strategy_id: str,
        *,
        reason: str,
        state: str = "SUSPEND",
        source: str = "cli",
    ) -> bool:
        """Suspend or disable a strategy; returns True if the state changed."""
        norm = state.upper()
        if norm not in ("SUSPEND", "DISABLE"):
            raise ControlStateError(f"Unsupported suspension state {state!r}")
        if not reason.strip():
            raise ControlStateError("A reason is required to suspend a strategy")
        existing = self.suspended()
        prev = existing.get(strategy_id)
        if prev is not None and prev.get("state") == norm:
            return False
        now = datetime.now(UTC).isoformat()
        existing[strategy_id] = {
            "config_id": strategy_id,
            "suspended": True,
            "state": norm,
            "reason": reason,
            "alarms": [],
            "suspended_at_utc": now,
            "source": source,
        }
        _atomic_write_json(self._susp_path, dict(sorted(existing.items())))
        self._mirror(
            "book_suspension",
            {
                "action": norm,
                "reason": reason,
                "alarms": [],
                "source": source,
                "timestamp_utc": now,
            },
            config_ids=[strategy_id],
        )
        return True

    def resume(self, strategy_id: str, *, reason: str, actor: str = "cli") -> bool:
        """Manually resume a suspended strategy; False if not suspended."""
        if not reason.strip():
            raise ControlStateError("A reason is required to resume a strategy")
        existing = self.suspended()
        if strategy_id not in existing:
            return False
        prev = existing.pop(strategy_id)
        _atomic_write_json(self._susp_path, dict(sorted(existing.items())))
        self._mirror(
            "book_suspension",
            {
                "action": "RESUME",
                "previous_state": prev.get("state", "SUSPEND"),
                "reason": reason,
                "actor": actor,
                "timestamp_utc": datetime.now(UTC).isoformat(),
            },
            config_ids=[strategy_id],
        )
        return True

    def snapshot(self) -> dict[str, Any]:
        """Combined status for reporting."""
        ks = self.kill_switch()
        try:
            susp: dict[str, Any] = self.suspended()
            susp_error = None
        except ControlStateError as exc:
            susp = {"*": {"suspended": True, "state": "SUSPEND", "reason": str(exc)}}
            susp_error = str(exc)
        return {
            "kill_switch": asdict(ks),
            "suspended_books": susp,
            "suspension_state_error": susp_error,
        }


class ShadowKillSwitchAdapter(KillSwitch):
    """`apex.risk.KillSwitch` adapter coordinating shadow controls and risk state.

    Writes both the independent `apex.risk.FileKillSwitch` state (under
    `<shadow_dir>/controls/risk_kill_switch.json`) and the ledger-mirrored
    `FileRiskControl` files (`kill_switch.json`, `suspended_books.json`) so the
    CLI routes every operational halt/release/suspend/resume through the
    canonical `apex.risk.KillSwitch` protocol.
    """

    def __init__(self, shadow_dir: Path) -> None:
        self.shadow_dir = Path(shadow_dir)
        self._legacy = FileRiskControl(self.shadow_dir)
        self._risk_ks = FileKillSwitch(
            self.shadow_dir / CONTROLS_SUBDIR / "risk_kill_switch.json"
        )
        self.last_ledgers_recorded: list[str] = []
        self.last_changed: bool = False

    def status(self) -> KillSwitchState:
        """Return merged kill-switch state (fail-closed if either store is halted)."""
        risk_st = self._risk_ks.status()
        snap = self._legacy.kill_switch()
        susp = frozenset(self._legacy.suspended().keys()) | risk_st.suspended_strategies
        halted = risk_st.global_halted or snap.active or snap.fail_closed
        reason = snap.reason or risk_st.reason
        return KillSwitchState(
            global_halted=halted,
            reason=reason,
            updated_at=risk_st.updated_at,
            suspended_strategies=susp,
        )

    def halt_all(
        self,
        reason: str,
        *,
        actor: str = "cli",
        flatten: bool = False,
    ) -> KillSwitchState:
        """Engage the global kill switch through both risk and shadow stores."""
        if not reason.strip():
            raise ControlStateError("A reason is required to engage the kill switch")
        _, ledgers = self._legacy.engage(reason, actor=actor, flatten=flatten)
        self.last_ledgers_recorded = ledgers
        return self._risk_ks.halt_all(reason, actor=actor)

    def release(self, reason: str, *, actor: str = "cli") -> KillSwitchState:
        """Release the global kill switch through both risk and shadow stores."""
        if not reason.strip():
            raise ControlStateError("A reason is required to release the kill switch")
        _, ledgers = self._legacy.release(reason, actor=actor)
        self.last_ledgers_recorded = ledgers
        return self._risk_ks.release(reason, actor=actor)

    def suspend_strategy(
        self,
        strategy_id: str,
        reason: str,
        *,
        state: str = "SUSPEND",
    ) -> KillSwitchState:
        """Suspend new entries for one strategy via risk and shadow stores."""
        if not reason.strip():
            raise ControlStateError("A reason is required to suspend a strategy")
        self.last_changed = self._legacy.suspend(
            strategy_id, reason=reason, state=state
        )
        return self._risk_ks.suspend_strategy(strategy_id, reason)

    def resume_strategy(
        self,
        strategy_id: str,
        reason: str,
        *,
        actor: str = "cli",
    ) -> KillSwitchState:
        """Resume a suspended strategy via risk and shadow stores."""
        if not reason.strip():
            raise ControlStateError("A reason is required to resume a strategy")
        self.last_changed = self._legacy.resume(strategy_id, reason=reason, actor=actor)
        return self._risk_ks.resume_strategy(strategy_id, reason, actor=actor)

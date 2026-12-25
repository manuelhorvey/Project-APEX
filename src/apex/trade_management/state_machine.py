"""Per-position trade-management state machine and tamper-evident persistence.

Layer 4 module (`apex.trade_management.state_machine`).
State advances ONLY upon broker snapshot confirmation; never from local optimism.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import MappingProxyType

from apex.domain import Bar, Side
from apex.trade_management.invariants import is_stop_monotonic
from apex.trade_management.types import (
    BrokerPositionView,
    ManagedPosition,
    ManagementProposal,
    PositionMgmtState,
    ProtectionStatus,
    TradeManagementAuditEvent,
)

__all__ = [
    "PositionStateMachine",
    "PositionStateStore",
    "StateCorruptionError",
]

_EPS = 1e-12


class StateCorruptionError(RuntimeError):
    """Raised when persisted trade-management state fails integrity verification."""


class PositionStateMachine:
    """Deterministic lifecycle state machine for a single managed position."""

    def create_initial(
        self,
        *,
        position_id: str,
        strategy_id: str,
        symbol: str,
        side: Side,
        lots: float,
        entry_price: float,
        initial_stop: float,
        initial_target: float | None,
        opened_at: datetime,
        accrued_cost_price: float = 0.0,
    ) -> tuple[ManagedPosition, TradeManagementAuditEvent]:
        """Create a position in `PENDING_PROTECTION` awaiting broker confirmation."""
        pos = ManagedPosition(
            position_id=position_id,
            strategy_id=strategy_id,
            symbol=symbol,
            side=side,
            initial_lots=lots,
            confirmed_lots=lots,
            entry_price=entry_price,
            initial_stop=initial_stop,
            initial_target=initial_target,
            confirmed_stop=None,
            confirmed_target=initial_target,
            best_extreme=entry_price,
            best_close=entry_price,
            mfe_r=0.0,
            mae_r=0.0,
            bars_held=0,
            partials_done=0,
            accrued_cost_price=accrued_cost_price,
            state=PositionMgmtState.PENDING_PROTECTION,
            protection=ProtectionStatus.UNVERIFIED,
            opened_at=opened_at,
        )
        ev = TradeManagementAuditEvent(
            event_type="TM_POSITION_OPENED",
            timestamp=opened_at,
            position_id=position_id,
            symbol=symbol,
            strategy_id=strategy_id,
            from_state="NONE",
            to_state=pos.state.value,
            protection_status=pos.protection.value,
            reason_code="INITIAL_ENTRY",
            payload=MappingProxyType(
                {
                    "entry_price": entry_price,
                    "initial_stop": initial_stop,
                    "initial_target": initial_target,
                    "lots": lots,
                }
            ),
        )
        return pos, ev

    def update_bar_extremes(
        self, pos: ManagedPosition, bar: Bar
    ) -> ManagedPosition:
        """Update MFE, MAE, extremes, and bars_held causally on closed bar t."""
        if pos.state is PositionMgmtState.CLOSED:
            return pos
        if pos.side is Side.LONG:
            best_extreme = max(pos.best_extreme, bar.high)
            best_close = max(pos.best_close, bar.close)
            fav_r = pos.current_r(bar.high)
            adv_r = min(0.0, pos.current_r(bar.low))
        else:
            best_extreme = min(pos.best_extreme, bar.low)
            best_close = min(pos.best_close, bar.close)
            fav_r = pos.current_r(bar.low)
            adv_r = min(0.0, pos.current_r(bar.high))
        return replace(
            pos,
            best_extreme=best_extreme,
            best_close=best_close,
            mfe_r=max(pos.mfe_r, fav_r),
            mae_r=min(pos.mae_r, adv_r),
            bars_held=pos.bars_held + 1,
        )

    def mark_modify_pending(
        self,
        pos: ManagedPosition,
        proposal: ManagementProposal,
        now: datetime,
    ) -> tuple[ManagedPosition, TradeManagementAuditEvent]:
        """Transition into `MODIFY_PENDING` when a modification is dispatched."""
        updated = replace(
            pos,
            state=PositionMgmtState.MODIFY_PENDING,
            pending_proposal_id=proposal.proposal_id,
        )
        ev = TradeManagementAuditEvent(
            event_type="TM_MODIFY_DISPATCHED",
            timestamp=now,
            position_id=pos.position_id,
            symbol=pos.symbol,
            strategy_id=pos.strategy_id,
            from_state=pos.state.value,
            to_state=updated.state.value,
            protection_status=updated.protection.value,
            reason_code=proposal.reason_code,
            payload=MappingProxyType(
                {
                    "proposal_id": proposal.proposal_id,
                    "action": proposal.action.value,
                    "requested_stop": proposal.requested_stop,
                    "requested_target": proposal.requested_target,
                    "close_lots": proposal.close_lots,
                }
            ),
            correlation_id=proposal.correlation_id,
        )
        return updated, ev

    def on_modification_rejected(
        self,
        pos: ManagedPosition,
        *,
        reason: str,
        now: datetime,
        restore_state: PositionMgmtState | None = None,
    ) -> tuple[ManagedPosition, TradeManagementAuditEvent]:
        """Revert `MODIFY_PENDING` back to confirmed protected state on rejection."""
        target_state = restore_state
        if target_state is None:
            target_state = (
                PositionMgmtState.OPEN_INITIAL
                if pos.confirmed_stop is not None
                else PositionMgmtState.UNPROTECTED
            )
        updated = replace(pos, state=target_state, pending_proposal_id=None)
        ev = TradeManagementAuditEvent(
            event_type="TM_MODIFY_REJECTED",
            timestamp=now,
            position_id=pos.position_id,
            symbol=pos.symbol,
            strategy_id=pos.strategy_id,
            from_state=pos.state.value,
            to_state=updated.state.value,
            protection_status=updated.protection.value,
            reason_code=reason,
        )
        return updated, ev

    def on_broker_snapshot(
        self,
        pos: ManagedPosition,
        broker_pos: BrokerPositionView | None,
        protection: ProtectionStatus,
        now: datetime,
        *,
        tick_size: float = 1e-5,
    ) -> tuple[ManagedPosition, TradeManagementAuditEvent]:
        """Advance local state strictly from a confirmed broker snapshot."""
        # Position gone on broker -> adopt broker truth as CLOSED.
        if broker_pos is None or protection is ProtectionStatus.MISSING:
            updated = replace(
                pos,
                confirmed_lots=0.0,
                state=PositionMgmtState.CLOSED,
                protection=ProtectionStatus.MISSING,
                pending_proposal_id=None,
                exit_reason=pos.exit_reason or "EXTERNAL_CLOSE_OR_STOP_HIT",
            )
            ev = TradeManagementAuditEvent(
                event_type="TM_POSITION_CLOSED",
                timestamp=now,
                position_id=pos.position_id,
                symbol=pos.symbol,
                strategy_id=pos.strategy_id,
                from_state=pos.state.value,
                to_state=updated.state.value,
                protection_status=updated.protection.value,
                reason_code=updated.exit_reason or "EXTERNAL_CLOSE",
            )
            return updated, ev

        # Unprotected / unverified / mismatch -> fault state.
        if protection in (
            ProtectionStatus.UNPROTECTED,
            ProtectionStatus.PROTECTED_MISMATCH,
        ):
            updated = replace(
                pos,
                confirmed_lots=min(pos.initial_lots, broker_pos.lots),
                state=PositionMgmtState.UNPROTECTED,
                protection=protection,
                unprotected_since=pos.unprotected_since or now,
            )
            ev = TradeManagementAuditEvent(
                event_type="TM_PROTECTION_LOST",
                timestamp=now,
                position_id=pos.position_id,
                symbol=pos.symbol,
                strategy_id=pos.strategy_id,
                from_state=pos.state.value,
                to_state=updated.state.value,
                protection_status=protection.value,
                reason_code="BROKER_UNPROTECTED_OR_MISMATCH",
                payload=MappingProxyType(
                    {
                        "broker_stop": broker_pos.stop_price,
                        "expected_stop": pos.confirmed_stop or pos.initial_stop,
                    }
                ),
            )
            return updated, ev

        if protection is ProtectionStatus.UNVERIFIED:
            updated = replace(
                pos,
                state=PositionMgmtState.UNVERIFIED,
                protection=ProtectionStatus.UNVERIFIED,
                unprotected_since=pos.unprotected_since or now,
            )
            ev = TradeManagementAuditEvent(
                event_type="TM_PROTECTION_UNVERIFIED",
                timestamp=now,
                position_id=pos.position_id,
                symbol=pos.symbol,
                strategy_id=pos.strategy_id,
                from_state=pos.state.value,
                to_state=updated.state.value,
                protection_status=protection.value,
                reason_code="BROKER_SNAPSHOT_UNVERIFIED",
            )
            return updated, ev

        # Confirmed PROTECTED snapshot.
        broker_stop = broker_pos.stop_price
        if broker_stop is None or not is_stop_monotonic(pos, broker_stop):
            # Guard against broker-side regression slipping through.
            updated = replace(
                pos,
                state=PositionMgmtState.UNPROTECTED,
                protection=ProtectionStatus.PROTECTED_MISMATCH,
                unprotected_since=pos.unprotected_since or now,
            )
            ev = TradeManagementAuditEvent(
                event_type="TM_STOP_REGRESSION_DETECTED",
                timestamp=now,
                position_id=pos.position_id,
                symbol=pos.symbol,
                strategy_id=pos.strategy_id,
                from_state=pos.state.value,
                to_state=updated.state.value,
                protection_status=updated.protection.value,
                reason_code="MONOTONIC_STOP_VIOLATION",
            )
            return updated, ev

        partial_occurred = broker_pos.lots < pos.confirmed_lots - _EPS
        new_partials = pos.partials_done + (1 if partial_occurred else 0)
        stop_changed = (
            pos.confirmed_stop is None
            or abs(broker_stop - pos.confirmed_stop) > tick_size * 0.5
        )

        # Determine new semantic lifecycle state from confirmed stop & volume.
        tol = max(tick_size, 1e-9)
        if partial_occurred:
            new_state = PositionMgmtState.PARTIAL_TAKEN
        elif pos.side is Side.LONG:
            if broker_stop > pos.entry_price + pos.accrued_cost_price + tol:
                new_state = PositionMgmtState.TRAILING
            elif broker_stop >= pos.entry_price - tol:
                new_state = PositionMgmtState.BREAKEVEN
            else:
                new_state = PositionMgmtState.OPEN_INITIAL
        elif broker_stop < pos.entry_price - pos.accrued_cost_price - tol:
            new_state = PositionMgmtState.TRAILING
        elif broker_stop <= pos.entry_price + tol:
            new_state = PositionMgmtState.BREAKEVEN
        else:
            new_state = PositionMgmtState.OPEN_INITIAL

        updated = replace(
            pos,
            confirmed_lots=min(pos.initial_lots, broker_pos.lots),
            confirmed_stop=broker_stop,
            confirmed_target=broker_pos.target_price,
            partials_done=new_partials,
            state=new_state,
            protection=ProtectionStatus.PROTECTED,
            last_modified_at=(
                now if (stop_changed or partial_occurred) else pos.last_modified_at
            ),
            pending_proposal_id=None,
            replace_attempts=0,
            unprotected_since=None,
        )
        ev = TradeManagementAuditEvent(
            event_type="TM_BROKER_CONFIRMED",
            timestamp=now,
            position_id=pos.position_id,
            symbol=pos.symbol,
            strategy_id=pos.strategy_id,
            from_state=pos.state.value,
            to_state=updated.state.value,
            protection_status=updated.protection.value,
            reason_code=(
                "PARTIAL_CONFIRMED"
                if partial_occurred
                else ("STOP_CONFIRMED" if stop_changed else "SNAPSHOT_SYNCED")
            ),
            payload=MappingProxyType(
                {
                    "confirmed_stop": broker_stop,
                    "confirmed_target": broker_pos.target_price,
                    "confirmed_lots": updated.confirmed_lots,
                }
            ),
        )
        return updated, ev

    def mark_emergency(
        self, pos: ManagedPosition, *, reason: str, now: datetime
    ) -> tuple[ManagedPosition, TradeManagementAuditEvent]:
        """Transition position into `EMERGENCY` state."""
        updated = replace(pos, state=PositionMgmtState.EMERGENCY)
        ev = TradeManagementAuditEvent(
            event_type="TM_EMERGENCY_ENTERED",
            timestamp=now,
            position_id=pos.position_id,
            symbol=pos.symbol,
            strategy_id=pos.strategy_id,
            from_state=pos.state.value,
            to_state=updated.state.value,
            protection_status=updated.protection.value,
            reason_code=reason,
        )
        return updated, ev

    def mark_closing(
        self, pos: ManagedPosition, *, reason: str, now: datetime
    ) -> tuple[ManagedPosition, TradeManagementAuditEvent]:
        """Transition position into `CLOSING` awaiting broker close confirmation."""
        updated = replace(
            pos, state=PositionMgmtState.CLOSING, exit_reason=reason
        )
        ev = TradeManagementAuditEvent(
            event_type="TM_CLOSE_REQUESTED",
            timestamp=now,
            position_id=pos.position_id,
            symbol=pos.symbol,
            strategy_id=pos.strategy_id,
            from_state=pos.state.value,
            to_state=updated.state.value,
            protection_status=updated.protection.value,
            reason_code=reason,
        )
        return updated, ev

    def mark_closed(
        self, pos: ManagedPosition, *, reason: str, now: datetime
    ) -> tuple[ManagedPosition, TradeManagementAuditEvent]:
        """Mark position `CLOSED` with final exit reason."""
        updated = replace(
            pos,
            confirmed_lots=0.0,
            state=PositionMgmtState.CLOSED,
            pending_proposal_id=None,
            exit_reason=reason,
        )
        ev = TradeManagementAuditEvent(
            event_type="TM_POSITION_CLOSED",
            timestamp=now,
            position_id=pos.position_id,
            symbol=pos.symbol,
            strategy_id=pos.strategy_id,
            from_state=pos.state.value,
            to_state=updated.state.value,
            protection_status=updated.protection.value,
            reason_code=reason,
        )
        return updated, ev


def _pos_to_dict(pos: ManagedPosition) -> dict[str, object]:
    return {
        "position_id": pos.position_id,
        "strategy_id": pos.strategy_id,
        "symbol": pos.symbol,
        "side": pos.side.value,
        "initial_lots": pos.initial_lots,
        "confirmed_lots": pos.confirmed_lots,
        "entry_price": pos.entry_price,
        "initial_stop": pos.initial_stop,
        "initial_target": pos.initial_target,
        "confirmed_stop": pos.confirmed_stop,
        "confirmed_target": pos.confirmed_target,
        "best_extreme": pos.best_extreme,
        "best_close": pos.best_close,
        "mfe_r": pos.mfe_r,
        "mae_r": pos.mae_r,
        "bars_held": pos.bars_held,
        "partials_done": pos.partials_done,
        "accrued_cost_price": pos.accrued_cost_price,
        "state": pos.state.value,
        "protection": pos.protection.value,
        "opened_at": pos.opened_at.isoformat(),
        "last_modified_at": (
            pos.last_modified_at.isoformat()
            if pos.last_modified_at is not None
            else None
        ),
        "pending_proposal_id": pos.pending_proposal_id,
        "exit_reason": pos.exit_reason,
        "replace_attempts": pos.replace_attempts,
        "unprotected_since": (
            pos.unprotected_since.isoformat()
            if pos.unprotected_since is not None
            else None
        ),
    }


def _dict_to_pos(data: dict[str, object]) -> ManagedPosition:
    def _opt_float(k: str) -> float | None:
        v = data.get(k)
        return None if v is None else float(str(v))

    def _opt_dt(k: str) -> datetime | None:
        v = data.get(k)
        return None if v is None else datetime.fromisoformat(str(v))

    def _opt_str(k: str) -> str | None:
        v = data.get(k)
        return None if v is None else str(v)

    return ManagedPosition(
        position_id=str(data["position_id"]),
        strategy_id=str(data["strategy_id"]),
        symbol=str(data["symbol"]),
        side=Side(str(data["side"])),
        initial_lots=float(str(data["initial_lots"])),
        confirmed_lots=float(str(data["confirmed_lots"])),
        entry_price=float(str(data["entry_price"])),
        initial_stop=float(str(data["initial_stop"])),
        initial_target=_opt_float("initial_target"),
        confirmed_stop=_opt_float("confirmed_stop"),
        confirmed_target=_opt_float("confirmed_target"),
        best_extreme=float(str(data["best_extreme"])),
        best_close=float(str(data["best_close"])),
        mfe_r=float(str(data["mfe_r"])),
        mae_r=float(str(data["mae_r"])),
        bars_held=int(str(data["bars_held"])),
        partials_done=int(str(data["partials_done"])),
        accrued_cost_price=float(str(data["accrued_cost_price"])),
        state=PositionMgmtState(str(data["state"])),
        protection=ProtectionStatus(str(data["protection"])),
        opened_at=datetime.fromisoformat(str(data["opened_at"])),
        last_modified_at=_opt_dt("last_modified_at"),
        pending_proposal_id=_opt_str("pending_proposal_id"),
        exit_reason=_opt_str("exit_reason"),
        replace_attempts=int(str(data.get("replace_attempts", 0))),
        unprotected_since=_opt_dt("unprotected_since"),
    )


class PositionStateStore:
    """Atomic, SHA-256 tamper-evident JSON store for `ManagedPosition` records."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        """Filesystem path of the persisted state file."""
        return self._path

    def save(self, positions: dict[str, ManagedPosition]) -> str:
        """Atomically persist `positions` with SHA-256 digest and return the digest."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            pid: _pos_to_dict(pos) for pid, pos in sorted(positions.items())
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
        digest = hashlib.sha256(canonical).hexdigest()
        envelope = {"version": 1, "sha256": digest, "positions": payload}
        tmp_path = self._path.with_suffix(self._path.suffix + ".tmp")
        with tmp_path.open("w", encoding="utf-8") as fh:
            json.dump(envelope, fh, sort_keys=True, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        tmp_path.replace(self._path)
        return digest

    def load(self) -> dict[str, ManagedPosition]:
        """Load and verify `positions`; raise `StateCorruptionError` on tamper."""
        if not self._path.exists():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except Exception as exc:
            msg = f"Failed to parse state store {self._path}: {exc}"
            raise StateCorruptionError(msg) from exc
        if not isinstance(raw, dict) or "sha256" not in raw or "positions" not in raw:
            msg = f"Malformed state store envelope in {self._path}"
            raise StateCorruptionError(msg)
        payload = raw["positions"]
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
        expected = hashlib.sha256(canonical).hexdigest()
        if raw["sha256"] != expected:
            msg = (
                f"State store integrity failure in {self._path}: "
                f"expected {expected}, got {raw['sha256']}"
            )
            raise StateCorruptionError(msg)
        try:
            return {
                str(pid): _dict_to_pos(pdata)
                for pid, pdata in payload.items()
                if isinstance(pdata, dict)
            }
        except Exception as exc:
            msg = f"Invalid ManagedPosition record in {self._path}: {exc}"
            raise StateCorruptionError(msg) from exc

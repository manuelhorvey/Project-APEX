"""Protection verification, modification risk gate, and emergency protection.

Implements the owner-approved emergency default (ADR-0007, 2026-12-25):
- Broker snapshot is the ONLY confirmation of protection.
- Explicitly catches the reconciler gap: broker position with sl=0 / None / non-finite
  is classified as UNPROTECTED.
- Emergency default for UNPROTECTED / UNVERIFIED / PROTECTED_MISMATCH:
  1. Attempt to re-place the protective stop up to `max_replace_attempts` within
     `replace_timeout_seconds`.
  2. If not confirmed via broker snapshot within timeout/attempts (or broker
     disconnected / feed stale), request immediate FLATTEN via risk authority and
     HALT new entries, emitting critical alerts and audit events.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from types import MappingProxyType

from apex.domain import Position, Side
from apex.domain.trade_management_invariants import is_stop_monotonic
from apex.domain.trade_management_modification import ModificationRiskGate
from apex.observability import get_logger
from apex.trade_management.state_machine import PositionStateMachine
from apex.trade_management.types import (
    BrokerPositionView,
    BrokerSpecView,
    EmergencyAction,
    ManagedPosition,
    ManagementAction,
    ManagementProposal,
    PositionMgmtState,
    ProtectionStatus,
    TradeManagementAuditEvent,
    make_proposal_id,
)

__all__ = [
    "EmergencyConfig",
    "EmergencyProtectionController",
    "EmergencyResponse",
    "ModificationRiskGate",
    "ProtectionVerifierAdapter",
    "broker_view_from_domain_position",
]

_LOGGER = get_logger("apex.trade_management.protection")
_EPS = 1e-12


def broker_view_from_domain_position(
    pos: Position, captured_at: datetime
) -> BrokerPositionView:
    """Adapt an `apex.domain.Position` snapshot into a `BrokerPositionView`."""
    return BrokerPositionView(
        position_id=pos.position_id,
        symbol=pos.symbol,
        side=pos.side,
        lots=pos.lots,
        entry_price=pos.entry_price,
        stop_price=pos.stop_price,
        target_price=pos.target_price,
        ts=captured_at,
    )


class ProtectionVerifierAdapter:
    """Verifies broker-side protection from snapshots, closing the sl=0 gap."""

    def verify_position(
        self,
        local: ManagedPosition,
        broker: BrokerPositionView | None,
        *,
        spec: BrokerSpecView,
        broker_connected: bool = True,
        feed_stale: bool = False,
    ) -> ProtectionStatus:
        """Classify protection status of `local` against `broker` snapshot."""
        if not broker_connected or feed_stale:
            return ProtectionStatus.UNVERIFIED
        if broker is None or broker.lots <= _EPS:
            return ProtectionStatus.MISSING

        sl = broker.stop_price
        # Explicitly catch sl == 0, None, NaN, inf (audit reconciler gap).
        if sl is None or not math.isfinite(sl) or sl <= 0.0:
            return ProtectionStatus.UNPROTECTED

        # Stop must never be worse than initial_stop or regressed vs confirmed_stop.
        if not is_stop_monotonic(local, sl):
            return ProtectionStatus.PROTECTED_MISMATCH

        expected = (
            local.confirmed_stop
            if local.confirmed_stop is not None
            else local.initial_stop
        )
        tol = max(spec.tick_size * 1.5, 1e-9)
        if abs(sl - expected) <= tol:
            return ProtectionStatus.PROTECTED

        # Broker stop is strictly MORE protective than expected -> still protected.
        if (local.side is Side.LONG and sl > expected + tol) or (
            local.side is Side.SHORT and sl < expected - tol
        ):
            return ProtectionStatus.PROTECTED

        return ProtectionStatus.PROTECTED_MISMATCH

    def verify_portfolio(
        self,
        local_positions: Mapping[str, ManagedPosition],
        broker_positions: Sequence[BrokerPositionView],
        *,
        specs_by_symbol: Mapping[str, BrokerSpecView],
        default_spec: BrokerSpecView,
        broker_connected: bool = True,
        feed_stale: bool = False,
    ) -> dict[str, ProtectionStatus]:
        """Verify all local and broker positions, flagging UNEXPECTED exposure."""
        broker_by_id = {b.position_id: b for b in broker_positions}
        statuses: dict[str, ProtectionStatus] = {}
        for pid, local in local_positions.items():
            if local.state is PositionMgmtState.CLOSED:
                continue
            spec = specs_by_symbol.get(local.symbol, default_spec)
            statuses[pid] = self.verify_position(
                local,
                broker_by_id.get(pid),
                spec=spec,
                broker_connected=broker_connected,
                feed_stale=feed_stale,
            )
        for b in broker_positions:
            if b.position_id not in local_positions and b.lots > _EPS:
                statuses[b.position_id] = ProtectionStatus.UNEXPECTED
        return statuses


@dataclass(frozen=True, slots=True)
class EmergencyConfig:
    """Configuration for owner-approved emergency protection response."""

    max_replace_attempts: int = 2
    replace_timeout_seconds: float = 15.0
    halt_on_unexpected_exposure: bool = True


@dataclass(frozen=True, slots=True)
class EmergencyResponse:
    """Outcome of evaluating protection status for a position."""

    action: EmergencyAction
    position: ManagedPosition | None
    proposal: ManagementProposal | None
    halt_new_entries: bool
    alert_severity: str | None
    alert_message: str | None
    audit_events: tuple[TradeManagementAuditEvent, ...]


class EmergencyProtectionController:
    """Implements owner-approved emergency default (ADR-0007):

    Re-place protective stop; if not confirmed within short timeout/attempts,
    request immediate flatten via risk authority and halt new entries.
    """

    def __init__(
        self,
        *,
        config: EmergencyConfig | None = None,
        state_machine: PositionStateMachine | None = None,
    ) -> None:
        self._cfg = config if config is not None else EmergencyConfig()
        self._sm = (
            state_machine if state_machine is not None else PositionStateMachine()
        )

    def handle_position_protection(
        self,
        pos: ManagedPosition,
        broker_pos: BrokerPositionView | None,
        protection: ProtectionStatus,
        *,
        now: datetime,
        tick_size: float = 1e-5,
        broker_connected: bool = True,
        feed_stale: bool = False,
    ) -> EmergencyResponse:
        """Process broker snapshot + protection status and emit emergency action."""
        events: list[TradeManagementAuditEvent] = []
        updated, snap_ev = self._sm.on_broker_snapshot(
            pos, broker_pos, protection, now, tick_size=tick_size
        )
        events.append(snap_ev)

        if protection is ProtectionStatus.PROTECTED:
            return EmergencyResponse(
                action=EmergencyAction.NONE,
                position=updated,
                proposal=None,
                halt_new_entries=False,
                alert_severity=None,
                alert_message=None,
                audit_events=tuple(events),
            )

        if protection is ProtectionStatus.MISSING:
            return EmergencyResponse(
                action=EmergencyAction.NONE,
                position=updated,
                proposal=None,
                halt_new_entries=False,
                alert_severity="WARNING",
                alert_message=(
                    f"Position {pos.position_id} ({pos.symbol}) closed externally "
                    "or stopped out; local state adopted broker truth."
                ),
                audit_events=tuple(events),
            )

        # UNPROTECTED, UNVERIFIED, or PROTECTED_MISMATCH
        since = updated.unprotected_since or now
        elapsed = (now - since).total_seconds()
        can_retry = (
            broker_connected
            and not feed_stale
            and updated.replace_attempts < self._cfg.max_replace_attempts
            and elapsed < self._cfg.replace_timeout_seconds
        )

        if can_retry:
            target_stop = (
                updated.confirmed_stop
                if updated.confirmed_stop is not None
                else updated.initial_stop
            )
            updated = replace(
                updated,
                replace_attempts=updated.replace_attempts + 1,
                unprotected_since=since,
            )
            pid = make_proposal_id(
                position_id=updated.position_id,
                decided_at=now,
                rule_id="emergency_replace_stop",
                action=ManagementAction.MOVE_STOP,
                requested_stop=target_stop,
                requested_target=None,
                close_lots=None,
            )
            prop = ManagementProposal(
                proposal_id=pid,
                position_id=updated.position_id,
                strategy_id=updated.strategy_id,
                symbol=updated.symbol,
                action=ManagementAction.MOVE_STOP,
                requested_stop=target_stop,
                requested_target=None,
                close_lots=None,
                reason_code="EMERGENCY_REPLACE_STOP",
                rule_id="emergency_replace_stop",
                policy_id="emergency_controller",
                policy_version="1.0.0",
                decided_at=now,
                based_on_confirmed_stop=updated.confirmed_stop,
                priority=0,
            )
            rep_ev = TradeManagementAuditEvent(
                event_type="TM_EMERGENCY_REPLACE_STOP",
                timestamp=now,
                position_id=updated.position_id,
                symbol=updated.symbol,
                strategy_id=updated.strategy_id,
                from_state=updated.state.value,
                to_state=updated.state.value,
                protection_status=protection.value,
                reason_code="EMERGENCY_REPLACE_STOP",
                payload=MappingProxyType(
                    {
                        "attempt": updated.replace_attempts,
                        "max_attempts": self._cfg.max_replace_attempts,
                        "target_stop": target_stop,
                    }
                ),
            )
            events.append(rep_ev)
            _LOGGER.warning(
                "Emergency stop replacement requested",
                extra={
                    "position_id": updated.position_id,
                    "attempt": updated.replace_attempts,
                    "target_stop": target_stop,
                },
            )
            return EmergencyResponse(
                action=EmergencyAction.REPLACE_STOP,
                position=updated,
                proposal=prop,
                halt_new_entries=False,
                alert_severity="WARNING",
                alert_message=(
                    f"Unprotected position {updated.position_id} ({updated.symbol}); "
                    f"re-placing stop attempt {updated.replace_attempts}/"
                    f"{self._cfg.max_replace_attempts}."
                ),
                audit_events=tuple(events),
            )

        # Timeout or attempts exhausted or disconnected/stale -> FLATTEN + HALT!
        emerg_pos, emerg_ev = self._sm.mark_emergency(
            updated, reason="PROTECTION_CONFIRMATION_FAILED", now=now
        )
        events.append(emerg_ev)
        closing_pos, close_ev = self._sm.mark_closing(
            emerg_pos, reason="EMERGENCY_FLATTEN_UNPROTECTED", now=now
        )
        events.append(close_ev)
        pid = make_proposal_id(
            position_id=closing_pos.position_id,
            decided_at=now,
            rule_id="emergency_flatten",
            action=ManagementAction.CLOSE,
            requested_stop=None,
            requested_target=None,
            close_lots=closing_pos.confirmed_lots,
        )
        flatten_prop = ManagementProposal(
            proposal_id=pid,
            position_id=closing_pos.position_id,
            strategy_id=closing_pos.strategy_id,
            symbol=closing_pos.symbol,
            action=ManagementAction.CLOSE,
            requested_stop=None,
            requested_target=None,
            close_lots=closing_pos.confirmed_lots,
            reason_code="EMERGENCY_FLATTEN_UNPROTECTED",
            rule_id="emergency_flatten",
            policy_id="emergency_controller",
            policy_version="1.0.0",
            decided_at=now,
            based_on_confirmed_stop=closing_pos.confirmed_stop,
            priority=0,
        )
        _LOGGER.error(
            "Emergency flatten and halt triggered",
            extra={
                "position_id": closing_pos.position_id,
                "protection": protection.value,
                "attempts": closing_pos.replace_attempts,
                "elapsed_s": elapsed,
            },
        )
        return EmergencyResponse(
            action=EmergencyAction.FLATTEN_AND_HALT,
            position=closing_pos,
            proposal=flatten_prop,
            halt_new_entries=True,
            alert_severity="CRITICAL",
            alert_message=(
                f"CRITICAL: Position {closing_pos.position_id} ({closing_pos.symbol}) "
                f"remained {protection.value}; flattening and halting new entries."
            ),
            audit_events=tuple(events),
        )

    def handle_unexpected_exposure(
        self, broker_pos: BrokerPositionView, *, now: datetime
    ) -> EmergencyResponse:
        """Handle an unexpected broker position absent from local state."""
        pid = make_proposal_id(
            position_id=broker_pos.position_id,
            decided_at=now,
            rule_id="emergency_unexpected_exposure",
            action=ManagementAction.CLOSE,
            requested_stop=None,
            requested_target=None,
            close_lots=broker_pos.lots,
        )
        prop = ManagementProposal(
            proposal_id=pid,
            position_id=broker_pos.position_id,
            strategy_id="UNKNOWN",
            symbol=broker_pos.symbol,
            action=ManagementAction.CLOSE,
            requested_stop=None,
            requested_target=None,
            close_lots=broker_pos.lots,
            reason_code="UNEXPECTED_BROKER_EXPOSURE",
            rule_id="emergency_unexpected_exposure",
            policy_id="emergency_controller",
            policy_version="1.0.0",
            decided_at=now,
            based_on_confirmed_stop=broker_pos.stop_price,
            priority=0,
        )
        ev = TradeManagementAuditEvent(
            event_type="TM_UNEXPECTED_EXPOSURE",
            timestamp=now,
            position_id=broker_pos.position_id,
            symbol=broker_pos.symbol,
            strategy_id="UNKNOWN",
            from_state="NONE",
            to_state=PositionMgmtState.EMERGENCY.value,
            protection_status=ProtectionStatus.UNEXPECTED.value,
            reason_code="UNEXPECTED_BROKER_EXPOSURE",
            payload=MappingProxyType(
                {"lots": broker_pos.lots, "broker_stop": broker_pos.stop_price}
            ),
        )
        return EmergencyResponse(
            action=EmergencyAction.FLATTEN_AND_HALT,
            position=None,
            proposal=prop,
            halt_new_entries=self._cfg.halt_on_unexpected_exposure,
            alert_severity="CRITICAL",
            alert_message=(
                f"CRITICAL: Unexpected broker exposure {broker_pos.position_id} "
                f"({broker_pos.symbol}, {broker_pos.lots} lots); halting new entries."
            ),
            audit_events=(ev,),
        )

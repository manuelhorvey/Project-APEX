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

import hashlib
import hmac
import math
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from types import MappingProxyType

from apex.domain import Position, RiskVerdict, Side
from apex.observability import get_logger
from apex.trade_management.invariants import (
    check_broker_distance,
    is_stop_monotonic,
    normalise_partial_lots,
)
from apex.trade_management.state_machine import PositionStateMachine
from apex.trade_management.types import (
    BrokerPositionView,
    BrokerSpecView,
    EmergencyAction,
    ManagedPosition,
    ManagementAction,
    ManagementProposal,
    ModificationDecision,
    PositionMgmtState,
    ProtectionStatus,
    QuoteView,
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


class ModificationRiskGate:
    """Independent modification risk evaluator (design §5.2).

    Validates every `ManagementProposal` before execution:
    - Enforces monotonic stop (never loosens vs confirmed_stop or initial_stop).
    - Permits profit-side stops (does NOT apply entry 1:2.5 R:R rule).
    - Checks broker stops/freeze distance.
    - Rejects stale proposals and returns cached signed decisions for duplicates.
    - Always allows protective CLOSE and emergency stop replacement even when
      halted or daily loss limit is reached; blocks non-protective modifications.
    """

    def __init__(
        self,
        *,
        signing_key: bytes | None = None,
        max_proposal_age_seconds: float = 3600.0,
    ) -> None:
        if signing_key is not None and not signing_key:
            msg = "ModificationRiskGate signing_key must be non-empty"
            raise ValueError(msg)
        self._signing_key = (
            signing_key if signing_key is not None else secrets.token_bytes(32)
        )
        self._max_age = max_proposal_age_seconds
        self._cache: dict[str, ModificationDecision] = {}

    def _sign(
        self,
        decision_id: str,
        proposal_id: str,
        verdict: RiskVerdict,
        decided_at: datetime,
    ) -> str:
        msg = (
            f"{decision_id}|{proposal_id}|{verdict.value}|{decided_at.isoformat()}"
        ).encode()
        return hmac.new(self._signing_key, msg, hashlib.sha256).hexdigest()

    def verify_signature(self, decision: ModificationDecision) -> bool:
        """Verify HMAC-SHA256 authority signature on `decision`."""
        expected = self._sign(
            decision.decision_id,
            decision.proposal_id,
            decision.verdict,
            decision.decided_at,
        )
        return hmac.compare_digest(decision.authority_signature, expected)

    def evaluate_modification(
        self,
        proposal: ManagementProposal,
        position: ManagedPosition,
        quote: QuoteView,
        spec: BrokerSpecView,
        now: datetime,
        *,
        daily_loss_limit_reached: bool = False,
        halted: bool = False,
    ) -> ModificationDecision:
        """Evaluate `proposal` and return a cryptographically signed decision."""
        if proposal.proposal_id in self._cache:
            return self._cache[proposal.proposal_id]

        decision_id = (
            "mod-"
            + hashlib.sha256(
                f"{proposal.proposal_id}|{now.isoformat()}".encode()
            ).hexdigest()[:20]
        )

        def _make(
            verdict: RiskVerdict,
            *,
            stop: float | None = None,
            target: float | None = None,
            lots: float | None = None,
            reasons: tuple[str, ...] = (),
        ) -> ModificationDecision:
            sig = self._sign(decision_id, proposal.proposal_id, verdict, now)
            dec = ModificationDecision(
                decision_id=decision_id,
                proposal_id=proposal.proposal_id,
                verdict=verdict,
                decided_at=now,
                approved_stop=stop,
                approved_target=target,
                approved_close_lots=lots,
                reasons=reasons,
                authority_signature=sig,
            )
            self._cache[proposal.proposal_id] = dec
            return dec

        age = (now - proposal.decided_at).total_seconds()
        if age > self._max_age or age < -60.0:
            return _make(RiskVerdict.REJECTED, reasons=("STALE_PROPOSAL",))

        if proposal.action is ManagementAction.CLOSE:
            return _make(
                RiskVerdict.APPROVED,
                lots=position.confirmed_lots,
                reasons=("CLOSE_APPROVED",),
            )

        if proposal.action is ManagementAction.MOVE_STOP:
            if proposal.requested_stop is None:
                return _make(RiskVerdict.REJECTED, reasons=("MISSING_STOP_PRICE",))
            if not is_stop_monotonic(position, proposal.requested_stop):
                return _make(
                    RiskVerdict.REJECTED, reasons=("STOP_LOOSENING_FORBIDDEN",)
                )
            ok, reason = check_broker_distance(
                proposal.requested_stop, position.side, quote, spec, is_stop=True
            )
            if not ok:
                return _make(RiskVerdict.REJECTED, reasons=(reason,))
            return _make(
                RiskVerdict.APPROVED,
                stop=proposal.requested_stop,
                reasons=("STOP_MODIFICATION_APPROVED",),
            )

        if halted or daily_loss_limit_reached:
            return _make(
                RiskVerdict.HALTED,
                reasons=("HALTED_OR_DAILY_LOSS_LIMIT",),
            )

        if proposal.action is ManagementAction.MOVE_TARGET:
            if proposal.requested_target is None:
                return _make(RiskVerdict.REJECTED, reasons=("MISSING_TARGET_PRICE",))
            ok, reason = check_broker_distance(
                proposal.requested_target, position.side, quote, spec, is_stop=False
            )
            if not ok:
                return _make(RiskVerdict.REJECTED, reasons=(reason,))
            return _make(
                RiskVerdict.APPROVED,
                target=proposal.requested_target,
                reasons=("TARGET_MODIFICATION_APPROVED",),
            )

        if proposal.action is ManagementAction.PARTIAL_CLOSE:
            req_lots = proposal.close_lots or 0.0
            if req_lots <= 0 or req_lots > position.confirmed_lots + _EPS:
                return _make(RiskVerdict.REJECTED, reasons=("INVALID_PARTIAL_LOTS",))
            norm_lots = normalise_partial_lots(req_lots, position.confirmed_lots, spec)
            if norm_lots <= 0:
                return _make(RiskVerdict.REJECTED, reasons=("LOT_STEP_OR_MIN_LOT",))
            return _make(
                RiskVerdict.APPROVED,
                lots=norm_lots,
                reasons=("PARTIAL_CLOSE_APPROVED",),
            )

        return _make(RiskVerdict.REJECTED, reasons=("UNSUPPORTED_ACTION",))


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

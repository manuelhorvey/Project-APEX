"""Demo execution coordinator wiring OMS, reconciler, and emergency protection.

Implements the owner-approved ADR-0007 emergency protection default on top of
`Mt5DemoBrokerAdapter`:
1. Every entry order routes through `DefaultOrderManagementSystem` with a
   signed `IndependentRiskAuthority` decision (staged onto `Mt5DemoBrokerAdapter`).
2. After fills or on each monitoring tick, `reconcile_and_verify_protection`
   runs `DefaultReconciler` against broker snapshots AND runs
   `ProtectionVerifierAdapter` to explicitly catch `sl=0` / missing protection.
3. On `UNPROTECTED` / `UNVERIFIED` / `PROTECTED_MISMATCH`,
   `EmergencyProtectionController` first attempts to re-place the protective SL
   via `modify_position_sl_tp`. If re-placement fails or cannot be confirmed via
   broker snapshot within the short timeout/attempt budget, it executes an
   explicit reduce-only `close_position` flatten and halts new entries via
   `KillSwitch.halt_all`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from apex.execution.order_audit import OrderAuditLog

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from types import MappingProxyType

from apex.domain import (
    BrokerError,
    Order,
    OrderIntent,
    Position,
    RiskDecision,
    RiskVetoError,
    Side,
)
from apex.execution import (
    DefaultOrderManagementSystem,
    Mt5DemoBrokerAdapter,
)
from apex.observability import get_logger
from apex.reconciliation import (
    AdapterBrokerSnapshotProvider,
    BrokerStateSnapshot,
    DefaultReconciler,
    DiscrepancySeverity,
    ReconciliationDiscrepancy,
    ReconciliationOutcome,
    ReconciliationReport,
)
from apex.risk import KillSwitch
from apex.trade_management import (
    BrokerSpecView,
    EmergencyAction,
    EmergencyProtectionController,
    ManagedPosition,
    ProtectionStatus,
    ProtectionVerifierAdapter,
    broker_view_from_domain_position,
)

__all__ = [
    "DemoEmergencyActionRecord",
    "DemoExecutionCoordinator",
    "DemoVerificationCycleResult",
    "EmergencyAuthFactory",
    "is_foreign_broker_position",
]

_LOGGER = get_logger("apex.runtime.demo_execution")

EmergencyAuthFactory = Callable[
    [ManagedPosition, EmergencyAction, float],
    tuple[OrderIntent, RiskDecision],
]


def is_foreign_broker_position(
    pos: Position, apex_strategy_ids: frozenset[str] | set[str] = frozenset()
) -> bool:
    """True when a broker position was not opened by APEX.

    APEX entry orders carry the MT5 idempotency comment prefix apex:. Each
    demo cycle is a fresh process, so the adapter recovers the strategy from
    the order audit log, or reports that comment when no entry is recorded.
    A configured APEX strategy id also marks an APEX position.
    """
    sid = (pos.strategy_id or "").strip()
    if sid.startswith("apex:"):
        return False
    return sid not in apex_strategy_ids


def _has_valid_stop(pos: Position) -> bool:
    sl = pos.stop_price
    return sl is not None and math.isfinite(sl) and sl > 0.0


class _ExcludingSnapshotProvider:
    """Snapshot provider view that hides foreign positions from reconciliation."""

    def __init__(
        self, inner: AdapterBrokerSnapshotProvider, excluded_ids: frozenset[str]
    ) -> None:
        self._inner = inner
        self._excluded_ids = excluded_ids

    def fetch_snapshot(self) -> BrokerStateSnapshot:
        snap = self._inner.fetch_snapshot()
        return replace(
            snap,
            positions=tuple(
                p for p in snap.positions if p.position_id not in self._excluded_ids
            ),
        )


@dataclass(frozen=True, slots=True)
class DemoEmergencyActionRecord:
    """Record of an emergency action attempted against the MT5 demo adapter."""

    position_id: str
    symbol: str
    protection_status: ProtectionStatus
    action: EmergencyAction
    succeeded: bool
    detail: str


@dataclass(frozen=True, slots=True)
class DemoVerificationCycleResult:
    """Combined outcome of reconciliation + protection verification + emergency loop."""

    reconciliation: ReconciliationOutcome
    protection_statuses: Mapping[str, ProtectionStatus]
    updated_positions: Mapping[str, ManagedPosition]
    emergency_actions: tuple[DemoEmergencyActionRecord, ...]
    halted_new_entries: bool
    halt_reason: str | None = None


class DemoExecutionCoordinator:
    """Coordinates OMS, MT5 demo adapter, reconciler, and emergency protection."""

    def __init__(
        self,
        *,
        oms: DefaultOrderManagementSystem,
        adapter: Mt5DemoBrokerAdapter,
        reconciler: DefaultReconciler,
        kill_switch: KillSwitch,
        protection_verifier: ProtectionVerifierAdapter | None = None,
        emergency_controller: EmergencyProtectionController | None = None,
        clock: Callable[[], datetime] | None = None,
        audit_log: OrderAuditLog | None = None,
        exclude_foreign_positions: bool = False,
        apex_strategy_ids: frozenset[str] = frozenset(),
        foreign_unprotected_warn: bool = False,
    ) -> None:
        self._exclude_foreign_positions = bool(exclude_foreign_positions)
        self._foreign_unprotected_warn = bool(foreign_unprotected_warn)
        self._apex_strategy_ids = frozenset(apex_strategy_ids)
        self._audit_log = audit_log
        self._oms = oms
        self._adapter = adapter
        self._reconciler = reconciler
        self._kill_switch = kill_switch
        self._verifier = (
            protection_verifier
            if protection_verifier is not None
            else ProtectionVerifierAdapter()
        )
        self._emergency = (
            emergency_controller
            if emergency_controller is not None
            else EmergencyProtectionController()
        )
        self._clock = clock if clock is not None else (lambda: datetime.now(UTC))

    def _audit(self, event_type: str, payload: Mapping[str, object]) -> None:
        """Append a coordinator event to the durable audit log, if configured."""
        if self._audit_log is not None:
            self._audit_log.append(event_type, payload, source="demo_coordinator")

    @property
    def oms(self) -> DefaultOrderManagementSystem:
        """Return the underlying Order Management System."""
        return self._oms

    @property
    def adapter(self) -> Mt5DemoBrokerAdapter:
        """Return the underlying MT5 demo broker adapter."""
        return self._adapter

    def submit_entry(
        self,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> Order:
        """Submit a risk-approved entry order through OMS -> Mt5DemoBrokerAdapter."""
        self._audit(
            "COORDINATOR_ENTRY_REQUESTED",
            {"intent": intent, "decision_id": decision.decision_id},
        )
        ks_state = self._kill_switch.status()
        if ks_state.global_halted:
            msg = (
                f"DemoExecutionCoordinator blocked entry {intent.intent_id!r}: "
                f"kill switch is HALTED ({ks_state.reason})."
            )
            raise RiskVetoError(msg)
        self._adapter.stage_authorization(intent, decision)
        try:
            order = self._oms.submit_intent(intent, decision)
        except Exception as exc:
            self._audit(
                "COORDINATOR_ENTRY_FAILED",
                {"intent_id": intent.intent_id, "error": repr(exc)},
            )
            raise
        self._audit("COORDINATOR_ENTRY_RESULT", {"order": order})
        return order

    def modify_protection(
        self,
        position_id: str,
        *,
        stop_price: float,
        target_price: float | None = None,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> Position:
        """Modify SL/TP on an open hedging ticket and confirm via broker snapshot."""
        self._audit(
            "COORDINATOR_MODIFY_REQUESTED",
            {
                "position_id": position_id,
                "stop_price": stop_price,
                "target_price": target_price,
                "intent": intent,
                "decision_id": decision.decision_id,
            },
        )
        return self._adapter.modify_position_sl_tp(
            position_id,
            stop_price=stop_price,
            target_price=target_price,
            intent=intent,
            decision=decision,
        )

    def close_position(
        self,
        position_id: str,
        *,
        intent: OrderIntent,
        decision: RiskDecision,
        lots: float | None = None,
    ) -> Order:
        """Execute an explicit reduce-only close on a hedging position ticket."""
        self._audit(
            "COORDINATOR_CLOSE_REQUESTED",
            {
                "position_id": position_id,
                "lots": lots,
                "intent": intent,
                "decision_id": decision.decision_id,
            },
        )
        return self._adapter.close_position(
            position_id,
            intent=intent,
            decision=decision,
            lots=lots,
        )

    def reconcile_and_verify_protection(
        self,
        *,
        managed_positions: Mapping[str, ManagedPosition],
        specs_by_symbol: Mapping[str, BrokerSpecView],
        default_spec: BrokerSpecView,
        local_equity_usd: float,
        emergency_auth_factory: EmergencyAuthFactory | None = None,
        broker_connected: bool = True,
        feed_stale: bool = False,
        now: datetime | None = None,
    ) -> DemoVerificationCycleResult:
        """Run reconciliation, protection check, and ADR-0007 emergency loop."""
        ts = (now if now is not None else self._clock()).astimezone(UTC)

        provider = AdapterBrokerSnapshotProvider(
            self._adapter,
            open_orders_fn=lambda: tuple(self._adapter.fetch_open_orders()),
            equity_fn=self._adapter.fetch_account_equity,
            source="mt5_demo_bridge",
            clock=lambda: ts,
        )
        broker_positions = (
            tuple(self._adapter.fetch_open_positions()) if broker_connected else ()
        )
        foreign_positions: tuple[Position, ...] = ()
        if self._exclude_foreign_positions:
            foreign_positions = tuple(
                p
                for p in broker_positions
                if is_foreign_broker_position(p, self._apex_strategy_ids)
            )
        if foreign_positions:
            # Foreign positions are reconciled separately below so that a
            # protected manual trade is not a CRITICAL ghost finding.
            filtered = _ExcludingSnapshotProvider(
                provider, frozenset(p.position_id for p in foreign_positions)
            )
            base = self._reconciler.reconcile_oms_with_provider(
                self._oms,
                filtered,
                local_equity_usd=local_equity_usd,
            )
            extra: list[ReconciliationDiscrepancy] = []
            for fp in foreign_positions:
                if _has_valid_stop(fp):
                    extra.append(
                        ReconciliationDiscrepancy(
                            code="FOREIGN_POSITION_PROTECTED",
                            severity=DiscrepancySeverity.INFO,
                            symbol=fp.symbol,
                            description=(
                                f"Foreign (non-APEX) {fp.side.value} {fp.lots:.4f} "
                                f"lots on {fp.symbol} ticket {fp.position_id} has "
                                f"broker SL={fp.stop_price}; excluded from APEX "
                                "limits, not modified by APEX"
                            ),
                        )
                    )
                elif self._foreign_unprotected_warn:
                    extra.append(
                        ReconciliationDiscrepancy(
                            code="FOREIGN_POSITION_UNPROTECTED",
                            severity=DiscrepancySeverity.WARNING,
                            symbol=fp.symbol,
                            description=(
                                f"Foreign (non-APEX) broker open {fp.side.value} "
                                f"{fp.lots:.4f} lots on {fp.symbol} ticket "
                                f"{fp.position_id} has no valid protective stop "
                                f"(stop_price={fp.stop_price}); warn-only by "
                                "demo_execution.foreign_unprotected_action=warn, "
                                "not modified by APEX"
                            ),
                        )
                    )
                else:
                    extra.append(
                        ReconciliationDiscrepancy(
                            code="UNPROTECTED_POSITION",
                            severity=DiscrepancySeverity.CRITICAL,
                            symbol=fp.symbol,
                            description=(
                                f"Foreign (non-APEX) broker open {fp.side.value} "
                                f"{fp.lots:.4f} lots on {fp.symbol} ticket "
                                f"{fp.position_id} has no valid protective stop "
                                f"(stop_price={fp.stop_price})"
                            ),
                        )
                    )
            merged_report = ReconciliationReport(
                checked_at=base.report.checked_at,
                is_clean=base.report.is_clean
                and not any(
                    d.severity
                    in (DiscrepancySeverity.WARNING, DiscrepancySeverity.CRITICAL)
                    for d in extra
                ),
                discrepancies=(*base.report.discrepancies, *extra),
                local_equity_usd=base.report.local_equity_usd,
                broker_equity_usd=base.report.broker_equity_usd,
            )
            recon_outcome = self._reconciler.evaluate_report(merged_report)
            for d in extra:
                if d.severity is DiscrepancySeverity.INFO:
                    log = _LOGGER.info
                elif d.severity is DiscrepancySeverity.WARNING:
                    log = _LOGGER.warning
                else:
                    log = _LOGGER.critical
                log(
                    d.code,
                    extra={"symbol": d.symbol, "detail": d.description},
                )
        else:
            recon_outcome = self._reconciler.reconcile_oms_with_provider(
                self._oms,
                provider,
                local_equity_usd=local_equity_usd,
            )
        broker_views = tuple(
            broker_view_from_domain_position(pos, ts) for pos in broker_positions
        )
        broker_view_by_id = {v.position_id: v for v in broker_views}

        statuses = self._verifier.verify_portfolio(
            managed_positions,
            broker_views,
            specs_by_symbol=specs_by_symbol,
            default_spec=default_spec,
            broker_connected=broker_connected,
            feed_stale=feed_stale,
        )

        updated: dict[str, ManagedPosition] = dict(managed_positions)
        actions: list[DemoEmergencyActionRecord] = []
        halted = recon_outcome.should_halt
        halt_reason = recon_outcome.halt_reason

        foreign_ids = {p.position_id for p in foreign_positions}
        for pid, mpos in managed_positions.items():
            status = statuses.get(pid, ProtectionStatus.UNVERIFIED)
            if pid in foreign_ids:
                # Never modify or close the owner's manual positions. Their
                # protection state is handled by reconciliation above.
                continue
            spec = specs_by_symbol.get(mpos.symbol, default_spec)
            resp = self._emergency.handle_position_protection(
                mpos,
                broker_view_by_id.get(pid),
                status,
                now=ts,
                tick_size=spec.tick_size,
                broker_connected=broker_connected,
                feed_stale=feed_stale,
            )
            if resp.position is not None:
                updated[pid] = resp.position

            if resp.action is EmergencyAction.NONE:
                continue

            if resp.action is EmergencyAction.REPLACE_STOP:
                target_sl = (
                    resp.proposal.requested_stop
                    if resp.proposal is not None
                    and resp.proposal.requested_stop is not None
                    else mpos.initial_stop
                )
                succeeded, detail = self._attempt_replace_stop(
                    mpos,
                    target_sl,
                    emergency_auth_factory,
                )
                actions.append(
                    DemoEmergencyActionRecord(
                        position_id=pid,
                        symbol=mpos.symbol,
                        protection_status=status,
                        action=EmergencyAction.REPLACE_STOP,
                        succeeded=succeeded,
                        detail=detail,
                    )
                )
                continue

            if resp.action is EmergencyAction.FLATTEN_AND_HALT:
                succeeded, detail = self._attempt_emergency_flatten(
                    mpos,
                    emergency_auth_factory,
                    broker_connected=broker_connected,
                )
                actions.append(
                    DemoEmergencyActionRecord(
                        position_id=pid,
                        symbol=mpos.symbol,
                        protection_status=status,
                        action=EmergencyAction.FLATTEN_AND_HALT,
                        succeeded=succeeded,
                        detail=detail,
                    )
                )
                halted = True
                reason = (
                    resp.alert_message
                    or f"Emergency flatten+halt for unprotected {pid} ({mpos.symbol})"
                )
                halt_reason = reason
                self._kill_switch.halt_all(reason)

        self._audit(
            "COORDINATOR_VERIFICATION_CYCLE",
            {
                "reconciliation_is_clean": recon_outcome.report.is_clean,
                "reconciliation_action": recon_outcome.action,
                "discrepancies": recon_outcome.report.discrepancies,
                "protection_statuses": dict(statuses),
                "emergency_actions": actions,
                "halted_new_entries": halted,
                "halt_reason": halt_reason,
                "broker_positions": broker_positions,
            },
        )
        return DemoVerificationCycleResult(
            reconciliation=recon_outcome,
            protection_statuses=MappingProxyType(statuses),
            updated_positions=MappingProxyType(updated),
            emergency_actions=tuple(actions),
            halted_new_entries=halted,
            halt_reason=halt_reason,
        )

    def _attempt_replace_stop(
        self,
        mpos: ManagedPosition,
        target_sl: float,
        auth_factory: EmergencyAuthFactory | None,
    ) -> tuple[bool, str]:
        if auth_factory is None:
            return (False, "No emergency_auth_factory provided for REPLACE_STOP")
        try:
            intent, decision = auth_factory(
                mpos, EmergencyAction.REPLACE_STOP, target_sl
            )
            confirmed = self._adapter.modify_position_sl_tp(
                mpos.position_id,
                stop_price=target_sl,
                target_price=mpos.confirmed_target or mpos.initial_target,
                intent=intent,
                decision=decision,
            )
            return (
                True,
                f"Re-placed and confirmed protective SL={confirmed.stop_price} "
                f"on ticket {mpos.position_id}",
            )
        except (BrokerError, RiskVetoError) as exc:
            _LOGGER.error(
                "Emergency REPLACE_STOP failed",
                extra={"position_id": mpos.position_id, "error": str(exc)},
            )
            return (False, str(exc))

    def _attempt_emergency_flatten(
        self,
        mpos: ManagedPosition,
        auth_factory: EmergencyAuthFactory | None,
        *,
        broker_connected: bool,
    ) -> tuple[bool, str]:
        if not broker_connected:
            return (False, "Broker disconnected; entries halted pending manual flatten")
        if auth_factory is None:
            return (False, "No emergency_auth_factory provided for FLATTEN_AND_HALT")
        try:
            intent, decision = auth_factory(mpos, EmergencyAction.FLATTEN_AND_HALT, 0.0)
            expected_side = Side.SHORT if mpos.side is Side.LONG else Side.LONG
            if not intent.reduce_only or intent.side is not expected_side:
                return (
                    False,
                    "Emergency flatten intent must set reduce_only and opposite side",
                )
            closed = self._adapter.close_position(
                mpos.position_id,
                intent=intent,
                decision=decision,
                lots=mpos.confirmed_lots
                if mpos.confirmed_lots > 0
                else mpos.initial_lots,
            )
            return (
                True,
                f"Emergency flattened ticket {mpos.position_id} "
                f"(status={closed.status.value}, id={closed.broker_order_id})",
            )
        except (BrokerError, RiskVetoError) as exc:
            _LOGGER.critical(
                "Emergency FLATTEN_AND_HALT failed; entries remain HALTED",
                extra={"position_id": mpos.position_id, "error": str(exc)},
            )
            return (False, str(exc))

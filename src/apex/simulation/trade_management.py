"""Simulation integration for `apex.trade_management` (Layer 6).

Connects `LocalSimulatedBrokerAdapter` to `TradeManagementPolicy`,
`PositionStateMachine`, `ModificationRiskGate`, `ProtectionVerifierAdapter`,
and `EmergencyProtectionController`, including deterministic failure injection
for all Brief §12 scenarios. Never contacts any real or demo broker.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from apex.domain import Bar, Position, Side
from apex.domain.trade_management_modification import ModificationRiskEvaluator
from apex.simulation.broker_adapter import LocalSimulatedBrokerAdapter
from apex.trade_management import (
    BrokerSpecView,
    EconomicCalendarProvider,
    EmergencyConfig,
    EmergencyProtectionController,
    EmergencyResponse,
    ManagedPosition,
    ManagementAction,
    ManagementContext,
    ManagementProposal,
    MarketView,
    ModificationRiskGate,
    PositionStateMachine,
    PositionStateStore,
    ProtectionStatus,
    ProtectionVerifierAdapter,
    QuoteView,
    TradeManagementAuditEvent,
    TradeManagementPolicy,
    broker_view_from_domain_position,
)

__all__ = [
    "FaultInjectionConfig",
    "TradeManagedSimulatedBroker",
]


@dataclass
class FaultInjectionConfig:
    """Mutable fault-injection switches for Brief §12 failure-mode testing."""

    reject_modify: bool = False
    delay_modify_steps: int = 0
    drop_stop_to_zero: bool = False
    broker_disconnected: bool = False
    feed_stale: bool = False
    partial_close_fails: bool = False
    daily_loss_limit_reached: bool = False
    spread_spike_mult: float = 1.0


class TradeManagedSimulatedBroker:
    """Simulated broker harness executing trade-management policies identically."""

    def __init__(
        self,
        *,
        policy: TradeManagementPolicy,
        broker: LocalSimulatedBrokerAdapter | None = None,
        risk_gate: ModificationRiskEvaluator | None = None,
        emergency_config: EmergencyConfig | None = None,
        state_store: PositionStateStore | None = None,
        event_calendar: EconomicCalendarProvider | None = None,
        faults: FaultInjectionConfig | None = None,
    ) -> None:
        self._policy = policy
        self._broker = broker if broker is not None else LocalSimulatedBrokerAdapter()
        self._risk_gate: ModificationRiskEvaluator = (
            risk_gate if risk_gate is not None else ModificationRiskGate()
        )
        self._sm = PositionStateMachine()
        self._verifier = ProtectionVerifierAdapter()
        self._emergency = EmergencyProtectionController(
            config=emergency_config, state_machine=self._sm
        )
        self._store = state_store
        self._calendar = event_calendar
        self.faults = faults if faults is not None else FaultInjectionConfig()
        self._managed: dict[str, ManagedPosition] = {}
        self._broker_positions: dict[str, Position] = {}
        self._delayed_mods: list[tuple[int, ManagementProposal]] = []
        self._audit_log: list[TradeManagementAuditEvent] = []
        self._alerts: list[tuple[str, str]] = []
        self._entries_halted: bool = False

    @property
    def entries_halted(self) -> bool:
        """True once an emergency response has halted new entries."""
        return self._entries_halted

    @property
    def audit_log(self) -> tuple[TradeManagementAuditEvent, ...]:
        """All recorded trade-management audit events."""
        return tuple(self._audit_log)

    @property
    def alerts(self) -> tuple[tuple[str, str], ...]:
        """All recorded `(severity, message)` alerts."""
        return tuple(self._alerts)

    @property
    def managed_positions(self) -> dict[str, ManagedPosition]:
        """Current local managed positions."""
        return dict(self._managed)

    @property
    def broker_positions(self) -> dict[str, Position]:
        """Current simulated broker positions."""
        return dict(self._broker_positions)

    def open_position(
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
        spec: BrokerSpecView,
        accrued_cost_price: float = 0.0,
    ) -> ManagedPosition:
        """Open a simulated broker position and confirm initial protection."""
        pos, open_ev = self._sm.create_initial(
            position_id=position_id,
            strategy_id=strategy_id,
            symbol=symbol,
            side=side,
            lots=lots,
            entry_price=entry_price,
            initial_stop=initial_stop,
            initial_target=initial_target,
            opened_at=opened_at,
            accrued_cost_price=accrued_cost_price,
        )
        self._audit_log.append(open_ev)

        broker_sl = 0.0 if self.faults.drop_stop_to_zero else initial_stop
        broker_pos = Position(
            position_id=position_id,
            strategy_id=strategy_id,
            symbol=symbol,
            side=side,
            lots=lots,
            entry_price=entry_price,
            opened_at=opened_at,
            stop_price=broker_sl,
            target_price=initial_target,
        )
        self._broker_positions[position_id] = broker_pos
        bview = broker_view_from_domain_position(broker_pos, opened_at)
        status = self._verifier.verify_position(
            pos,
            bview,
            spec=spec,
            broker_connected=not self.faults.broker_disconnected,
            feed_stale=self.faults.feed_stale,
        )
        pos, snap_ev = self._sm.on_broker_snapshot(
            pos, bview, status, opened_at, tick_size=spec.tick_size
        )
        self._audit_log.append(snap_ev)
        self._managed[position_id] = pos
        self._persist()
        return pos

    def inject_external_close(self, position_id: str) -> None:
        """Simulate an external close or broker stop-out."""
        self._broker_positions.pop(position_id, None)

    def inject_unexpected_position(self, pos: Position) -> None:
        """Simulate an unexpected broker position absent from local state."""
        self._broker_positions[pos.position_id] = pos

    def inject_broker_stop_override(self, position_id: str, new_stop: float) -> None:
        """Mutate broker-side stop directly (e.g. sl=0 or drifted stop)."""
        if position_id in self._broker_positions:
            self._broker_positions[position_id] = replace(
                self._broker_positions[position_id], stop_price=new_stop
            )

    def simulate_restart(self) -> None:
        """Clear in-memory managed positions and reload from `PositionStateStore`."""
        if self._store is None:
            msg = "simulate_restart requires a PositionStateStore"
            raise RuntimeError(msg)
        self._managed = self._store.load()

    def step_bar(
        self,
        *,
        bar: Bar,
        closed_bars: tuple[Bar, ...],
        atr: float,
        quote: QuoteView,
        spec: BrokerSpecView,
        now: datetime,
        volatility_ratio: float = 1.0,
    ) -> list[EmergencyResponse]:
        """Process one bar: apply delayed mods, verify protection, evaluate policy."""
        # 0. Flush any delayed modifications whose countdown reached 0
        still_delayed: list[tuple[int, ManagementProposal]] = []
        for rem, prop in self._delayed_mods:
            if rem <= 1:
                self._apply_to_broker(prop)
            else:
                still_delayed.append((rem - 1, prop))
        self._delayed_mods = still_delayed

        # 1. Check for gap-through-stop on broker side before evaluation
        self._check_intrabar_stop_or_target(bar)

        # 2. Verify protection across portfolio (including unexpected exposure)
        bviews = [
            broker_view_from_domain_position(bp, now)
            for bp in self._broker_positions.values()
        ]
        bview_by_id = {bv.position_id: bv for bv in bviews}
        statuses = self._verifier.verify_portfolio(
            self._managed,
            bviews,
            specs_by_symbol={bar.symbol: spec},
            default_spec=spec,
            broker_connected=not self.faults.broker_disconnected,
            feed_stale=self.faults.feed_stale,
        )

        responses: list[EmergencyResponse] = []
        for pid, status in statuses.items():
            if status is ProtectionStatus.UNEXPECTED:
                resp = self._emergency.handle_unexpected_exposure(
                    bview_by_id[pid], now=now
                )
                responses.append(resp)
                self._record_response(resp)
                if resp.proposal is not None and not self.faults.broker_disconnected:
                    self._apply_to_broker(resp.proposal)
                continue

            local = self._managed[pid]
            resp = self._emergency.handle_position_protection(
                local,
                bview_by_id.get(pid),
                status,
                now=now,
                tick_size=spec.tick_size,
                broker_connected=not self.faults.broker_disconnected,
                feed_stale=self.faults.feed_stale,
            )
            responses.append(resp)
            self._record_response(resp)
            if resp.position is not None:
                self._managed[pid] = resp.position
            if resp.proposal is not None:
                self._dispatch_proposal(
                    resp.proposal,
                    self._managed[pid],
                    quote,
                    spec,
                    now,
                    bypass_delay=True,
                )

        # 3. Evaluate policy on all PROTECTED open positions for bar.symbol
        spread_ratio = max(1.0, self.faults.spread_spike_mult)
        eff_quote = (
            QuoteView(
                bid=quote.bid,
                ask=quote.bid + quote.spread * spread_ratio,
                ts=quote.ts,
            )
            if spread_ratio > 1.0
            else quote
        )

        for pid, pos in list(self._managed.items()):
            if (
                pos.symbol != bar.symbol
                or pos.protection is not ProtectionStatus.PROTECTED
            ):
                continue
            pos = self._sm.update_bar_extremes(pos, bar)
            self._managed[pid] = pos
            ctx = ManagementContext(
                position=pos,
                market=MarketView(
                    closed_bars=closed_bars,
                    atr=atr,
                    volatility_ratio=volatility_ratio,
                    spread_ratio=spread_ratio,
                    is_stale=self.faults.feed_stale,
                ),
                quote=eff_quote,
                spec=spec,
                now=now,
                daily_loss_limit_reached=self.faults.daily_loss_limit_reached,
                event_calendar=self._calendar,
            )
            for prop in self._policy.evaluate(ctx):
                self._dispatch_proposal(prop, pos, eff_quote, spec, now)
                pos = self._managed[pid]

        self._persist()
        return responses

    def _dispatch_proposal(
        self,
        prop: ManagementProposal,
        pos: ManagedPosition,
        quote: QuoteView,
        spec: BrokerSpecView,
        now: datetime,
        *,
        bypass_delay: bool = False,
    ) -> None:
        dec = self._risk_gate.evaluate_modification(
            prop,
            pos,
            quote,
            spec,
            now,
            daily_loss_limit_reached=self.faults.daily_loss_limit_reached,
            halted=self._entries_halted,
        )
        if not dec.is_approved or not self._risk_gate.verify_signature(dec):
            return

        prev_state = pos.state
        pending_pos, disp_ev = self._sm.mark_modify_pending(pos, prop, now)
        self._managed[pos.position_id] = pending_pos
        self._audit_log.append(disp_ev)

        if self.faults.broker_disconnected or self.faults.reject_modify:
            restored, rej_ev = self._sm.on_modification_rejected(
                pending_pos,
                reason=(
                    "BROKER_DISCONNECTED"
                    if self.faults.broker_disconnected
                    else "BROKER_REJECTED_MODIFY"
                ),
                now=now,
                restore_state=prev_state,
            )
            self._managed[pos.position_id] = restored
            self._audit_log.append(rej_ev)
            return

        if (
            prop.action is ManagementAction.PARTIAL_CLOSE
            and self.faults.partial_close_fails
        ):
            restored, rej_ev = self._sm.on_modification_rejected(
                pending_pos,
                reason="PARTIAL_CLOSE_FAILED",
                now=now,
                restore_state=prev_state,
            )
            self._managed[pos.position_id] = restored
            self._audit_log.append(rej_ev)
            return

        if not bypass_delay and self.faults.delay_modify_steps > 0:
            self._delayed_mods.append((self.faults.delay_modify_steps, prop))
            return

        self._apply_to_broker(prop)
        # Confirm immediately from updated broker snapshot
        bp = self._broker_positions.get(pos.position_id)
        bview = broker_view_from_domain_position(bp, now) if bp is not None else None
        status = self._verifier.verify_position(
            pending_pos,
            bview,
            spec=spec,
            broker_connected=not self.faults.broker_disconnected,
            feed_stale=self.faults.feed_stale,
        )
        confirmed, conf_ev = self._sm.on_broker_snapshot(
            pending_pos, bview, status, now, tick_size=spec.tick_size
        )
        self._managed[pos.position_id] = confirmed
        self._audit_log.append(conf_ev)

    def _apply_to_broker(self, prop: ManagementProposal) -> None:
        bp = self._broker_positions.get(prop.position_id)
        if bp is None:
            return
        if (
            prop.action is ManagementAction.MOVE_STOP
            and prop.requested_stop is not None
        ):
            self._broker_positions[prop.position_id] = replace(
                bp, stop_price=prop.requested_stop
            )
        elif (
            prop.action is ManagementAction.MOVE_TARGET
            and prop.requested_target is not None
        ):
            self._broker_positions[prop.position_id] = replace(
                bp, target_price=prop.requested_target
            )
        elif prop.action is ManagementAction.PARTIAL_CLOSE and prop.close_lots:
            rem = round(bp.lots - prop.close_lots, 8)
            if rem <= 1e-9:
                del self._broker_positions[prop.position_id]
            else:
                self._broker_positions[prop.position_id] = replace(bp, lots=rem)
        elif prop.action is ManagementAction.CLOSE:
            del self._broker_positions[prop.position_id]

    def _check_intrabar_stop_or_target(self, bar: Bar) -> None:
        for pid, bp in list(self._broker_positions.items()):
            if bp.symbol != bar.symbol:
                continue
            if bp.side is Side.LONG:
                if (
                    bp.stop_price > 0
                    and (bar.open <= bp.stop_price or bar.low <= bp.stop_price)
                ) or (bp.target_price is not None and bar.high >= bp.target_price):
                    del self._broker_positions[pid]
            else:
                if (
                    bp.stop_price > 0
                    and (bar.open >= bp.stop_price or bar.high >= bp.stop_price)
                ) or (bp.target_price is not None and bar.low <= bp.target_price):
                    del self._broker_positions[pid]

    def _record_response(self, resp: EmergencyResponse) -> None:
        self._audit_log.extend(resp.audit_events)
        if resp.alert_severity and resp.alert_message:
            self._alerts.append((resp.alert_severity, resp.alert_message))
        if resp.halt_new_entries:
            self._entries_halted = True

    def _persist(self) -> None:
        if self._store is not None:
            self._store.save(self._managed)

"""Optional ApexPipeline trade-management coordinator (default OFF).

When `RuntimeConfig.trade_management_enabled` is False, this module is never
constructed and pipeline behaviour stays identical to the pre-wiring runtime.

When enabled in simulated/shadow mode, the coordinator:
- tracks each open position with `PositionStateMachine`
- verifies broker-side protection via `ProtectionVerifierAdapter`
- evaluates `TradeManagementPolicy` on protected positions
- routes every modification/flatten through the injected risk authority
  (`IndependentRiskAuthority` in the runtime pipeline) or, if none is
  injected, through `ModificationRiskGate`
- never unlocks live execution or bypasses the independent risk authority
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from apex.brokers import SymbolSpec
from apex.domain import Bar, Position, Side
from apex.domain.trade_management_modification import ModificationRiskEvaluator
from apex.strategies.indicators import atr
from apex.trade_management import (
    BrokerSpecView,
    EconomicCalendarAdapter,
    EconomicCalendarProvider,
    EmergencyProtectionController,
    ManagedPosition,
    ManagementAction,
    ManagementContext,
    ManagementProposal,
    MarketView,
    ModificationDecision,
    ModificationRiskGate,
    PolicyConfig,
    PositionMgmtState,
    PositionStateMachine,
    PositionStateStore,
    ProtectionStatus,
    ProtectionVerifierAdapter,
    QuoteView,
    TradeManagementAuditEvent,
    TradeManagementPolicy,
    broker_view_from_domain_position,
    build_policy_from_config,
)

__all__ = [
    "ApprovedManagementAction",
    "PipelineTradeManager",
    "TradeManagementCycleResult",
    "default_runtime_policy",
]


def default_runtime_policy(include_event_risk: bool = False) -> TradeManagementPolicy:
    """Conservative default policy used when trade management is explicitly enabled.

    Event-risk is omitted unless `include_event_risk` is True so unconfigured
    calendar sources keep the original initial-stop + breakeven behaviour.
    """
    rules: tuple[dict[str, object], ...] = (
        {"type": "initial_stop"},
        {"type": "breakeven", "activation_r": 1.0, "cost_buffered": True},
    )
    if include_event_risk:
        rules = (*rules, {"type": "event_risk"})
    return build_policy_from_config(
        PolicyConfig(
            policy_id="runtime-default",
            policy_version="1.0.0",
            rules=rules,
        )
    )


def broker_spec_from_symbol(spec: SymbolSpec) -> BrokerSpecView:
    """Adapt a broker `SymbolSpec` into a trade-management `BrokerSpecView`."""
    tick = spec.point_size if spec.point_size is not None else spec.instrument.pip_size
    if tick <= 0.0 or not math.isfinite(tick):
        tick = spec.instrument.pip_size
    digits = max(0, round(-math.log10(tick))) if tick > 0.0 else 5
    stops_level_price = float(spec.stops_level_points) * tick
    return BrokerSpecView(
        tick_size=tick,
        digits=digits,
        stops_level_price=stops_level_price,
        freeze_level_price=0.0,
        min_lot=spec.instrument.min_lot,
        lot_step=spec.instrument.lot_step,
    )


def quote_from_bar(bar: Bar, spec: SymbolSpec, now: datetime) -> QuoteView:
    """Build a causal bid/ask quote from the latest closed bar and typical spread."""
    spread = max(
        spec.typical_spread_pips * spec.instrument.pip_size,
        spec.instrument.pip_size,
    )
    half = spread / 2.0
    bid = bar.close - half
    ask = bar.close + half
    if ask < bid:
        ask = bid
    return QuoteView(bid=bid, ask=ask, ts=now)


@dataclass(frozen=True, slots=True)
class ApprovedManagementAction:
    """A modification or flatten that passed the signed modification risk gate."""

    proposal: ManagementProposal
    decision: ModificationDecision
    position_id: str
    symbol: str


@dataclass(frozen=True, slots=True)
class TradeManagementCycleResult:
    """Outcome of one trade-management pass over currently open positions."""

    approved_actions: tuple[ApprovedManagementAction, ...]
    halt_new_entries: bool
    halt_reason: str | None
    audit_events: tuple[TradeManagementAuditEvent, ...]
    protection_by_position: Mapping[str, str]


class PipelineTradeManager:
    """Coordinate policy, state, protection, and emergency handling."""

    def __init__(
        self,
        *,
        state_dir: Path,
        signing_key: bytes,
        policy: TradeManagementPolicy | None = None,
        calendar: EconomicCalendarProvider | None = None,
        modification_authority: ModificationRiskEvaluator | None = None,
    ) -> None:
        self._calendar = calendar
        if policy is not None:
            self._policy = policy
        elif isinstance(calendar, EconomicCalendarAdapter):
            self._policy = default_runtime_policy(include_event_risk=True)
        else:
            self._policy = default_runtime_policy()
        self._sm = PositionStateMachine()
        self._store = PositionStateStore(state_dir / "trade_management_state.json")
        self._verifier = ProtectionVerifierAdapter()
        self._emergency = EmergencyProtectionController(state_machine=self._sm)
        # Modification decisions come from the injected risk authority when
        # given; otherwise from a gate keyed with the pipeline signing key.
        self._risk_gate: ModificationRiskEvaluator = (
            modification_authority
            if modification_authority is not None
            else ModificationRiskGate(signing_key=signing_key)
        )
        self._managed: dict[str, ManagedPosition] = self._store.load()

    @property
    def managed_positions(self) -> dict[str, ManagedPosition]:
        """Return a copy of currently tracked managed positions."""
        return dict(self._managed)

    @property
    def policy_id(self) -> str:
        """Identifier of the active trade-management policy."""
        return self._policy.policy_id

    def persist(self) -> None:
        """Atomically persist managed-position state."""
        self._store.save(self._managed)

    def sync_from_oms(
        self,
        local_positions: Sequence[Position],
        *,
        now: datetime,
    ) -> tuple[TradeManagementAuditEvent, ...]:
        """Register newly opened OMS positions and drop locally closed ones."""
        events: list[TradeManagementAuditEvent] = []
        open_ids = {pos.position_id for pos in local_positions}
        for pid, managed in list(self._managed.items()):
            if pid not in open_ids and managed.state is not PositionMgmtState.CLOSED:
                closed, ev = self._sm.mark_closed(
                    managed, reason="OMS_POSITION_CLOSED", now=now
                )
                self._managed[pid] = closed
                events.append(ev)
        for pos in local_positions:
            if pos.position_id in self._managed:
                continue
            if not _can_manage(pos):
                continue
            created, ev = self._sm.create_initial(
                position_id=pos.position_id,
                strategy_id=pos.strategy_id,
                symbol=pos.symbol,
                side=pos.side,
                lots=pos.lots,
                entry_price=pos.entry_price,
                initial_stop=pos.stop_price,
                initial_target=pos.target_price,
                opened_at=pos.opened_at if pos.opened_at.tzinfo is not None else now,
            )
            self._managed[pos.position_id] = created
            events.append(ev)
        self.persist()
        return tuple(events)

    def evaluate(
        self,
        *,
        local_positions: Sequence[Position],
        broker_positions: Sequence[Position],
        bars_by_symbol: Mapping[str, Sequence[Bar]],
        specs_by_symbol: Mapping[str, SymbolSpec],
        now: datetime,
        halted: bool,
    ) -> TradeManagementCycleResult:
        """Verify protection, run emergency handling, then evaluate policy."""
        audit: list[TradeManagementAuditEvent] = []
        approved: list[ApprovedManagementAction] = []
        protection_by_position: dict[str, str] = {}
        halt_new_entries = False
        halt_reason: str | None = None

        broker_by_symbol = {pos.symbol.upper(): pos for pos in broker_positions}
        local_by_id = {pos.position_id: pos for pos in local_positions}

        default_spec = BrokerSpecView(tick_size=1e-5, digits=5)
        specs_view = {
            sym.upper(): broker_spec_from_symbol(spec)
            for sym, spec in specs_by_symbol.items()
        }

        for pid, managed in list(self._managed.items()):
            if managed.state is PositionMgmtState.CLOSED:
                continue
            local = local_by_id.get(pid)
            if local is None:
                continue
            spec_view = specs_view.get(managed.symbol.upper(), default_spec)
            broker_pos = broker_by_symbol.get(managed.symbol.upper())
            broker_view = (
                replace(
                    broker_view_from_domain_position(broker_pos, now),
                    position_id=pid,
                )
                if broker_pos is not None
                else None
            )
            status = self._verifier.verify_position(
                managed,
                broker_view,
                spec=spec_view,
            )
            protection_by_position[pid] = status.value
            symbol_spec = specs_by_symbol.get(managed.symbol.upper())
            tick = spec_view.tick_size
            response = self._emergency.handle_position_protection(
                managed,
                broker_view,
                status,
                now=now,
                tick_size=tick,
            )
            audit.extend(response.audit_events)
            if response.position is not None:
                self._managed[pid] = response.position
                managed = response.position
            if response.halt_new_entries:
                halt_new_entries = True
                halt_reason = response.alert_message or "trade_management_emergency"
            if response.proposal is not None and symbol_spec is not None:
                bars = bars_by_symbol.get(managed.symbol.upper(), ())
                if bars:
                    action = self._approve(
                        response.proposal,
                        managed,
                        quote_from_bar(bars[-1], symbol_spec, now),
                        spec_view,
                        now,
                        halted=halted or halt_new_entries,
                    )
                    if action is not None:
                        approved.append(action)

            if (
                status is ProtectionStatus.PROTECTED
                and managed.protection is ProtectionStatus.PROTECTED
                and symbol_spec is not None
            ):
                bars = tuple(bars_by_symbol.get(managed.symbol.upper(), ()))
                if not bars:
                    continue
                managed = self._sm.update_bar_extremes(managed, bars[-1])
                self._managed[pid] = managed
                ctx = ManagementContext(
                    position=managed,
                    market=MarketView(
                        closed_bars=bars,
                        atr=atr(bars, 14),
                    ),
                    quote=quote_from_bar(bars[-1], symbol_spec, now),
                    spec=spec_view,
                    now=now,
                    event_calendar=self._calendar,
                )
                for proposal in self._policy.evaluate(ctx):
                    action = self._approve(
                        proposal,
                        managed,
                        ctx.quote,
                        spec_view,
                        now,
                        halted=halted or halt_new_entries,
                    )
                    if action is not None:
                        approved.append(action)

        self.persist()
        return TradeManagementCycleResult(
            approved_actions=tuple(approved),
            halt_new_entries=halt_new_entries,
            halt_reason=halt_reason,
            audit_events=tuple(audit),
            protection_by_position=protection_by_position,
        )

    def confirm_applied(
        self,
        action: ApprovedManagementAction,
        broker_positions: Sequence[Position],
        *,
        now: datetime,
        spec: BrokerSpecView,
    ) -> TradeManagementAuditEvent | None:
        """Advance local state only after the simulated broker snapshot confirms."""
        managed = self._managed.get(action.position_id)
        if managed is None:
            return None
        pending, _ = self._sm.mark_modify_pending(managed, action.proposal, now)
        broker_pos = next(
            (
                pos
                for pos in broker_positions
                if pos.symbol.upper() == action.symbol.upper()
            ),
            None,
        )
        if action.proposal.action is ManagementAction.CLOSE or broker_pos is None:
            closed, close_ev = self._sm.mark_closed(
                pending, reason=action.proposal.reason_code, now=now
            )
            self._managed[action.position_id] = closed
            self.persist()
            return close_ev
        broker_view = replace(
            broker_view_from_domain_position(broker_pos, now),
            position_id=action.position_id,
        )
        status = self._verifier.verify_position(pending, broker_view, spec=spec)
        confirmed, conf_ev = self._sm.on_broker_snapshot(
            pending, broker_view, status, now, tick_size=spec.tick_size
        )
        self._managed[action.position_id] = confirmed
        self.persist()
        return conf_ev

    def _approve(
        self,
        proposal: ManagementProposal,
        position: ManagedPosition,
        quote: QuoteView,
        spec: BrokerSpecView,
        now: datetime,
        *,
        halted: bool,
    ) -> ApprovedManagementAction | None:
        decision = self._risk_gate.evaluate_modification(
            proposal,
            position,
            quote,
            spec,
            now,
            halted=halted,
        )
        if not decision.is_approved or not self._risk_gate.verify_signature(decision):
            return None
        return ApprovedManagementAction(
            proposal=proposal,
            decision=decision,
            position_id=position.position_id,
            symbol=position.symbol,
        )


def _can_manage(pos: Position) -> bool:
    """Return True when a domain position can enter the managed state machine."""
    if pos.lots <= 0.0 or pos.entry_price <= 0.0:
        return False
    if not math.isfinite(pos.stop_price) or pos.stop_price <= 0.0:
        return False
    if pos.side is Side.LONG and pos.stop_price >= pos.entry_price:
        return False
    return not (pos.side is Side.SHORT and pos.stop_price <= pos.entry_price)

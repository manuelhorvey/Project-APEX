"""End-to-end integration tests: Risk verification -> OMS -> SimBroker -> Reconciler."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from apex.domain import (
    Bar,
    OrderIntent,
    OrderStatus,
    OrderType,
    Position,
    RiskDecision,
    RiskVerdict,
    Side,
    Timeframe,
)
from apex.execution import (
    DefaultOrderManagementSystem,
    JsonOmsStateStore,
    RiskDecisionVerifier,
    verify_audit_chain,
)
from apex.observability import AlertDispatcher, AlertEvent
from apex.reconciliation import (
    AdapterBrokerSnapshotProvider,
    BrokerStateSnapshot,
    DefaultReconciler,
    ReconciliationAction,
    StaticBrokerSnapshotProvider,
)
from apex.risk import KillSwitchState
from apex.simulation import (
    InstrumentSimSpec,
    LocalSimulatedBrokerAdapter,
    PriceBasis,
    RealisticExecutionSimulator,
    SimulationConfig,
)

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
KEY = b"integration-risk-authority-key"


class _Hook:
    def __init__(self) -> None:
        self.events: list[AlertEvent] = []

    def send(self, event: AlertEvent) -> None:
        self.events.append(event)


class _KillSwitch:
    def __init__(self) -> None:
        self.halted = False
        self.reason = ""

    def status(self) -> KillSwitchState:
        return KillSwitchState(self.halted, self.reason, NOW)

    def halt_all(self, reason: str) -> KillSwitchState:
        self.halted = True
        self.reason = reason
        return self.status()

    def release(self, reason: str) -> KillSwitchState:
        self.halted = False
        self.reason = reason
        return KillSwitchState(False, reason, NOW)

    def suspend_strategy(self, strategy_id: str, reason: str) -> KillSwitchState:
        return KillSwitchState(self.halted, reason, NOW, frozenset({strategy_id}))

    def resume_strategy(self, strategy_id: str, reason: str) -> KillSwitchState:
        return KillSwitchState(self.halted, reason, NOW)


@pytest.mark.integration
def test_end_to_end_oms_sim_broker_persistence_and_reconciliation(
    tmp_path: Path,
) -> None:
    btc_spec = InstrumentSimSpec(
        symbol="BTCUSD",
        pip_size=0.1,
        point_size=0.01,
        contract_size=0.01,
        min_lot=0.01,
        lot_step=0.01,
        typical_spread=20.0,
        val_per_price_per_lot_usd=0.01,
        trades_7_days=True,
        price_basis=PriceBasis.BID,
    )
    sim = RealisticExecutionSimulator(
        SimulationConfig(seed=42, base_latency_ms=35.0),
        specs={"BTCUSD": btc_spec},
    )
    sim_broker = LocalSimulatedBrokerAdapter(sim, initial_equity_usd=500.0)
    sim_broker.set_market_bars(
        "BTCUSD",
        [
            Bar(
                symbol="BTCUSD",
                timeframe=Timeframe.H4,
                timestamp=NOW,
                open=95_000.0,
                high=95_400.0,
                low=94_800.0,
                close=95_200.0,
                volume=500.0,
                spread=15.0,
            )
        ],
    )

    verifier = RiskDecisionVerifier(KEY)
    store = JsonOmsStateStore(tmp_path / "oms.json")
    oms = DefaultOrderManagementSystem(
        sim_broker, verifier, store=store, clock=lambda: NOW
    )

    intent = OrderIntent(
        intent_id="int-e2e-1",
        strategy_id="T09_BTC_H4",
        symbol="BTCUSD",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.05,
        entry_price=95_000.0,
        stop_price=93_500.0,
        target_price=98_750.0,
        risk_usd=5.0,
        created_at=NOW,
    )
    decision = verifier.sign(
        intent,
        RiskDecision(
            decision_id="dec-e2e-1",
            intent_id=intent.intent_id,
            verdict=RiskVerdict.APPROVED,
            decided_at=NOW,
            approved_lots=0.05,
        ),
    )

    order = oms.submit_intent(intent, decision)
    assert order.status is OrderStatus.FILLED
    assert verify_audit_chain(oms.audit_events()) is True

    # Reload OMS from disk and reconcile against read-only snapshot of sim_broker
    reloaded_oms = DefaultOrderManagementSystem(
        sim_broker, verifier, store=store, clock=lambda: NOW
    )
    provider = AdapterBrokerSnapshotProvider(
        sim_broker,
        open_orders_fn=lambda: tuple(sim_broker.fetch_open_orders()),
        equity_fn=lambda: sim_broker.equity_usd,
        source="sim_broker",
        clock=lambda: NOW,
    )
    hook = _Hook()
    ks = _KillSwitch()
    reconciler = DefaultReconciler(
        alert_dispatcher=AlertDispatcher([hook]),
        kill_switch=ks,
        clock=lambda: NOW,
    )

    clean_outcome = reconciler.reconcile_oms_with_provider(
        reloaded_oms,
        provider,
        local_equity_usd=sim_broker.equity_usd,
    )
    assert clean_outcome.report.is_clean is True
    assert clean_outcome.action is ReconciliationAction.NONE
    assert ks.status().global_halted is False

    # Now inject a fabricated ghost position on the broker -> must HALT + alert!
    ghost_snapshot = BrokerStateSnapshot(
        captured_at=NOW,
        positions=(
            *sim_broker.fetch_open_positions(),
            Position("ghost-1", "", "XAUUSD", Side.LONG, 1.5, 3641.27, NOW, 3600.0),
        ),
        open_orders=(),
        equity_usd=sim_broker.equity_usd,
        balance_usd=sim_broker.equity_usd,
        source="fabricated_mismatch",
    )
    halt_outcome = reconciler.reconcile_oms_with_provider(
        reloaded_oms,
        StaticBrokerSnapshotProvider(ghost_snapshot),
        local_equity_usd=sim_broker.equity_usd,
    )
    assert halt_outcome.should_halt is True
    assert ks.status().global_halted is True
    assert "GHOST_BROKER_POSITION" in ks.reason
    assert len(hook.events) == 1

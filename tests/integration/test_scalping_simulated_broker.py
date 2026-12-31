"""Integration tests for ScalpingExecutionPipeline with OMS and Protection."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from apex.brokers import JsonBrokerProfileLoader
from apex.domain import (
    AssetClass,
    Bar,
    ExecutionInterlockError,
    Position,
    Side,
    Timeframe,
)
from apex.execution import DefaultOrderManagementSystem, RiskDecisionVerifier
from apex.portfolio import PortfolioState
from apex.reconciliation import DefaultReconciler, ReconciliationAction
from apex.risk import FileKillSwitch, IndependentRiskAuthority, generate_signing_key
from apex.scalping import (
    AdversarialReviewerAgent,
    CoordinatorConfig,
    ExecutionIntelligenceAgent,
    FinalApprovalCoordinator,
    MarketIntelligenceAgent,
    MarketSnapshot,
    PulseScanner,
    QuantitativeValidationAgent,
    RiskManagementAgent,
    ScalpingExecutionPipeline,
    ScalpingMode,
    StrategyEvidence,
    StrategyKillSwitch,
    StrategySpecialistAgent,
    charter_risk_limits,
)
from apex.simulation import LocalSimulatedBrokerAdapter
from apex.trade_management import (
    EmergencyAction,
    ManagedPosition,
    NullCalendarProvider,
    PositionMgmtState,
    ProtectionStatus,
)


def _bars(symbol: str = "EURUSD") -> tuple[Bar, ...]:
    t0 = datetime(2026, 12, 31, 6, 0, tzinfo=UTC)
    out: list[Bar] = []
    price = 1.0500
    # Realistic M15 EURUSD swings (~12 pip range) with a pullback before bar 29
    deltas = [
        0.0008,
        -0.0004,
        0.0009,
        -0.0005,
        0.0008,
        -0.0004,
        0.0009,
        -0.0005,
        0.0007,
        -0.0004,
        0.0008,
        -0.0005,
        0.0009,
        -0.0004,
        0.0007,
        -0.0005,
        0.0008,
        -0.0004,
        0.0009,
        -0.0005,
        0.0008,
        -0.0005,
        0.0007,
        -0.0004,
        0.0008,
        0.0006,
        -0.0006,
        -0.0006,
        -0.0004,
    ]
    for i in range(30):
        ts = t0 + timedelta(minutes=15 * i)
        o = price
        if i == 29:
            lo = o - 0.0008
            c = o + 0.0009
            h = c + 0.0001
        else:
            d = deltas[i]
            c = o + d
            h = max(o, c) + 0.0005
            lo = min(o, c) - 0.0005
        out.append(
            Bar(
                symbol=symbol,
                timeframe=Timeframe.M15,
                timestamp=ts,
                open=round(o, 5),
                high=round(h, 5),
                low=round(lo, 5),
                close=round(c, 5),
                volume=150.0,
                spread=0.00008,
            )
        )
        price = c
    return tuple(out)


def test_pipeline_observation_mode_never_submits_and_logs(tmp_path: Path) -> None:
    ks = FileKillSwitch(tmp_path / "ks.json")
    key = generate_signing_key()
    authority = IndependentRiskAuthority(
        limits=charter_risk_limits(),
        broker_profile=JsonBrokerProfileLoader().load("exness-standard"),
        kill_switch=ks,
        signing_key=key,
    )
    sim = LocalSimulatedBrokerAdapter(initial_equity_usd=500.0)
    oms = DefaultOrderManagementSystem(
        broker=sim,
        verifier=RiskDecisionVerifier(key),
    )
    scanner = PulseScanner()
    bars = _bars("EURUSD")
    snap = MarketSnapshot(
        symbol="EURUSD",
        asset_class=AssetClass.FX,
        timeframe=Timeframe.M15,
        timestamp=datetime(2026, 12, 31, 13, 30, tzinfo=UTC),
        bid=bars[-1].close - 0.00004,
        ask=bars[-1].close + 0.00004,
        point_size=0.00001,
        recent_avg_spread_points=8.0,
        bars=bars,
        expected_slippage_points=1.0,
    )
    scan = scanner.scan([snap])
    assert scan.opportunities
    ev_map = {
        (o.strategy_id, o.symbol): StrategyEvidence(
            strategy_id=o.strategy_id,
            symbol=o.symbol,
            trials_evaluated=5,
            oos_trades=50,
            oos_win_rate=0.45,
            oos_profit_factor=1.55,
            deflated_sharpe_ratio=0.97,
            net_expectancy_usd=1.10,
        )
        for o in scan.opportunities
    }
    sks = StrategyKillSwitch(risk_kill_switch=ks)
    coord = FinalApprovalCoordinator(
        market_agent=MarketIntelligenceAgent(),
        strategy_agent=StrategySpecialistAgent(),
        quant_agent=QuantitativeValidationAgent(ev_map),
        execution_agent=ExecutionIntelligenceAgent(
            calendar_provider=NullCalendarProvider(),
            require_calendar_provider=True,
        ),
        risk_agent=RiskManagementAgent(authority, strategy_kill_switch=sks),
        adversarial_agent=AdversarialReviewerAgent(),
        config=CoordinatorConfig(min_confidence_score=60.0),
    )
    audit_path = tmp_path / "scalping_audit.jsonl"
    pipeline = ScalpingExecutionPipeline(
        mode=ScalpingMode.OBSERVATION,
        scanner=scanner,
        coordinator=coord,
        strategy_kill_switch=sks,
        oms=oms,
        audit_log_path=audit_path,
    )
    try:
        pipeline.execution_interlock.assert_live_allowed()
        raise AssertionError("ExecutionInterlock should remain disabled")
    except ExecutionInterlockError:
        pass

    now = datetime(2026, 12, 31, 13, 30, tzinfo=UTC)
    outcome = pipeline.run_pulse(
        snapshots=[snap],
        portfolio_state=PortfolioState(
            timestamp=now, equity_usd=500.0, peak_equity_usd=500.0
        ),
        account_balance_usd=500.0,
        free_margin_usd=500.0,
        now=now,
    )
    assert outcome.mode is ScalpingMode.OBSERVATION
    assert len(outcome.submitted_orders) == 0
    assert audit_path.exists()
    assert len(audit_path.read_text(encoding="utf-8").splitlines()) >= 1


def test_pipeline_simulated_broker_oms_reconciler_and_sl0_protection(
    tmp_path: Path,
) -> None:
    ks = FileKillSwitch(tmp_path / "ks_sim.json")
    key = generate_signing_key()
    authority = IndependentRiskAuthority(
        limits=charter_risk_limits(),
        broker_profile=JsonBrokerProfileLoader().load("exness-standard"),
        kill_switch=ks,
        signing_key=key,
    )
    bars = _bars("EURUSD")
    sim = LocalSimulatedBrokerAdapter(initial_equity_usd=500.0)
    sim.set_market_bars("EURUSD", list(bars))
    oms = DefaultOrderManagementSystem(
        broker=sim,
        verifier=RiskDecisionVerifier(key),
    )
    reconciler = DefaultReconciler(kill_switch=ks)
    scanner = PulseScanner()
    now = datetime(2026, 12, 31, 13, 30, tzinfo=UTC)
    snap = MarketSnapshot(
        symbol="EURUSD",
        asset_class=AssetClass.FX,
        timeframe=Timeframe.M15,
        timestamp=now,
        bid=bars[-1].close - 0.00004,
        ask=bars[-1].close + 0.00004,
        point_size=0.00001,
        recent_avg_spread_points=8.0,
        bars=bars,
        expected_slippage_points=1.0,
    )
    scan = scanner.scan([snap])
    assert scan.opportunities
    ev_map = {
        (o.strategy_id, o.symbol): StrategyEvidence(
            strategy_id=o.strategy_id,
            symbol=o.symbol,
            trials_evaluated=5,
            oos_trades=50,
            oos_win_rate=0.45,
            oos_profit_factor=1.55,
            deflated_sharpe_ratio=0.97,
            net_expectancy_usd=1.10,
        )
        for o in scan.opportunities
    }
    sks = StrategyKillSwitch(risk_kill_switch=ks)
    coord = FinalApprovalCoordinator(
        market_agent=MarketIntelligenceAgent(),
        strategy_agent=StrategySpecialistAgent(),
        quant_agent=QuantitativeValidationAgent(ev_map),
        execution_agent=ExecutionIntelligenceAgent(
            calendar_provider=NullCalendarProvider(),
            require_calendar_provider=True,
        ),
        risk_agent=RiskManagementAgent(authority, strategy_kill_switch=sks),
        adversarial_agent=AdversarialReviewerAgent(),
        config=CoordinatorConfig(min_confidence_score=60.0),
    )
    pipeline = ScalpingExecutionPipeline(
        mode=ScalpingMode.SIMULATED,
        scanner=scanner,
        coordinator=coord,
        strategy_kill_switch=sks,
        oms=oms,
        reconciler=reconciler,
    )
    outcome = pipeline.run_pulse(
        snapshots=[snap],
        portfolio_state=PortfolioState(
            timestamp=now, equity_usd=500.0, peak_equity_usd=500.0
        ),
        account_balance_usd=500.0,
        free_margin_usd=500.0,
        now=now,
    )
    assert outcome.dashboard.approvals_count >= 1
    assert len(outcome.submitted_orders) >= 1

    # Record broker fills into OMS so local state reflects broker truth
    for order in outcome.submitted_orders:
        for fill in sim.fetch_fills(order.order_id):
            oms.record_fill(order.order_id, fill)

    # Reconcile local OMS positions vs simulated broker truth
    recon_out = pipeline.reconcile_with_broker(
        local_positions=list(oms.list_positions()),
        broker_positions=list(sim.fetch_open_positions()),
        local_orders=list(oms.list_open_orders()),
        broker_orders=list(sim.fetch_open_orders()),
        local_equity_usd=500.0,
        broker_equity_usd=sim.equity_usd,
        now=now,
    )
    assert recon_out.action is ReconciliationAction.NONE

    # Verify sl=0 gap detection & emergency policy (re-place -> flatten & halt)
    managed = ManagedPosition(
        position_id="sim-pos-1",
        strategy_id="SCALP_EMA_PULLBACK_M15",
        symbol="EURUSD",
        side=Side.LONG,
        initial_lots=0.01,
        confirmed_lots=0.01,
        entry_price=1.0575,
        initial_stop=1.0560,
        initial_target=1.0615,
        confirmed_stop=1.0560,
        confirmed_target=1.0615,
        best_extreme=1.0575,
        best_close=1.0575,
        mfe_r=0.0,
        mae_r=0.0,
        bars_held=1,
        partials_done=0,
        accrued_cost_price=0.00008,
        state=PositionMgmtState.OPEN_INITIAL,
        protection=ProtectionStatus.PROTECTED,
        opened_at=now,
    )
    unprotected_broker_pos = Position(
        position_id="sim-pos-1",
        symbol="EURUSD",
        side=Side.LONG,
        lots=0.01,
        entry_price=1.0575,
        stop_price=0.0,  # sl=0 unprotected gap!
        target_price=1.0615,
        opened_at=now,
        strategy_id="SCALP_EMA_PULLBACK_M15",
    )
    resp1 = pipeline.verify_order_and_protection(
        managed=managed,
        broker_position=unprotected_broker_pos,
        now=now,
    )
    assert resp1.action is EmergencyAction.REPLACE_STOP

    # After broker disconnect / timeout, emergency controller flattens and halts entries
    assert resp1.position is not None
    resp2 = pipeline.verify_order_and_protection(
        managed=resp1.position,
        broker_position=unprotected_broker_pos,
        now=now + timedelta(seconds=60),
        broker_connected=False,
    )
    assert resp2.action is EmergencyAction.FLATTEN_AND_HALT
    assert resp2.halt_new_entries is True

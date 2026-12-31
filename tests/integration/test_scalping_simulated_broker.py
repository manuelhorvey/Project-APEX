"""Integration tests for ScalpingExecutionPipeline with OMS and Protection."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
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
    PulseScanResult,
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
        # The scenario time is fixed at 2026-12-31 13:30 UTC; pin the OMS clock to it
        # so the 300 s decision-age check does not depend on the wall clock.
        clock=lambda: datetime(2026, 12, 31, 13, 30, tzinfo=UTC),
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


def _jpy_tight_bars(symbol: str = "USDJPY") -> tuple[Bar, ...]:
    """Build 30 M15 USDJPY bars with tight ~0.04 JPY ATR (feasible at $54.31 Pro)."""
    t0 = datetime(2026, 12, 31, 6, 0, tzinfo=UTC)
    out: list[Bar] = []
    price = 156.500
    deltas = [
        0.025,
        -0.012,
        0.028,
        -0.015,
        0.025,
        -0.012,
        0.028,
        -0.015,
        0.022,
        -0.012,
        0.025,
        -0.015,
        0.028,
        -0.012,
        0.022,
        -0.015,
        0.025,
        -0.012,
        0.028,
        -0.015,
        0.025,
        -0.015,
        0.022,
        -0.012,
        0.025,
        0.018,
        -0.018,
        -0.018,
        -0.012,
    ]
    for i in range(30):
        ts = t0 + timedelta(minutes=15 * i)
        o = price
        if i == 29:
            lo = o - 0.022
            c = o + 0.028
            h = c + 0.004
        else:
            d = deltas[i]
            c = o + d
            h = max(o, c) + 0.015
            lo = min(o, c) - 0.015
        out.append(
            Bar(
                symbol=symbol,
                timeframe=Timeframe.M15,
                timestamp=ts,
                open=round(o, 3),
                high=round(h, 3),
                low=round(lo, 3),
                close=round(c, 3),
                volume=150.0,
                spread=0.006,
            )
        )
        price = c
    return tuple(out)


def test_pipeline_54_31_pro_account_skips_min_lot_exceeds_risk_never_rounds_up(
    tmp_path: Path,
) -> None:
    """Regression test: $54.31 Exness Pro account must NEVER round up to 0.01 lots
    when min_lot risk exceeds 1% ($0.5431), both in scanner and in _build_intent."""
    from apex.scalping import (
        MIN_LOT_EXCEEDS_RISK,
        AccountType,
        SymbolSizingSpec,
    )

    equity_usd = 54.31
    now = datetime(2026, 12, 31, 13, 30, tzinfo=UTC)
    ks = FileKillSwitch(tmp_path / "ks_54.json")
    key = generate_signing_key()
    authority = IndependentRiskAuthority(
        limits=charter_risk_limits(),
        broker_profile=JsonBrokerProfileLoader().load("exness-standard"),
        kill_switch=ks,
        signing_key=key,
    )
    sim = LocalSimulatedBrokerAdapter(initial_equity_usd=equity_usd)
    oms = DefaultOrderManagementSystem(
        broker=sim,
        verifier=RiskDecisionVerifier(key),
    )
    scanner = PulseScanner()

    # EURUSD M15 stop ~0.0015 -> 0.01 lot risks ~$1.50 > $0.5431 (infeasible)
    eur_bars = _bars("EURUSD")
    eur_snap = MarketSnapshot(
        symbol="EURUSD",
        asset_class=AssetClass.FX,
        timeframe=Timeframe.M15,
        timestamp=now,
        bid=eur_bars[-1].close - 0.00004,
        ask=eur_bars[-1].close + 0.00004,
        point_size=0.00001,
        recent_avg_spread_points=8.0,
        bars=eur_bars,
        expected_slippage_points=1.0,
    )
    eur_spec = SymbolSizingSpec(
        symbol="EURUSD",
        contract_size=100_000.0,
        min_lot=0.01,
        lot_step=0.01,
        tick_size=0.00001,
        tick_value_usd=1.0,
        account_type=AccountType.PRO,
    )

    # Probe unfiltered opportunities so we can also test _build_intent directly
    raw_scan = scanner.scan([eur_snap])
    assert raw_scan.opportunities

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
        for o in raw_scan.opportunities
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
    audit_path = tmp_path / "audit_54.jsonl"
    pipeline = ScalpingExecutionPipeline(
        mode=ScalpingMode.SIMULATED,
        scanner=scanner,
        coordinator=coord,
        strategy_kill_switch=sks,
        oms=oms,
        sizing_specs={"EURUSD": eur_spec},
        account_type=AccountType.PRO,
        audit_log_path=audit_path,
    )

    # 1) Direct _build_intent check: MUST return (None, infeasible MIN_LOT_EXCEEDS_RISK)
    intent, sizing = pipeline._build_intent(
        raw_scan.opportunities[0],
        eur_snap,
        equity_usd,
        now,
        sizing_spec=eur_spec,
    )
    assert intent is None
    assert sizing.feasible is False
    assert sizing.lots == 0.0
    assert sizing.reason == MIN_LOT_EXCEEDS_RISK
    assert sizing.min_lot_risk_usd > equity_usd * 0.01

    # 2) Full run_pulse on $54.31 Pro: EURUSD filtered out (MIN_LOT_EXCEEDS_RISK)
    outcome = pipeline.run_pulse(
        snapshots=[eur_snap],
        portfolio_state=PortfolioState(
            timestamp=now, equity_usd=equity_usd, peak_equity_usd=equity_usd
        ),
        account_balance_usd=equity_usd,
        free_margin_usd=equity_usd,
        now=now,
    )
    assert outcome.dashboard.ineligible_symbols["EURUSD"] == (MIN_LOT_EXCEEDS_RISK,)
    assert outcome.opportunities_scanned == 0
    assert len(outcome.approval_records) == 0
    assert len(outcome.submitted_orders) == 0

    # 3) Even if a scanner bypasses pre-filtering and emits an opportunity,
    #    run_pulse MUST still skip via _build_intent and log SCALPING_SIZING_SKIPPED.
    class _UnfilteredScanner(PulseScanner):
        def scan(
            self,
            snapshots: Sequence[MarketSnapshot],
            *,
            equity_usd: float | None = None,
            sizing_specs: Mapping[str, SymbolSizingSpec] | None = None,
        ) -> PulseScanResult:
            _ = (equity_usd, sizing_specs)
            return super().scan(snapshots)

    pipeline_bypass = ScalpingExecutionPipeline(
        mode=ScalpingMode.SIMULATED,
        scanner=_UnfilteredScanner(),
        coordinator=coord,
        strategy_kill_switch=sks,
        oms=oms,
        sizing_specs={"EURUSD": eur_spec},
        account_type=AccountType.PRO,
        audit_log_path=audit_path,
    )
    outcome_bypass = pipeline_bypass.run_pulse(
        snapshots=[eur_snap],
        portfolio_state=PortfolioState(
            timestamp=now, equity_usd=equity_usd, peak_equity_usd=equity_usd
        ),
        account_balance_usd=equity_usd,
        free_margin_usd=equity_usd,
        now=now,
    )
    assert outcome_bypass.opportunities_scanned >= 1
    assert len(outcome_bypass.approval_records) == 0
    assert len(outcome_bypass.submitted_orders) == 0
    assert outcome_bypass.dashboard.rejections_by_reason[MIN_LOT_EXCEEDS_RISK] >= 1
    audit_text = audit_path.read_text(encoding="utf-8")
    assert "SCALPING_SIZING_SKIPPED" in audit_text
    assert MIN_LOT_EXCEEDS_RISK in audit_text


def test_pipeline_54_31_pro_account_sizes_feasible_usdjpy_within_1pct_budget(
    tmp_path: Path,
) -> None:
    """On $54.31 Exness Pro, a tight-stop USDJPY setup (min_lot risk <= $0.5431)
    is sized strictly via size_position_from_equity with exact risk_usd <= 1%."""
    from apex.scalping import AccountType, SymbolSizingSpec

    equity_usd = 54.31
    now = datetime(2026, 12, 31, 13, 30, tzinfo=UTC)
    jpy_bars = _jpy_tight_bars("USDJPY")
    jpy_snap = MarketSnapshot(
        symbol="USDJPY",
        asset_class=AssetClass.FX,
        timeframe=Timeframe.M15,
        timestamp=now,
        bid=jpy_bars[-1].close - 0.003,
        ask=jpy_bars[-1].close + 0.003,
        point_size=0.001,
        pip_size=0.01,
        recent_avg_spread_points=6.0,
        bars=jpy_bars,
        quote_to_usd=1.0 / jpy_bars[-1].close,
        expected_slippage_points=1.0,
    )
    jpy_spec = SymbolSizingSpec(
        symbol="USDJPY",
        contract_size=100_000.0,
        min_lot=0.01,
        lot_step=0.01,
        tick_size=0.001,
        tick_value_usd=round(0.001 * 100_000.0 / jpy_bars[-1].close, 6),
        account_type=AccountType.PRO,
    )

    scanner = PulseScanner()
    scan = scanner.scan(
        [jpy_snap], equity_usd=equity_usd, sizing_specs={"USDJPY": jpy_spec}
    )
    assert "USDJPY" in scan.eligible_symbols
    assert scan.opportunities

    ks = FileKillSwitch(tmp_path / "ks_jpy.json")
    key = generate_signing_key()
    authority = IndependentRiskAuthority(
        limits=charter_risk_limits(),
        broker_profile=JsonBrokerProfileLoader().load("exness-standard"),
        kill_switch=ks,
        signing_key=key,
    )
    sim = LocalSimulatedBrokerAdapter(initial_equity_usd=equity_usd)
    sim.set_market_bars("USDJPY", list(jpy_bars))
    oms = DefaultOrderManagementSystem(
        broker=sim,
        verifier=RiskDecisionVerifier(key),
    )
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
        sizing_specs={"USDJPY": jpy_spec},
        account_type=AccountType.PRO,
    )
    intent, sizing = pipeline._build_intent(
        scan.opportunities[0],
        jpy_snap,
        equity_usd,
        now,
        sizing_spec=jpy_spec,
    )
    assert intent is not None
    assert sizing.feasible is True
    assert intent.lots == 0.01
    assert 0.0 < intent.risk_usd <= equity_usd * 0.01
    assert intent.risk_usd == sizing.risk_usd

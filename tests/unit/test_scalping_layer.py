"""Unit tests for the autonomous multi-agent scalping layer (ADR-0009)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from apex.brokers import JsonBrokerProfileLoader
from apex.domain import AssetClass, Bar, Position, RiskVerdict, Side, Timeframe
from apex.portfolio import PortfolioState
from apex.risk import FileKillSwitch, IndependentRiskAuthority, generate_signing_key
from apex.scalping import (
    AdversarialReviewerAgent,
    AgentCorrelationTracker,
    AgentRole,
    AgentVerdict,
    CircuitBreakerMonitor,
    CoordinatorConfig,
    ExecutionIntelligenceAgent,
    FinalApprovalCoordinator,
    MarketIntelligenceAgent,
    MarketSnapshot,
    PulseScanner,
    QuantitativeValidationAgent,
    RiskManagementAgent,
    ScalpingScannerConfig,
    StrategyEvidence,
    StrategyKillSwitch,
    StrategyKillSwitchConfig,
    StrategySpecialistAgent,
    build_reduce_only_close_intent,
    charter_risk_limits,
    compute_cost_adjusted_expectancy,
)
from apex.trade_management import NullCalendarProvider


def _make_trend_bars(
    symbol: str = "EURUSD",
    *,
    count: int = 30,
    start_price: float = 1.0500,
    step: float = 0.0004,
    start_time: datetime | None = None,
) -> tuple[Bar, ...]:
    t0 = start_time or datetime(2026, 12, 31, 8, 0, tzinfo=UTC)
    bars: list[Bar] = []
    price = start_price
    for i in range(count):
        ts = t0 + timedelta(minutes=15 * i)
        o = price
        # Make the last bar a clean bullish momentum breakout bar
        if i == count - 1:
            c = o + step * 3.5
            h = c + step * 0.2
            lo = o - step * 0.2
        else:
            c = o + step
            h = c + step * 0.6
            lo = o - step * 0.4
        bars.append(
            Bar(
                symbol=symbol,
                timeframe=Timeframe.M15,
                timestamp=ts,
                open=round(o, 5),
                high=round(h, 5),
                low=round(lo, 5),
                close=round(c, 5),
                volume=100.0,
                spread=0.00008,
            )
        )
        price = c
    return tuple(bars)


def _make_snapshot(
    symbol: str = "EURUSD",
    *,
    bars: tuple[Bar, ...] | None = None,
    bid: float | None = None,
    ask: float | None = None,
    feed_age_seconds: float = 1.0,
    latency_ms: float = 20.0,
    news_blackout: bool = False,
    ts: datetime | None = None,
) -> MarketSnapshot:
    use_bars = bars if bars is not None else _make_trend_bars(symbol)
    last_close = use_bars[-1].close
    b = bid if bid is not None else round(last_close - 0.00004, 5)
    a = ask if ask is not None else round(last_close + 0.00004, 5)
    return MarketSnapshot(
        symbol=symbol,
        asset_class=AssetClass.FX,
        timeframe=Timeframe.M15,
        timestamp=ts or datetime(2026, 12, 31, 10, 0, tzinfo=UTC),
        bid=b,
        ask=a,
        point_size=0.00001,
        recent_avg_spread_points=8.0,
        bars=use_bars,
        contract_size=100_000.0,
        pip_size=0.0001,
        commission_per_lot_usd=0.0,
        expected_slippage_points=1.0,
        quote_to_usd=1.0,
        feed_age_seconds=feed_age_seconds,
        latency_ms=latency_ms,
        news_blackout=news_blackout,
    )


def test_cost_adjusted_expectancy_positive_and_negative() -> None:
    pos = compute_cost_adjusted_expectancy(
        stop_distance=0.0010,
        target_distance=0.0030,
        spread_price=0.00008,
        point_size=0.00001,
        contract_size=100_000.0,
        lots=0.01,
        expected_slippage_points=1.0,
        win_prob_estimate=0.40,
    )
    assert pos.is_positive
    assert pos.net_rr >= 2.5
    assert pos.expected_value_usd > 0.0
    assert pos.total_cost_usd > 0.0

    # Wide spread erodes expectancy
    wide = compute_cost_adjusted_expectancy(
        stop_distance=0.0010,
        target_distance=0.0026,
        spread_price=0.0009,
        point_size=0.00001,
        contract_size=100_000.0,
        lots=0.01,
        expected_slippage_points=5.0,
        win_prob_estimate=0.35,
    )
    assert not wide.is_positive
    assert wide.net_rr < 2.5

    # Invalid inputs fail closed
    bad = compute_cost_adjusted_expectancy(
        stop_distance=0.0,
        target_distance=0.0030,
        spread_price=0.00008,
        point_size=0.00001,
        contract_size=100_000.0,
        lots=0.01,
    )
    assert not bad.is_positive


def test_pulse_scanner_eligibility_and_ranking() -> None:
    scanner = PulseScanner(ScalpingScannerConfig())
    good = _make_snapshot("EURUSD")
    stale = _make_snapshot("GBPUSD", feed_age_seconds=90.0)
    rollover = _make_snapshot(
        "USDJPY",
        ts=datetime(2026, 12, 31, 22, 15, tzinfo=UTC),
    )
    wide_spread = _make_snapshot(
        "AUDUSD",
        bid=1.06000,
        ask=1.06050,  # 50 points vs avg 8 points -> SPREAD_EXPANSION
    )
    res = scanner.scan([good, stale, rollover, wide_spread])
    assert "EURUSD" in res.eligible_symbols
    assert "STALE_FEED" in res.ineligible_symbols["GBPUSD"]
    assert "ROLLOVER_BLACKOUT" in res.ineligible_symbols["USDJPY"]
    assert "SPREAD_EXPANSION" in res.ineligible_symbols["AUDUSD"]
    assert len(res.opportunities) >= 1
    assert all(
        res.opportunities[i].rank_score >= res.opportunities[i + 1].rank_score
        for i in range(len(res.opportunities) - 1)
    )


def test_charter_risk_limits_and_reduce_only_close() -> None:
    limits = charter_risk_limits()
    assert limits.max_risk_per_trade_pct == 1.0
    assert limits.max_aggregate_risk_pct == 2.0
    assert limits.daily_drawdown_halt_pct == 2.5
    assert limits.rolling_5d_drawdown_halt_pct == 4.0
    assert limits.rolling_20d_drawdown_halt_pct == 6.0
    assert limits.rolling_drawdown_action == "hard"
    assert limits.min_reward_to_risk == 2.5
    assert limits.max_concurrent_positions == 4
    assert limits.require_target_for_rr is True

    pos = Position(
        position_id="pos-1",
        symbol="EURUSD",
        side=Side.LONG,
        lots=0.05,
        entry_price=1.0550,
        stop_price=1.0520,
        target_price=1.0625,
        opened_at=datetime(2026, 12, 31, 9, 0, tzinfo=UTC),
        strategy_id="SCALP_MOMENTUM_SCALP_M15",
    )
    close_intent = build_reduce_only_close_intent(
        pos,
        close_price=1.0570,
        now=datetime(2026, 12, 31, 10, 0, tzinfo=UTC),
    )
    assert close_intent.side is Side.SHORT
    assert close_intent.lots == 0.05
    assert close_intent.correlation_id == "reduce_only:pos-1"


def test_multi_agent_independence_and_veto_separation(tmp_path: object) -> None:
    from pathlib import Path

    ks = FileKillSwitch(Path(str(tmp_path)) / "ks.json")
    authority = IndependentRiskAuthority(
        limits=charter_risk_limits(),
        broker_profile=JsonBrokerProfileLoader().load("exness-standard"),
        kill_switch=ks,
        signing_key=generate_signing_key(),
    )
    scanner = PulseScanner()
    snap = _make_snapshot("EURUSD")
    scan = scanner.scan([snap])
    assert scan.opportunities
    opp = scan.opportunities[0]

    # Case 1: No OOS evidence -> Quant agent MUST veto even if other agents approve
    coord_no_edge = FinalApprovalCoordinator(
        market_agent=MarketIntelligenceAgent(),
        strategy_agent=StrategySpecialistAgent(),
        quant_agent=QuantitativeValidationAgent({}),
        execution_agent=ExecutionIntelligenceAgent(
            calendar_provider=NullCalendarProvider(),
            require_calendar_provider=True,
        ),
        risk_agent=RiskManagementAgent(authority),
        adversarial_agent=AdversarialReviewerAgent(),
        config=CoordinatorConfig(min_confidence_score=60.0),
    )
    now = datetime(2026, 12, 31, 10, 0, tzinfo=UTC)
    from apex.domain import OrderIntent, OrderType

    intent = OrderIntent(
        intent_id="sint-test-1",
        strategy_id=opp.strategy_id,
        symbol=opp.symbol,
        side=opp.side,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=opp.entry_price,
        stop_price=opp.stop_loss,
        target_price=opp.take_profit,
        risk_usd=5.0,
        created_at=now,
    )
    portfolio = PortfolioState(
        timestamp=now,
        equity_usd=500.0,
        peak_equity_usd=500.0,
    )
    rec = coord_no_edge.evaluate(opp, snap, intent, portfolio, now)
    assert not rec.approved
    assert rec.has_mandatory_veto
    assert any("QUANT_NO_OOS_EVIDENCE" in v for v in rec.mandatory_vetoes)

    # Verify zero feature overlap across all 6 independent assessors
    corr = coord_no_edge.correlation_tracker.report()
    assert corr.observations == 1
    assert len(corr.feature_overlap_pairs) == 0

    # Case 2: Proven OOS evidence + halted kill switch -> Risk veto wins
    ev = StrategyEvidence(
        strategy_id=opp.strategy_id,
        symbol="EURUSD",
        trials_evaluated=10,
        oos_trades=60,
        oos_win_rate=0.45,
        oos_profit_factor=1.6,
        deflated_sharpe_ratio=0.97,
        net_expectancy_usd=1.25,
    )
    ks.halt_all(reason="TEST_HALT", actor="pytest")
    coord_halted = FinalApprovalCoordinator(
        market_agent=MarketIntelligenceAgent(),
        strategy_agent=StrategySpecialistAgent(),
        quant_agent=QuantitativeValidationAgent({(opp.strategy_id, "EURUSD"): ev}),
        execution_agent=ExecutionIntelligenceAgent(
            calendar_provider=NullCalendarProvider(),
            require_calendar_provider=True,
        ),
        risk_agent=RiskManagementAgent(authority),
        adversarial_agent=AdversarialReviewerAgent(),
        config=CoordinatorConfig(min_confidence_score=50.0),
    )
    rec_halted = coord_halted.evaluate(opp, snap, intent, portfolio, now)
    assert not rec_halted.approved
    assert rec_halted.risk_decision is not None
    assert rec_halted.risk_decision.verdict is RiskVerdict.HALTED
    assert any("RISK_AUTHORITY" in v for v in rec_halted.mandatory_vetoes)


def test_opposite_position_guard_and_calendar_requirement(tmp_path: object) -> None:
    from pathlib import Path

    ks = FileKillSwitch(Path(str(tmp_path)) / "ks2.json")
    authority = IndependentRiskAuthority(
        limits=charter_risk_limits(),
        broker_profile=JsonBrokerProfileLoader().load("exness-standard"),
        kill_switch=ks,
        signing_key=generate_signing_key(),
    )
    scanner = PulseScanner()
    snap = _make_snapshot("EURUSD")
    opp = scanner.scan([snap]).opportunities[0]
    now = datetime(2026, 12, 31, 10, 0, tzinfo=UTC)

    # Unconfigured calendar -> ExecutionIntelligenceAgent vetoes
    exec_agent = ExecutionIntelligenceAgent(
        calendar_provider=None,
        require_calendar_provider=True,
    )
    exec_res = exec_agent.assess(opp, snap, now)
    assert exec_res.verdict is AgentVerdict.REJECT
    assert "EXEC_CALENDAR_SNAPSHOT_UNCONFIGURED" in exec_res.reasons

    # Opposite open position -> RiskManagementAgent vetoes entry (PR #38 guard)
    opp_side = Side.SHORT if opp.side is Side.LONG else Side.LONG
    open_pos = Position(
        position_id="pos-opp",
        symbol="EURUSD",
        side=opp_side,
        lots=0.02,
        entry_price=1.0550,
        stop_price=1.0600,
        target_price=1.0450,
        opened_at=now - timedelta(hours=1),
        strategy_id="OTHER",
    )
    from apex.domain import OrderIntent, OrderType

    intent = OrderIntent(
        intent_id="sint-opp",
        strategy_id=opp.strategy_id,
        symbol=opp.symbol,
        side=opp.side,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=opp.entry_price,
        stop_price=opp.stop_loss,
        target_price=opp.take_profit,
        risk_usd=5.0,
        created_at=now,
    )
    portfolio = PortfolioState(
        timestamp=now,
        equity_usd=500.0,
        peak_equity_usd=500.0,
        open_positions=(open_pos,),
    )
    risk_agent = RiskManagementAgent(authority)
    r_assess, r_dec = risk_agent.assess(opp, intent, portfolio, now)
    assert r_assess.verdict is AgentVerdict.REJECT
    assert r_dec is None
    assert "RISK_OPPOSITE_POSITION_EXPLICIT_CLOSE_REQUIRED" in r_assess.reasons


def test_strategy_kill_switch_and_circuit_breakers(tmp_path: object) -> None:
    from pathlib import Path

    ks = FileKillSwitch(Path(str(tmp_path)) / "ks3.json")
    sks = StrategyKillSwitch(
        StrategyKillSwitchConfig(max_consecutive_losses=3),
        risk_kill_switch=ks,
    )
    sid = "SCALP_MOMENTUM_SCALP_M15"
    sks.record_trade(sid, -2.0)
    sks.record_trade(sid, -2.0)
    assert not sks.is_suspended(sid)
    health = sks.record_trade(sid, -2.0)
    assert health.suspended
    assert "CONSECUTIVE_LOSSES_LIMIT" in health.suspension_reason
    assert sid in ks.status().suspended_strategies

    cb = CircuitBreakerMonitor()
    status = cb.evaluate(
        mt5_connected=False,
        feed_stale=True,
        spread_abnormal=False,
        latency_excessive=False,
        reconciliation_discrepancy=True,
        position_sizing_unverified=False,
        protective_stops_unconfirmed=True,
        daily_risk_limit_reached=False,
        abnormal_drawdown=False,
        agent_infrastructure_healthy=True,
    )
    assert status.active
    assert "CB_MT5_DISCONNECTED" in status.reasons
    assert "CB_STALE_FEED" in status.reasons
    assert "CB_RECONCILIATION_DISCREPANCY" in status.reasons
    assert "CB_PROTECTIVE_STOP_UNCONFIRMED" in status.reasons


def test_correlation_tracker_detects_overlap() -> None:
    from apex.scalping.types import AgentAssessment

    now = datetime(2026, 12, 31, 10, 0, tzinfo=UTC)
    tracker = AgentCorrelationTracker()
    a1 = AgentAssessment(
        agent_role=AgentRole.MARKET_INTELLIGENCE,
        verdict=AgentVerdict.APPROVE,
        score=15.0,
        max_score=20.0,
        feature_inputs=("shared_feat",),
        mandatory_veto=False,
        reasons=("OK",),
        evaluated_at=now,
    )
    a2 = AgentAssessment(
        agent_role=AgentRole.STRATEGY_SPECIALIST,
        verdict=AgentVerdict.APPROVE,
        score=15.0,
        max_score=20.0,
        feature_inputs=("shared_feat",),
        mandatory_veto=False,
        reasons=("OK",),
        evaluated_at=now,
    )
    tracker.record([a1, a2])
    rep = tracker.report()
    assert rep.independence_warning is True
    assert len(rep.feature_overlap_pairs) == 1


def test_multi_horizon_equal_weight_and_shadow_challenger() -> None:
    from apex.scalping import (
        AdaptiveHorizonChallenger,
        EqualWeightHorizonAllocator,
        HorizonBudgetConfig,
        TradingHorizon,
    )

    eq = EqualWeightHorizonAllocator().allocate()
    assert not eq.is_shadow_only
    assert abs(sum(eq.weights.values()) - 1.0) < 1e-4
    assert eq.weights[TradingHorizon.SCALPING] == eq.weights[TradingHorizon.SWING]

    challenger = AdaptiveHorizonChallenger().allocate(
        regime_by_horizon={
            TradingHorizon.SWING: "TREND_UP",
            TradingHorizon.INTRADAY: "RANGE",
            TradingHorizon.SCALPING: "VOLATILE_EXPANSION",
        }
    )
    assert challenger.is_shadow_only is True
    assert abs(sum(challenger.weights.values()) - 1.0) < 1e-4

    budget = HorizonBudgetConfig()
    assert budget.total_max_concurrent_positions == 4
    assert budget.total_max_aggregate_risk_pct == 2.0
    assert budget.budget_for(TradingHorizon.SCALPING) == 1.0


def test_short_detectors_and_edge_cases(tmp_path: object) -> None:
    from pathlib import Path

    scanner = PulseScanner()
    now = datetime(2026, 12, 31, 10, 0, tzinfo=UTC)
    # Insufficient bars
    short_snap = _make_snapshot("EURUSD", bars=_make_trend_bars("EURUSD", count=5))
    assert "INSUFFICIENT_BARS" in scanner.evaluate_eligibility(short_snap).reasons

    # Downtrend bars triggering SHORT momentum & EMA pullback
    t0 = datetime(2026, 12, 31, 5, 0, tzinfo=UTC)
    down_bars: list[Bar] = []
    px = 1.1000
    for i in range(30):
        ts = t0 + timedelta(minutes=15 * i)
        o = px
        if i == 29:
            h = o + 0.0004
            c = o - 0.0009
            lo = c - 0.0001
        else:
            d = -0.0003 if i % 3 != 2 else 0.00015
            c = o + d
            h = max(o, c) + 0.00015
            lo = min(o, c) - 0.00015
        down_bars.append(
            Bar(
                symbol="EURUSD",
                timeframe=Timeframe.M15,
                timestamp=ts,
                open=round(o, 5),
                high=round(h, 5),
                low=round(lo, 5),
                close=round(c, 5),
                volume=100.0,
                spread=0.00008,
            )
        )
        px = c
    down_snap = _make_snapshot("EURUSD", bars=tuple(down_bars))
    down_res = scanner.scan([down_snap])
    assert down_res.regimes_by_symbol["EURUSD"] == "TREND_DOWN"
    assert any(o.side is Side.SHORT for o in down_res.opportunities)

    # Assess SHORT opportunity with all agents (including failing Quant evidence)
    opp = down_res.opportunities[0]
    mi = MarketIntelligenceAgent().assess(opp, down_snap, now)
    assert mi.verdict is AgentVerdict.APPROVE
    ss = StrategySpecialistAgent().assess(opp, down_snap, now)
    assert ss.verdict is AgentVerdict.APPROVE
    bad_ev = StrategyEvidence(
        strategy_id=opp.strategy_id,
        symbol="EURUSD",
        trials_evaluated=100,
        oos_trades=10,
        oos_win_rate=0.30,
        oos_profit_factor=0.8,
        deflated_sharpe_ratio=0.20,
        net_expectancy_usd=-0.50,
    )
    qv = QuantitativeValidationAgent({(opp.strategy_id, "EURUSD"): bad_ev}).assess(
        opp, now
    )
    assert qv.verdict is AgentVerdict.REJECT
    assert "QUANT_DSR_BELOW_THRESHOLD" in qv.reasons

    # Adversarial reviewer checks SHORT path
    adv = AdversarialReviewerAgent().assess(opp, down_snap, now)
    assert adv.agent_role is AgentRole.ADVERSARIAL_REVIEWER

    # Execution agent rejects stale, high latency, news blackout, and rollover
    bad_snap = _make_snapshot(
        "EURUSD",
        bars=tuple(down_bars),
        feed_age_seconds=120.0,
        latency_ms=900.0,
        news_blackout=True,
    )
    ea = ExecutionIntelligenceAgent(
        calendar_provider=NullCalendarProvider(),
        require_calendar_provider=True,
    ).assess(opp, bad_snap, datetime(2026, 12, 31, 22, 0, tzinfo=UTC))
    assert ea.verdict is AgentVerdict.REJECT
    assert "EXEC_STALE_MARKET_DATA" in ea.reasons
    assert "EXEC_ROLLOVER_BLACKOUT" in ea.reasons

    # StrategyKillSwitch drawdown & rolling negative expectancy branches
    ks = FileKillSwitch(Path(str(tmp_path)) / "ks_dd.json")
    sks = StrategyKillSwitch(
        StrategyKillSwitchConfig(
            max_consecutive_losses=10,
            min_trades_for_expectancy_check=4,
            max_strategy_drawdown_usd=10.0,
        ),
        risk_kill_switch=ks,
    )
    sks.record_trade("S_DD", 5.0)
    h_dd = sks.record_trade("S_DD", -12.0)
    assert h_dd.suspended
    assert "STRATEGY_DRAWDOWN_LIMIT" in h_dd.suspension_reason

    sks2 = StrategyKillSwitch(
        StrategyKillSwitchConfig(
            max_consecutive_losses=10,
            min_trades_for_expectancy_check=4,
            max_strategy_drawdown_usd=100.0,
        )
    )
    for pnl in (-1.0, 0.5, -1.0, -0.5):
        h_exp = sks2.record_trade("S_EXP", pnl)
    assert h_exp.suspended
    assert "NEGATIVE_ROLLING_EXPECTANCY" in h_exp.suspension_reason

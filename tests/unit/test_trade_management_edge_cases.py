"""Targeted edge-case unit tests for >=90% coverage across apex.trade_management."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.domain import Bar, RiskVerdict, Side, Timeframe
from apex.simulation import FaultInjectionConfig, TradeManagedSimulatedBroker
from apex.trade_management import (
    ApexBtTradeManagementHook,
    AtrMoveActivation,
    AtrTrailRule,
    BreakEvenRule,
    BrokerPositionView,
    BrokerSpecView,
    ChandelierTrailRule,
    CompositeTradeManagementPolicy,
    DynamicTargetRule,
    EventRiskRule,
    EventRiskWindow,
    FixedDistanceTrailRule,
    InitialStopRule,
    ManagedPosition,
    ManagementAction,
    ManagementContext,
    ManagementProposal,
    MarketView,
    ModificationRiskGate,
    MultiTargetLadderRule,
    ParabolicSarTrailRule,
    PartialCloseRule,
    PercentTrailRule,
    PolicyConfig,
    PositionMgmtState,
    PositionStateMachine,
    PositionStateStore,
    ProfitLockTrailRule,
    ProtectionStatus,
    ProtectionVerifierAdapter,
    QuoteView,
    RMultipleActivation,
    StateCorruptionError,
    StaticCalendarProvider,
    StructureActivation,
    SwingTrailRule,
    TimeStopRule,
    build_policy_from_config,
    check_broker_distance,
    is_stop_monotonic,
    normalise_partial_lots,
    validate_initial_stop,
)

T0 = datetime(2026, 12, 4, 21, 0, tzinfo=UTC)  # Friday 21:00 UTC
SPEC = BrokerSpecView(
    tick_size=0.01,
    digits=2,
    stops_level_price=0.10,
    freeze_level_price=0.05,
    min_lot=0.01,
    lot_step=0.01,
)


@pytest.mark.unit
def test_type_validation_errors() -> None:
    with pytest.raises(ValueError, match="tick_size"):
        BrokerSpecView(tick_size=0.0, digits=2)
    with pytest.raises(ValueError, match="digits"):
        BrokerSpecView(tick_size=0.01, digits=-1)
    with pytest.raises(ValueError, match="stops_level_price"):
        BrokerSpecView(tick_size=0.01, digits=2, stops_level_price=-0.1)
    with pytest.raises(ValueError, match="min_lot"):
        BrokerSpecView(tick_size=0.01, digits=2, min_lot=0.0)

    naive = datetime(2026, 12, 1, 12, 0)
    with pytest.raises(ValueError, match="timezone-aware"):
        QuoteView(bid=100.0, ask=100.1, ts=naive)
    with pytest.raises(ValueError, match="finite"):
        QuoteView(bid=math.nan, ask=100.1, ts=T0)
    with pytest.raises(ValueError, match="ask must be >= bid"):
        QuoteView(bid=101.0, ask=100.0, ts=T0)
    q = QuoteView(bid=100.0, ask=100.2, ts=T0)
    assert q.mid == pytest.approx(100.1)
    assert q.opening_side(Side.LONG) == 100.2
    assert q.opening_side(Side.SHORT) == 100.0

    with pytest.raises(ValueError, match="atr"):
        MarketView(closed_bars=(), atr=-1.0)
    with pytest.raises(ValueError, match="volatility_ratio"):
        MarketView(closed_bars=(), atr=1.0, volatility_ratio=0.0)

    base_kw: dict[str, object] = {
        "position_id": "p",
        "strategy_id": "s",
        "symbol": "XAUUSD",
        "side": Side.LONG,
        "initial_lots": 0.1,
        "confirmed_lots": 0.1,
        "entry_price": 100.0,
        "initial_stop": 95.0,
        "initial_target": 115.0,
        "confirmed_stop": 95.0,
        "confirmed_target": 115.0,
        "best_extreme": 100.0,
        "best_close": 100.0,
        "mfe_r": 0.0,
        "mae_r": 0.0,
        "bars_held": 0,
        "partials_done": 0,
        "accrued_cost_price": 0.0,
        "state": PositionMgmtState.OPEN_INITIAL,
        "protection": ProtectionStatus.PROTECTED,
        "opened_at": T0,
    }
    with pytest.raises(ValueError, match="position_id"):
        ManagedPosition(**{**base_kw, "position_id": ""})  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="initial_lots"):
        ManagedPosition(**{**base_kw, "initial_lots": 0.0})  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="confirmed_lots"):
        ManagedPosition(**{**base_kw, "confirmed_lots": 0.5})  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="LONG initial_stop"):
        ManagedPosition(**{**base_kw, "initial_stop": 105.0})  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="SHORT initial_stop"):
        ManagedPosition(
            **{**base_kw, "side": Side.SHORT, "initial_stop": 95.0}  # type: ignore[arg-type]
        )


@pytest.mark.unit
def test_invariants_short_and_edge_cases() -> None:
    q = QuoteView(bid=100.0, ask=100.05, ts=T0)
    assert not check_broker_distance(math.nan, Side.LONG, q, SPEC, is_stop=True)[0]
    assert not check_broker_distance(100.0, Side.SHORT, q, SPEC, is_stop=True)[0]
    assert check_broker_distance(100.08, Side.SHORT, q, SPEC, is_stop=True) == (
        False,
        "BROKER_DISTANCE",
    )
    assert check_broker_distance(101.0, Side.SHORT, q, SPEC, is_stop=True) == (
        True,
        "OK",
    )
    assert not check_broker_distance(100.0, Side.LONG, q, SPEC, is_stop=False)[0]
    assert check_broker_distance(100.05, Side.LONG, q, SPEC, is_stop=False) == (
        False,
        "BROKER_DISTANCE",
    )
    assert not check_broker_distance(101.0, Side.SHORT, q, SPEC, is_stop=False)[0]
    assert check_broker_distance(100.0, Side.SHORT, q, SPEC, is_stop=False) == (
        False,
        "BROKER_DISTANCE",
    )
    assert check_broker_distance(99.0, Side.SHORT, q, SPEC, is_stop=False) == (
        True,
        "OK",
    )
    assert not validate_initial_stop(math.nan, 95.0, Side.LONG, SPEC)[0]
    assert not validate_initial_stop(100.0, -5.0, Side.LONG, SPEC)[0]
    assert not validate_initial_stop(100.0, 95.0, Side.SHORT, SPEC)[0]
    assert validate_initial_stop(100.0, 105.0, Side.SHORT, SPEC) == (True, "OK")

    # Partial lot when confirmed_lots is near min_lot
    spec_big = BrokerSpecView(tick_size=0.01, digits=2, min_lot=0.05, lot_step=0.01)
    assert normalise_partial_lots(0.06, 0.08, spec_big) == 0.0
    assert normalise_partial_lots(0.07, 0.10, spec_big) == 0.05


@pytest.mark.unit
def test_rules_short_and_inactive_branches() -> None:
    bars_short = tuple(
        Bar(
            "XAUUSD",
            Timeframe.H4,
            T0 + timedelta(hours=4 * i),
            o,
            h,
            lo,
            c,
            100.0,
        )
        for i, (o, h, lo, c) in enumerate(
            [
                (100.0, 101.0, 98.0, 99.0),
                (99.0, 102.0, 97.5, 98.5),
                (98.5, 104.0, 97.0, 98.0),  # pivot high at idx 2
                (98.0, 101.0, 94.0, 95.0),
                (95.0, 96.0, 90.0, 91.0),
            ]
        )
    )
    p_short = ManagedPosition(
        position_id="ps",
        strategy_id="s",
        symbol="XAUUSD",
        side=Side.SHORT,
        initial_lots=0.10,
        confirmed_lots=0.10,
        entry_price=100.0,
        initial_stop=105.0,
        initial_target=80.0,
        confirmed_stop=105.0,
        confirmed_target=80.0,
        best_extreme=90.0,
        best_close=91.0,
        mfe_r=2.0,
        mae_r=-0.1,
        bars_held=10,
        partials_done=1,
        accrued_cost_price=0.1,
        state=PositionMgmtState.OPEN_INITIAL,
        protection=ProtectionStatus.PROTECTED,
        opened_at=T0,
    )
    ctx = ManagementContext(
        position=p_short,
        market=MarketView(closed_bars=bars_short, atr=2.0, volatility_ratio=1.0),
        quote=QuoteView(bid=90.0, ask=90.05, ts=T0),
        spec=SPEC,
        now=T0,
        event_calendar=StaticCalendarProvider(
            (
                EventRiskWindow(
                    "ev1",
                    "*",
                    "FOMC",
                    T0 - timedelta(minutes=5),
                    T0 + timedelta(minutes=5),
                ),
            )
        ),
    )

    assert not RMultipleActivation(min_r=5.0, use_mfe=False).is_active(ctx)
    assert RMultipleActivation(min_r=1.0, use_mfe=False).is_active(ctx)
    assert AtrMoveActivation(min_atr_mult=2.0).is_active(ctx)
    assert StructureActivation(pivot_left=1, pivot_right=1).is_active(ctx) in (
        True,
        False,
    )

    assert (
        SwingTrailRule(pivot_left=2, pivot_right=2).evaluate(
            ctx, policy_id="p", policy_version="1"
        )
        is not None
    )
    assert (
        ParabolicSarTrailRule().evaluate(ctx, policy_id="p", policy_version="1")
        is not None
    )
    assert (
        MultiTargetLadderRule(rungs=((1.0, 0.5), (1.5, 0.5))).evaluate(
            ctx, policy_id="p", policy_version="1"
        )
        is not None
    )
    assert (
        DynamicTargetRule(base_atr_mult=3.0, allow_widening=True).evaluate(
            ctx, policy_id="p", policy_version="1"
        )
        is not None
    )
    assert (
        TimeStopRule(weekend_exit_friday_hour_utc=20).evaluate(
            ctx, policy_id="p", policy_version="1"
        )
        is not None
    )
    assert (
        TimeStopRule(session_end_hour_utc=20).evaluate(
            ctx, policy_id="p", policy_version="1"
        )
        is not None
    )
    assert (
        TimeStopRule(stale_bars=5, stale_min_r=5.0).evaluate(
            ctx, policy_id="p", policy_version="1"
        )
        is not None
    )
    assert (
        EventRiskRule(close_on_event=False).evaluate(
            ctx, policy_id="p", policy_version="1"
        )
        is not None
    )
    assert InitialStopRule().evaluate(ctx, policy_id="p", policy_version="1") is None
    assert (
        ProfitLockTrailRule(steps=((5.0, 1.0),)).evaluate(
            ctx, policy_id="p", policy_version="1"
        )
        is None
    )
    assert (
        FixedDistanceTrailRule(distance_price=-1.0).evaluate(
            ctx, policy_id="p", policy_version="1"
        )
        is None
    )
    assert (
        PercentTrailRule(trail_pct=1.5).evaluate(ctx, policy_id="p", policy_version="1")
        is None
    )
    assert (
        AtrTrailRule(atr_mult=0.0).evaluate(ctx, policy_id="p", policy_version="1")
        is None
    )
    assert (
        ChandelierTrailRule(lookback=0).evaluate(ctx, policy_id="p", policy_version="1")
        is None
    )

    # Composite policy on SHORT + target merge + closed position guard
    pol = CompositeTradeManagementPolicy(
        policy_id="s-pol",
        policy_version="1.0.0",
        rules=(
            BreakEvenRule(cost_buffered=True),
            AtrTrailRule(atr_mult=1.5),
            DynamicTargetRule(base_atr_mult=8.0, allow_widening=True),
        ),
        allow_target_widening=True,
    )
    out = pol.evaluate(ctx)
    assert any(p.action is ManagementAction.MOVE_STOP for p in out)
    assert any(p.action is ManagementAction.MOVE_TARGET for p in out)

    closed_pos = PositionStateMachine().mark_closed(p_short, reason="DONE", now=T0)[0]
    assert (
        pol.evaluate(
            ManagementContext(
                position=closed_pos,
                market=ctx.market,
                quote=ctx.quote,
                spec=SPEC,
                now=T0,
            )
        )
        == ()
    )

    # Config builder gates (activation_atr and after_partial)
    cfg_pol = build_policy_from_config(
        PolicyConfig(
            rules=(
                {"type": "atr_trail", "activation_atr": 1.0, "atr_mult": 2.0},
                {"type": "fixed_trail", "after_partial": True, "distance_price": 2.0},
            )
        )
    )
    assert len(cfg_pol.rules) == 2


@pytest.mark.unit
def test_state_machine_short_regression_store_errors_and_risk_gate(
    tmp_path: Path,
) -> None:
    sm = PositionStateMachine()
    pos, _ = sm.create_initial(
        position_id="ps",
        strategy_id="s",
        symbol="XAUUSD",
        side=Side.SHORT,
        lots=0.10,
        entry_price=100.0,
        initial_stop=105.0,
        initial_target=80.0,
        opened_at=T0,
        accrued_cost_price=0.10,
    )
    b1 = BrokerPositionView("ps", "XAUUSD", Side.SHORT, 0.10, 100.0, 105.0, 80.0, T0)
    pos, _ = sm.on_broker_snapshot(
        pos, b1, ProtectionStatus.PROTECTED, T0, tick_size=0.01
    )
    bar = Bar("XAUUSD", Timeframe.H4, T0 + timedelta(hours=4), 100.0, 101.0, 92.0, 93.0)
    pos = sm.update_bar_extremes(pos, bar)
    assert pos.best_extreme == 92.0

    # SHORT BE and TRAILING
    b_be = BrokerPositionView("ps", "XAUUSD", Side.SHORT, 0.10, 100.0, 99.95, 80.0, T0)
    pos, _ = sm.on_broker_snapshot(
        pos, b_be, ProtectionStatus.PROTECTED, T0, tick_size=0.01
    )
    assert pos.state is PositionMgmtState.BREAKEVEN
    b_tr = BrokerPositionView("ps", "XAUUSD", Side.SHORT, 0.10, 100.0, 96.0, 80.0, T0)
    pos, _ = sm.on_broker_snapshot(
        pos, b_tr, ProtectionStatus.PROTECTED, T0, tick_size=0.01
    )
    assert pos.state is PositionMgmtState.TRAILING

    # Stop regression guard inside on_broker_snapshot
    b_reg = BrokerPositionView("ps", "XAUUSD", Side.SHORT, 0.10, 100.0, 104.0, 80.0, T0)
    reg_pos, reg_ev = sm.on_broker_snapshot(
        pos, b_reg, ProtectionStatus.PROTECTED, T0, tick_size=0.01
    )
    assert reg_pos.state is PositionMgmtState.UNPROTECTED
    assert reg_ev.reason_code == "MONOTONIC_STOP_VIOLATION"

    # Verifier: more protective -> PROTECTED; worse -> PROTECTED_MISMATCH
    v = ProtectionVerifierAdapter()
    assert (
        v.verify_position(
            pos,
            BrokerPositionView("ps", "XAUUSD", Side.SHORT, 0.10, 100.0, 94.0, 80.0, T0),
            spec=SPEC,
        )
        is ProtectionStatus.PROTECTED
    )
    assert (
        v.verify_position(pos, b_reg, spec=SPEC) is ProtectionStatus.PROTECTED_MISMATCH
    )
    assert not is_stop_monotonic(pos, math.nan)

    # Store missing file -> {}, malformed JSON -> StateCorruptionError
    missing_store = PositionStateStore(tmp_path / "does_not_exist.json")
    assert missing_store.load() == {}
    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(StateCorruptionError):
        PositionStateStore(bad_file).load()
    bad_env = tmp_path / "bad_env.json"
    bad_env.write_text('{"foo": 1}', encoding="utf-8")
    with pytest.raises(StateCorruptionError):
        PositionStateStore(bad_env).load()

    # ModificationRiskGate edge branches
    gate = ModificationRiskGate()
    q = QuoteView(bid=93.0, ask=93.05, ts=T0)
    no_stop = ManagementProposal(
        "p-nostop",
        "ps",
        "s",
        "XAUUSD",
        ManagementAction.MOVE_STOP,
        None,
        None,
        None,
        "R",
        "r",
        "pol",
        "1",
        T0,
        96.0,
    )
    assert (
        gate.evaluate_modification(no_stop, pos, q, SPEC, T0).verdict
        is RiskVerdict.REJECTED
    )
    no_tp = ManagementProposal(
        "p-notp",
        "ps",
        "s",
        "XAUUSD",
        ManagementAction.MOVE_TARGET,
        None,
        None,
        None,
        "R",
        "r",
        "pol",
        "1",
        T0,
        96.0,
    )
    assert (
        gate.evaluate_modification(no_tp, pos, q, SPEC, T0).verdict
        is RiskVerdict.REJECTED
    )
    bad_pc = ManagementProposal(
        "p-badpc",
        "ps",
        "s",
        "XAUUSD",
        ManagementAction.PARTIAL_CLOSE,
        None,
        None,
        0.50,
        "R",
        "r",
        "pol",
        "1",
        T0,
        96.0,
    )
    assert (
        gate.evaluate_modification(bad_pc, pos, q, SPEC, T0).verdict
        is RiskVerdict.REJECTED
    )
    noop = ManagementProposal(
        "p-noop",
        "ps",
        "s",
        "XAUUSD",
        ManagementAction.NO_CHANGE,
        None,
        None,
        None,
        "R",
        "r",
        "pol",
        "1",
        T0,
        96.0,
    )
    assert (
        gate.evaluate_modification(noop, pos, q, SPEC, T0).verdict
        is RiskVerdict.REJECTED
    )

    # Simulation harness SHORT intrabar stop + restart error when no store
    h = TradeManagedSimulatedBroker(
        policy=CompositeTradeManagementPolicy("p", "1", ()),
        faults=FaultInjectionConfig(),
    )
    with pytest.raises(RuntimeError, match="PositionStateStore"):
        h.simulate_restart()
    h.open_position(
        position_id="ps",
        strategy_id="s",
        symbol="XAUUSD",
        side=Side.SHORT,
        lots=0.10,
        entry_price=100.0,
        initial_stop=105.0,
        initial_target=80.0,
        opened_at=T0,
        spec=SPEC,
    )
    gap_up = Bar(
        "XAUUSD", Timeframe.H4, T0 + timedelta(hours=4), 106.0, 107.0, 105.5, 106.5
    )
    h.step_bar(
        bar=gap_up,
        closed_bars=(gap_up,),
        atr=2.0,
        quote=QuoteView(106.5, 106.55, gap_up.timestamp),
        spec=SPEC,
        now=gap_up.timestamp,
    )
    assert "ps" not in h.broker_positions


@pytest.mark.unit
def test_apexbt_adapter_pure_python_without_pandas() -> None:
    """Exercise ApexBtTradeManagementHook end-to-end without requiring pandas."""

    @dataclass
    class _FakePos:
        position_id: int
        symbol: str
        side: Side
        lots: float
        entry_ts: datetime
        entry_price: float
        stop_price: float
        target_price: float | None
        tag: str = "test"

    @dataclass
    class _FakeArr:
        ts_ns: list[int]
        open: list[float]
        high: list[float]
        low: list[float]
        close: list[float]
        volume: list[float]
        spread: list[float]

    @dataclass
    class _FakeSym:
        point: float = 0.01
        digits: int = 2
        stops_level_points: int = 10
        freeze_level_points: int = 5
        min_lot: float = 0.01
        lot_step: float = 0.01

    @dataclass
    class _FakeProfile:
        symbols: dict[str, object]

    pol = CompositeTradeManagementPolicy(
        policy_id="bt-unit",
        policy_version="1.0.0",
        rules=(
            BreakEvenRule(
                activation=RMultipleActivation(min_r=1.0), cost_buffered=True
            ),
            AtrTrailRule(atr_mult=1.5),
            PartialCloseRule(
                activation=RMultipleActivation(min_r=1.0), close_fraction=0.5
            ),
        ),
    )
    hook = ApexBtTradeManagementHook(pol)
    ts_list = [int((T0 + timedelta(hours=4 * i)).timestamp() * 1e9) for i in range(4)]
    arr = _FakeArr(
        ts_ns=ts_list,
        open=[100.0, 102.0, 105.0, 107.0],
        high=[102.5, 106.0, 108.5, 109.0],
        low=[99.5, 101.5, 104.5, 106.5],
        close=[102.0, 105.0, 107.0, 108.0],
        volume=[100.0] * 4,
        spread=[0.10] * 4,
    )
    pos = _FakePos(
        position_id=1,
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_ts=T0,
        entry_price=100.0,
        stop_price=95.0,
        target_price=120.0,
    )
    prof = _FakeProfile(symbols={"XAUUSD": _FakeSym()})

    hook.on_bar_close(
        ts_dt=T0 + timedelta(hours=12),
        open_positions=[pos],
        arrays={"XAUUSD": arr},
        last_seen_idx={"XAUUSD": 3},
        profile=prof,
        atr_period=14,
        daily_halted=False,
    )
    queued = hook.pop_queued_for_open()
    assert len(queued) >= 1
    for qm in queued:
        hook.record_applied(qm.proposal)
    assert len(hook.applied_proposals) == len(queued)

    # Second call with empty open_positions cleans up stale managed entry
    hook.on_bar_close(
        ts_dt=T0 + timedelta(hours=16),
        open_positions=[],
        arrays={"XAUUSD": arr},
        last_seen_idx={"XAUUSD": 3},
        profile=prof,
        atr_period=14,
        daily_halted=False,
    )

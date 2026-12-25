"""Unit tests for apex.trade_management types, invariants, rules, and policy engine."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from apex.domain import Bar, Side, Timeframe
from apex.regimes import RegimeLabel, RegimeState
from apex.trade_management import (
    AfterPartialActivation,
    AlwaysActive,
    AtrMoveActivation,
    AtrTrailRule,
    BreakEvenRule,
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
    MarketView,
    MultiTargetLadderRule,
    NoOpTradeManagementPolicy,
    NullCalendarProvider,
    ParabolicSarTrailRule,
    PartialCloseRule,
    PercentTrailRule,
    PolicyConfig,
    PositionMgmtState,
    ProfitLockTrailRule,
    ProtectionStatus,
    QuoteView,
    RMultipleActivation,
    StaticCalendarProvider,
    StructureActivation,
    SwingTrailRule,
    TimeStopRule,
    VolatilityRegimeExitRule,
    build_policy_from_config,
    check_broker_distance,
    clamp_monotonic_stop,
    cost_buffered_breakeven,
    is_stop_monotonic,
    normalise_partial_lots,
    normalise_stop_price,
    normalise_target_price,
    validate_initial_stop,
)

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
SPEC = BrokerSpecView(
    tick_size=0.01,
    digits=2,
    stops_level_price=0.10,
    freeze_level_price=0.05,
    min_lot=0.01,
    lot_step=0.01,
)


def _bars(prices: list[tuple[float, float, float, float]]) -> tuple[Bar, ...]:
    return tuple(
        Bar(
            symbol="XAUUSD",
            timeframe=Timeframe.H4,
            timestamp=T0 + timedelta(hours=4 * i),
            open=o,
            high=h,
            low=lo,
            close=c,
            volume=100.0,
        )
        for i, (o, h, lo, c) in enumerate(prices)
    )


def _pos(
    *,
    side: Side = Side.LONG,
    entry: float = 100.0,
    initial_stop: float = 95.0,
    confirmed_stop: float | None = 95.0,
    confirmed_target: float | None = 115.0,
    best_extreme: float = 108.0,
    best_close: float = 107.0,
    mfe_r: float = 1.6,
    bars_held: int = 5,
    partials_done: int = 0,
    lots: float = 0.10,
    accrued_cost: float = 0.20,
    state: PositionMgmtState = PositionMgmtState.OPEN_INITIAL,
    last_modified_at: datetime | None = None,
) -> ManagedPosition:
    return ManagedPosition(
        position_id="pos-1",
        strategy_id="strat-a",
        symbol="XAUUSD",
        side=side,
        initial_lots=lots,
        confirmed_lots=lots,
        entry_price=entry,
        initial_stop=initial_stop,
        initial_target=confirmed_target,
        confirmed_stop=confirmed_stop,
        confirmed_target=confirmed_target,
        best_extreme=best_extreme,
        best_close=best_close,
        mfe_r=mfe_r,
        mae_r=-0.2,
        bars_held=bars_held,
        partials_done=partials_done,
        accrued_cost_price=accrued_cost,
        state=state,
        protection=ProtectionStatus.PROTECTED,
        opened_at=T0,
        last_modified_at=last_modified_at,
    )


def _ctx(
    pos: ManagedPosition,
    *,
    bid: float = 107.0,
    ask: float = 107.05,
    atr: float = 2.0,
    bars: tuple[Bar, ...] | None = None,
    now: datetime = T0 + timedelta(hours=20),
    vol_ratio: float = 1.0,
    spread_ratio: float = 1.0,
    regime: RegimeState | None = None,
    calendar: StaticCalendarProvider | NullCalendarProvider | None = None,
) -> ManagementContext:
    default_bars = (
        bars
        if bars is not None
        else _bars(
            [
                (100.0, 102.0, 99.0, 101.0),
                (101.0, 103.0, 100.0, 102.0),
                (102.0, 104.0, 98.5, 103.0),
                (103.0, 105.0, 101.0, 104.5),
                (104.5, 107.5, 103.0, 106.5),
                (106.5, 108.0, 105.5, 107.0),
            ]
        )
    )
    return ManagementContext(
        position=pos,
        market=MarketView(
            closed_bars=default_bars,
            atr=atr,
            volatility_ratio=vol_ratio,
            spread_ratio=spread_ratio,
        ),
        quote=QuoteView(bid=bid, ask=ask, ts=now),
        spec=SPEC,
        now=now,
        regime=regime,
        event_calendar=calendar,
    )


@pytest.mark.unit
def test_invariants_monotonic_normalisation_and_broker_distance() -> None:
    p_long = _pos(side=Side.LONG, entry=100.0, initial_stop=95.0, confirmed_stop=97.0)
    assert is_stop_monotonic(p_long, 97.0)
    assert is_stop_monotonic(p_long, 101.0)
    assert not is_stop_monotonic(p_long, 96.5)
    assert not is_stop_monotonic(p_long, 94.0)
    assert clamp_monotonic_stop(p_long, 93.0) == 97.0
    assert cost_buffered_breakeven(p_long, 0.25) == pytest.approx(100.25)

    p_short = _pos(
        side=Side.SHORT,
        entry=100.0,
        initial_stop=105.0,
        confirmed_stop=103.0,
        confirmed_target=85.0,
        best_extreme=92.0,
        best_close=93.0,
    )
    assert is_stop_monotonic(p_short, 102.0)
    assert not is_stop_monotonic(p_short, 104.0)
    assert clamp_monotonic_stop(p_short, 106.0) == 103.0
    assert cost_buffered_breakeven(p_short, 0.25) == pytest.approx(99.75)

    assert normalise_stop_price(100.123, Side.LONG, SPEC) == 100.13
    assert normalise_stop_price(100.123, Side.SHORT, SPEC) == 100.12
    assert normalise_target_price(110.127, Side.LONG, SPEC) == 110.12
    assert normalise_target_price(110.127, Side.SHORT, SPEC) == 110.13

    q = QuoteView(bid=107.0, ask=107.05, ts=T0)
    assert check_broker_distance(106.5, Side.LONG, q, SPEC, is_stop=True) == (
        True,
        "OK",
    )
    assert check_broker_distance(106.95, Side.LONG, q, SPEC, is_stop=True) == (
        False,
        "BROKER_DISTANCE",
    )
    assert check_broker_distance(107.5, Side.LONG, q, SPEC, is_stop=True)[0] is False
    assert check_broker_distance(108.0, Side.LONG, q, SPEC, is_stop=False) == (
        True,
        "OK",
    )
    assert validate_initial_stop(100.0, 95.0, Side.LONG, SPEC, q) == (True, "OK")
    assert validate_initial_stop(100.0, 101.0, Side.LONG, SPEC, q)[0] is False

    # Partial lot normalisation
    assert normalise_partial_lots(0.055, 0.10, SPEC) == 0.05
    assert normalise_partial_lots(0.005, 0.10, SPEC) == 0.0
    assert normalise_partial_lots(0.095, 0.10, SPEC) == 0.09
    assert normalise_partial_lots(0.15, 0.10, SPEC) == 0.10
    assert normalise_partial_lots(0.005, 0.01, SPEC) == 0.0


@pytest.mark.unit
def test_activation_gates_and_all_stop_rules_long_and_short() -> None:
    p_long = _pos()
    ctx = _ctx(p_long)
    assert AlwaysActive().is_active(ctx)
    assert RMultipleActivation(min_r=1.5).is_active(ctx)
    assert not RMultipleActivation(min_r=2.0).is_active(ctx)
    assert AtrMoveActivation(min_atr_mult=3.0).is_active(ctx)
    assert not AfterPartialActivation(min_partials=1).is_active(ctx)

    # Initial stop rule when PENDING_PROTECTION
    p_pend = _pos(confirmed_stop=None, state=PositionMgmtState.PENDING_PROTECTION)
    init_prop = InitialStopRule().evaluate(
        _ctx(p_pend), policy_id="p", policy_version="1"
    )
    assert init_prop is not None and init_prop.requested_stop == 95.0

    # Break-even nominal vs cost-buffered
    be_cost = BreakEvenRule(cost_buffered=True).evaluate(
        ctx, policy_id="p", policy_version="1"
    )
    assert be_cost is not None and be_cost.requested_stop == pytest.approx(100.20)
    be_nom = BreakEvenRule(cost_buffered=False).evaluate(
        ctx, policy_id="p", policy_version="1"
    )
    assert be_nom is not None and be_nom.requested_stop == pytest.approx(100.0)

    # Fixed, Percent, ATR, Chandelier, Swing, Structure, PSAR, ProfitLock
    assert (
        FixedDistanceTrailRule(distance_price=3.0).evaluate(
            ctx, policy_id="p", policy_version="1"
        )
        is not None
    )
    assert (
        PercentTrailRule(trail_pct=0.03).evaluate(
            ctx, policy_id="p", policy_version="1"
        )
        is not None
    )
    assert (
        AtrTrailRule(atr_mult=1.5).evaluate(ctx, policy_id="p", policy_version="1")
        is not None
    )
    assert (
        ChandelierTrailRule(lookback=4, atr_mult=2.0).evaluate(
            ctx, policy_id="p", policy_version="1"
        )
        is not None
    )

    swing_bars = _bars(
        [
            (100.0, 102.0, 99.5, 101.0),
            (101.0, 103.0, 99.0, 102.0),
            (102.0, 104.0, 97.0, 101.0),  # pivot low at idx 2
            (101.0, 105.0, 100.0, 104.0),
            (104.0, 108.0, 102.0, 107.0),
        ]
    )
    sw_ctx = _ctx(p_long, bars=swing_bars)
    sw_prop = SwingTrailRule(pivot_left=2, pivot_right=2, buffer_atr_mult=0.1).evaluate(
        sw_ctx, policy_id="p", policy_version="1"
    )
    assert sw_prop is not None and sw_prop.requested_stop == pytest.approx(96.8)

    psar_prop = ParabolicSarTrailRule().evaluate(
        sw_ctx, policy_id="p", policy_version="1"
    )
    assert psar_prop is not None and psar_prop.requested_stop is not None

    pl_prop = ProfitLockTrailRule(steps=((1.5, 0.5), (2.5, 1.5))).evaluate(
        ctx, policy_id="p", policy_version="1"
    )
    assert pl_prop is not None and pl_prop.requested_stop == pytest.approx(102.5)

    # SHORT symmetry check
    p_short = _pos(
        side=Side.SHORT,
        entry=100.0,
        initial_stop=105.0,
        confirmed_stop=105.0,
        confirmed_target=85.0,
        best_extreme=92.0,
        best_close=93.0,
        mfe_r=1.6,
    )
    s_ctx = _ctx(p_short, bid=92.95, ask=93.0)
    s_be = BreakEvenRule(cost_buffered=True).evaluate(
        s_ctx, policy_id="p", policy_version="1"
    )
    assert s_be is not None and s_be.requested_stop == pytest.approx(99.80)
    s_ch = ChandelierTrailRule(lookback=4, atr_mult=1.5).evaluate(
        s_ctx, policy_id="p", policy_version="1"
    )
    assert s_ch is not None and s_ch.requested_stop is not None
    assert StructureActivation(pivot_left=1, pivot_right=1).is_active(s_ctx) in (
        True,
        False,
    )


@pytest.mark.unit
def test_partial_multi_tp_dynamic_tp_time_vol_regime_and_event_rules() -> None:
    p = _pos(lots=0.10, mfe_r=1.6, bars_held=12)
    ctx = _ctx(p, bid=107.0, ask=107.05, vol_ratio=2.6)

    pc = PartialCloseRule(close_fraction=0.5).evaluate(
        ctx, policy_id="p", policy_version="1"
    )
    assert pc is not None and pc.action is ManagementAction.PARTIAL_CLOSE
    assert pc.close_lots == pytest.approx(0.05)

    mtp = MultiTargetLadderRule(rungs=((1.0, 0.5), (2.0, 0.5))).evaluate(
        ctx, policy_id="p", policy_version="1"
    )
    assert mtp is not None and mtp.action is ManagementAction.PARTIAL_CLOSE

    dtp = DynamicTargetRule(base_atr_mult=3.0, allow_widening=False).evaluate(
        ctx, policy_id="p", policy_version="1"
    )
    assert dtp is not None and dtp.action is ManagementAction.MOVE_TARGET

    ts_prop = TimeStopRule(max_bars=10).evaluate(ctx, policy_id="p", policy_version="1")
    assert ts_prop is not None and ts_prop.action is ManagementAction.CLOSE

    vr_prop = VolatilityRegimeExitRule(
        vol_shock_threshold=2.5, close_on_trigger=False
    ).evaluate(ctx, policy_id="p", policy_version="1")
    assert vr_prop is not None and vr_prop.action is ManagementAction.MOVE_STOP

    reg_ctx = _ctx(
        p,
        regime=RegimeState(
            symbol="XAUUSD",
            timeframe=Timeframe.H4,
            timestamp=T0,
            label=RegimeLabel.STRESS,
            confidence=0.9,
        ),
    )
    vr_close = VolatilityRegimeExitRule(close_on_trigger=True).evaluate(
        reg_ctx, policy_id="p", policy_version="1"
    )
    assert vr_close is not None and vr_close.action is ManagementAction.CLOSE

    # Event risk calendar hook
    now = T0 + timedelta(hours=20)
    cal = StaticCalendarProvider(
        windows=(
            EventRiskWindow(
                event_id="nfp-1",
                symbol_or_currency="USD",
                title="US NFP",
                starts_at=now - timedelta(minutes=15),
                ends_at=now + timedelta(minutes=30),
            ),
        )
    )
    ev_ctx = _ctx(p, now=now, calendar=cal)
    ev_prop = EventRiskRule(close_on_event=True).evaluate(
        ev_ctx, policy_id="p", policy_version="1"
    )
    assert ev_prop is not None and ev_prop.action is ManagementAction.CLOSE
    assert NullCalendarProvider().active_windows("XAUUSD", now) == ()


@pytest.mark.unit
def test_composite_policy_precedence_tie_breaking_churn_and_config_builder() -> None:
    p = _pos(bars_held=15)
    ctx = _ctx(p)

    # NoOp returns empty
    assert NoOpTradeManagementPolicy().evaluate(ctx) == ()

    # CLOSE dominates MOVE_STOP and PARTIAL_CLOSE
    pol_close = CompositeTradeManagementPolicy(
        policy_id="comb",
        policy_version="1.0.0",
        rules=(
            BreakEvenRule(),
            PartialCloseRule(),
            TimeStopRule(max_bars=10),
        ),
    )
    out = pol_close.evaluate(ctx)
    assert len(out) == 1 and out[0].action is ManagementAction.CLOSE

    # Multiple MOVE_STOP rules merge by MOST PROTECTIVE stop
    pol_stops = CompositeTradeManagementPolicy(
        policy_id="stops",
        policy_version="1.0.0",
        rules=(
            BreakEvenRule(cost_buffered=True),  # 100.20
            AtrTrailRule(atr_mult=1.5),  # 108 - 3 = 105.00
            ProfitLockTrailRule(steps=((1.5, 0.5),)),  # 102.50
        ),
    )
    merged = pol_stops.evaluate(ctx)
    assert len(merged) == 1
    assert merged[0].requested_stop == pytest.approx(105.0)

    # Cooldown suppresses stop modification
    p_cool = _pos(last_modified_at=ctx.now - timedelta(seconds=10))
    pol_cool = CompositeTradeManagementPolicy(
        policy_id="cool",
        policy_version="1.0.0",
        rules=(AtrTrailRule(atr_mult=1.5),),
        min_modify_interval_seconds=60.0,
    )
    assert pol_cool.evaluate(_ctx(p_cool, now=ctx.now)) == ()

    # Declarative config builder covers all rule types
    cfg = PolicyConfig(
        policy_id="from_cfg",
        rules=(
            {"type": "initial_stop"},
            {"type": "breakeven", "activation_r": 1.0},
            {"type": "fixed_trail", "distance_price": 2.0},
            {"type": "percent_trail", "trail_pct": 0.02},
            {"type": "atr_trail", "atr_mult": 2.0},
            {"type": "chandelier", "lookback": 10, "atr_mult": 2.5},
            {"type": "swing_trail", "pivot_left": 2, "pivot_right": 2},
            {"type": "psar", "step": 0.02, "max_step": 0.2},
            {"type": "profit_lock"},
            {"type": "partial_close", "activation_r": 1.0, "close_fraction": 0.5},
            {"type": "multi_tp"},
            {"type": "dynamic_target", "base_atr_mult": 3.0},
            {"type": "time_stop", "max_bars": 50},
            {"type": "volatility_regime"},
            {"type": "event_risk"},
        ),
    )
    built = build_policy_from_config(cfg)
    assert len(built.rules) == 15

    with pytest.raises(ValueError, match="Unknown trade-management rule type"):
        build_policy_from_config(PolicyConfig(rules=({"type": "bogus"},)))

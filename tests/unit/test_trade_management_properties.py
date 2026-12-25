"""Property-based tests (Hypothesis) for trade-management invariants."""

from __future__ import annotations

from datetime import UTC, datetime

from hypothesis import given, settings
from hypothesis import strategies as st

from apex.domain import Side
from apex.trade_management import (
    AtrTrailRule,
    BreakEvenRule,
    BrokerSpecView,
    CompositeTradeManagementPolicy,
    ManagedPosition,
    ManagementAction,
    ManagementContext,
    MarketView,
    PositionMgmtState,
    ProfitLockTrailRule,
    ProtectionStatus,
    QuoteView,
    clamp_monotonic_stop,
    is_stop_monotonic,
    normalise_partial_lots,
    normalise_stop_price,
)

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


@settings(max_examples=100, deadline=None)
@given(
    side=st.sampled_from([Side.LONG, Side.SHORT]),
    entry=st.floats(
        min_value=10.0, max_value=5000.0, allow_nan=False, allow_infinity=False
    ),
    risk_dist=st.floats(
        min_value=0.5, max_value=100.0, allow_nan=False, allow_infinity=False
    ),
    candidate_offset=st.floats(
        min_value=-200.0, max_value=200.0, allow_nan=False, allow_infinity=False
    ),
)
def test_property_clamped_and_normalised_stop_never_loosens(
    side: Side, entry: float, risk_dist: float, candidate_offset: float
) -> None:
    spec = BrokerSpecView(tick_size=0.01, digits=2, stops_level_price=0.05)
    initial_stop = entry - risk_dist if side is Side.LONG else entry + risk_dist
    if initial_stop <= 0.1:
        return
    pos = ManagedPosition(
        position_id="prop-1",
        strategy_id="s",
        symbol="XAUUSD",
        side=side,
        initial_lots=0.10,
        confirmed_lots=0.10,
        entry_price=entry,
        initial_stop=initial_stop,
        initial_target=None,
        confirmed_stop=initial_stop,
        confirmed_target=None,
        best_extreme=entry,
        best_close=entry,
        mfe_r=2.0,
        mae_r=0.0,
        bars_held=5,
        partials_done=0,
        accrued_cost_price=0.05,
        state=PositionMgmtState.OPEN_INITIAL,
        protection=ProtectionStatus.PROTECTED,
        opened_at=T0,
    )
    proposed = entry + candidate_offset
    clamped = clamp_monotonic_stop(pos, proposed)
    norm = normalise_stop_price(clamped, side, spec)
    assert is_stop_monotonic(pos, norm)


@settings(max_examples=100, deadline=None)
@given(
    confirmed_lots=st.floats(
        min_value=0.01, max_value=10.0, allow_nan=False, allow_infinity=False
    ),
    requested_lots=st.floats(
        min_value=-1.0, max_value=15.0, allow_nan=False, allow_infinity=False
    ),
)
def test_property_partial_lots_never_increase_and_respect_constraints(
    confirmed_lots: float, requested_lots: float
) -> None:
    spec = BrokerSpecView(tick_size=0.01, digits=2, min_lot=0.01, lot_step=0.01)
    # Snap confirmed_lots to lot_step
    conf = round(max(0.01, round(confirmed_lots / 0.01) * 0.01), 2)
    out = normalise_partial_lots(requested_lots, conf, spec)
    assert 0.0 <= out <= conf + 1e-9
    if out > 0.0:
        assert out >= spec.min_lot - 1e-9
        rem = round(conf - out, 8)
        assert rem == 0.0 or rem >= spec.min_lot - 1e-9


@settings(max_examples=80, deadline=None)
@given(
    side=st.sampled_from([Side.LONG, Side.SHORT]),
    atr=st.floats(min_value=0.2, max_value=10.0, allow_nan=False, allow_infinity=False),
    mfe_r=st.floats(
        min_value=0.0, max_value=5.0, allow_nan=False, allow_infinity=False
    ),
)
def test_property_composite_policy_stop_always_monotonic(
    side: Side, atr: float, mfe_r: float
) -> None:
    entry = 1000.0
    initial_stop = 980.0 if side is Side.LONG else 1020.0
    extreme = entry + mfe_r * 20.0 if side is Side.LONG else entry - mfe_r * 20.0
    pos = ManagedPosition(
        position_id="prop-pol",
        strategy_id="s",
        symbol="XAUUSD",
        side=side,
        initial_lots=0.10,
        confirmed_lots=0.10,
        entry_price=entry,
        initial_stop=initial_stop,
        initial_target=None,
        confirmed_stop=initial_stop,
        confirmed_target=None,
        best_extreme=extreme,
        best_close=extreme,
        mfe_r=mfe_r,
        mae_r=0.0,
        bars_held=10,
        partials_done=0,
        accrued_cost_price=0.20,
        state=PositionMgmtState.OPEN_INITIAL,
        protection=ProtectionStatus.PROTECTED,
        opened_at=T0,
    )
    bid = extreme - 0.1
    ask = bid + 0.2
    ctx = ManagementContext(
        position=pos,
        market=MarketView(closed_bars=(), atr=atr),
        quote=QuoteView(bid=bid, ask=ask, ts=T0),
        spec=BrokerSpecView(tick_size=0.01, digits=2, stops_level_price=0.10),
        now=T0,
    )
    pol = CompositeTradeManagementPolicy(
        policy_id="prop",
        policy_version="1.0.0",
        rules=(
            BreakEvenRule(),
            AtrTrailRule(atr_mult=2.0),
            ProfitLockTrailRule(),
        ),
    )
    for prop in pol.evaluate(ctx):
        if (
            prop.action is ManagementAction.MOVE_STOP
            and prop.requested_stop is not None
        ):
            assert is_stop_monotonic(pos, prop.requested_stop)

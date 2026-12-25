"""Unit and failure-mode tests for ``apex.portfolio``."""

from __future__ import annotations

import math
from datetime import UTC, datetime

import pytest

from apex.domain import (
    AssetClass,
    Instrument,
    Position,
    Side,
    Signal,
    Timeframe,
)
from apex.observability import MetricsRegistry
from apex.portfolio import (
    EqualWeightPortfolioConstructor,
    PortfolioState,
    SlotSpec,
    default_shadow_portfolio_slots,
    floor_to_lot_step,
)
from apex.selection import EqualWeightSelector

NOW = datetime(2025, 6, 1, 12, 0, tzinfo=UTC)

BTC_CENT = Instrument("BTCUSD", AssetClass.CRYPTO, "BTC", "USD", 0.01, 0.01, 0.01, 0.01)
XAU_CENT = Instrument("XAUUSD", AssetClass.METAL, "XAU", "USD", 0.01, 1.0, 0.01, 0.01)
NZDJPY_STD = Instrument(
    "NZDJPY", AssetClass.FX, "NZD", "JPY", 0.01, 100000.0, 0.01, 0.01
)


@pytest.mark.unit
def test_floor_to_lot_step() -> None:
    assert floor_to_lot_step(0.039, 0.01) == 0.03
    assert floor_to_lot_step(0.009, 0.01) == 0.0
    assert floor_to_lot_step(0.0, 0.01) == 0.0
    assert floor_to_lot_step(-1.0, 0.01) == 0.0


@pytest.mark.unit
def test_portfolio_constructor_0p5_pct_slot_risk_and_priority() -> None:
    slots = default_shadow_portfolio_slots(
        btc_instrument=BTC_CENT,
        xau_instrument=XAU_CENT,
        nzdjpy_instrument=NZDJPY_STD,
        usdjpy_rate=155.0,
    )
    metrics = MetricsRegistry()
    ctor = EqualWeightPortfolioConstructor(
        slots,
        max_concurrent_positions=2,
        default_entry_prices={"BTCUSD": 90000.0, "XAUUSD": 3300.0, "NZDJPY": 92.0},
        metrics=metrics,
    )
    weights = EqualWeightSelector().compute_weights(
        [s.strategy_id for s in slots], timestamp=NOW
    )
    state = PortfolioState(timestamp=NOW, equity_usd=500.0, peak_equity_usd=500.0)

    # Three simultaneous entry signals, but only 2 concurrent slots available.
    # Priority order is BTC_T09_H4_STOP3 (0), XAU_T09_H4 (1), NZDJPY_SQZ_H4 (2).
    signals = [
        Signal(
            "P1_NZDJPY_SQZ_H4_STD",
            "NZDJPY",
            Timeframe.H4,
            NOW,
            1,
            stop_distance=0.30,
            target_distance=0.75,
        ),
        Signal(
            "P1_XAUUSD_T09_H4_CENT",
            "XAUUSD",
            Timeframe.H4,
            NOW,
            1,
            stop_distance=20.0,
        ),
        Signal(
            "BTC_T09_H4_STOP3",
            "BTCUSD",
            Timeframe.H4,
            NOW,
            1,
            stop_distance=2000.0,
        ),
    ]
    alloc = ctor.build_intents(signals, weights, state)
    assert len(alloc.intents) == 2
    assert [i.strategy_id for i in alloc.intents] == [
        "BTC_T09_H4_STOP3",
        "P1_XAUUSD_T09_H4_CENT",
    ]
    # 0.5% of $500 = $2.50 risk budget per slot
    btc_intent, xau_intent = alloc.intents
    # BTC Cent: loss_per_lot = 2000 * 0.01 = $20 -> 2.50 / 20 = 0.125 -> floored to 0.12
    assert btc_intent.lots == 0.12
    assert math.isclose(btc_intent.risk_usd, 2.40, abs_tol=1e-9)
    assert btc_intent.stop_price == 88000.0
    # XAU Cent: loss_per_lot = 20 * 1.0 = $20 -> floored to 0.12
    assert xau_intent.lots == 0.12
    assert math.isclose(xau_intent.risk_usd, 2.40, abs_tol=1e-9)
    # Third signal was skipped due to max_concurrent_positions
    assert len(ctor.last_skipped) == 1
    assert ctor.last_skipped[0].reason == "max_concurrent_positions_reached"


@pytest.mark.unit
def test_portfolio_closes_before_opening_and_handles_skip_reasons() -> None:
    slots = default_shadow_portfolio_slots(
        btc_instrument=BTC_CENT,
        xau_instrument=XAU_CENT,
        nzdjpy_instrument=NZDJPY_STD,
    )
    ctor = EqualWeightPortfolioConstructor(slots, max_concurrent_positions=1)
    ctor.update_reference_prices({"BTCUSD": 90000.0, "XAUUSD": 3300.0})
    weights = EqualWeightSelector().compute_weights(
        [s.strategy_id for s in slots], timestamp=NOW
    )
    open_pos = Position(
        position_id="pos-1",
        strategy_id="BTC_T09_H4_STOP3",
        symbol="BTCUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=88000.0,
        opened_at=NOW,
        stop_price=86000.0,
    )
    state = PortfolioState(
        timestamp=NOW,
        equity_usd=500.0,
        peak_equity_usd=500.0,
        open_positions=(open_pos,),
    )
    # Flat signal closes BTC position, freeing the single slot for XAU entry
    signals = [
        Signal("BTC_T09_H4_STOP3", "BTCUSD", Timeframe.H4, NOW, 0),
        Signal(
            "P1_XAUUSD_T09_H4_CENT",
            "XAUUSD",
            Timeframe.H4,
            NOW,
            -1,
            stop_distance=20.0,
            target_distance=50.0,
        ),
        Signal("UNKNOWN_STRAT", "ETHUSD", Timeframe.H4, NOW, 1, stop_distance=10.0),
    ]
    alloc = ctor.build_intents(signals, weights, state)
    assert len(alloc.intents) == 2
    close_intent, open_intent = alloc.intents
    assert close_intent.side is Side.SHORT
    assert close_intent.lots == 0.10
    assert close_intent.risk_usd == 0.0
    assert open_intent.side is Side.SHORT
    assert open_intent.stop_price == 3320.0
    assert open_intent.target_price == 3250.0
    assert any(s.reason == "unregistered_slot" for s in ctor.last_skipped)


@pytest.mark.failure
def test_portfolio_constructor_fail_closed_validation() -> None:
    with pytest.raises(ValueError, match="slot_id"):
        SlotSpec("", "s", "BTCUSD", BTC_CENT, 0)
    with pytest.raises(ValueError, match="slot_risk_pct"):
        SlotSpec("s", "s", "BTCUSD", BTC_CENT, 0, slot_risk_pct=0.05)
    with pytest.raises(ValueError, match="fx_to_usd"):
        SlotSpec("s", "s", "BTCUSD", BTC_CENT, 0, fx_to_usd=0.0)
    with pytest.raises(ValueError, match="at least one"):
        EqualWeightPortfolioConstructor([])
    slot = SlotSpec("s1", "s1", "BTCUSD", BTC_CENT, 0)
    with pytest.raises(ValueError, match="positive"):
        EqualWeightPortfolioConstructor([slot], max_concurrent_positions=0)
    with pytest.raises(ValueError, match="unique"):
        EqualWeightPortfolioConstructor([slot, slot])
    ctor = EqualWeightPortfolioConstructor([slot])
    with pytest.raises(ValueError, match="positive"):
        ctor.update_reference_prices({"BTCUSD": -1.0})
    w = EqualWeightSelector().compute_weights(["s1"], timestamp=NOW)
    with pytest.raises(ValueError, match="equity_usd"):
        ctor.build_intents([], w, PortfolioState(NOW, 0.0, 500.0))

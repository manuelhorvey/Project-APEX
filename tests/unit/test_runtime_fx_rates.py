"""Unit tests for runtime FX-rate resolution and JPY quote conversion."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from apex.domain import AssetClass, Bar, Instrument, Signal, Timeframe
from apex.portfolio import (
    EqualWeightPortfolioConstructor,
    PortfolioState,
    SlotSpec,
    resolve_quote_to_usd,
)
from apex.runtime import (
    BookRuntimeConfig,
    build_fx_rates_from_bars,
    latest_causal_close,
)
from apex.selection import EqualWeightSelector

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
NZDJPY_STD = Instrument(
    "NZDJPY", AssetClass.FX, "NZD", "JPY", 0.01, 100_000.0, 0.01, 0.01
)


def _bar(symbol: str, ts: datetime, close: float) -> Bar:
    return Bar(
        symbol=symbol,
        timeframe=Timeframe.H4,
        timestamp=ts,
        open=close,
        high=close + 0.05,
        low=close - 0.05,
        close=close,
        volume=100.0,
    )


@pytest.mark.unit
def test_latest_causal_close_ignores_future_bars() -> None:
    bars = (
        _bar("USDJPY", NOW - timedelta(hours=8), 149.0),
        _bar("USDJPY", NOW - timedelta(hours=4), 150.0),
        _bar("USDJPY", NOW + timedelta(hours=4), 151.0),
    )
    assert latest_causal_close(bars, as_of=NOW) == pytest.approx(150.0)


@pytest.mark.unit
def test_build_fx_rates_uses_usdjpy_for_jpy_and_not_nzdjpy_close() -> None:
    book = BookRuntimeConfig(
        book_id="P1_NZDJPY_SQZ_H4_STD",
        strategy_id="P1_NZDJPY_SQZ_H4_STD",
        symbol="NZDJPY",
        timeframe=Timeframe.H4,
        fx_symbol="USDJPY",
    )
    rates = build_fx_rates_from_bars(
        {
            "NZDJPY": (_bar("NZDJPY", NOW, 92.0),),
            "USDJPY": (_bar("USDJPY", NOW, 150.0),),
        },
        as_of=NOW,
        books=(book,),
    )
    assert rates["USDJPY"] == pytest.approx(150.0)
    assert rates["JPY"] == pytest.approx(1.0 / 150.0)
    assert rates["JPY"] != pytest.approx(1.0 / 92.0)


@pytest.mark.unit
def test_resolve_quote_to_usd_from_currency_and_inverse_pair() -> None:
    assert resolve_quote_to_usd("USD", {}) == 1.0
    assert resolve_quote_to_usd("JPY", {"JPY": 1.0 / 150.0}) == pytest.approx(
        1.0 / 150.0
    )
    assert resolve_quote_to_usd("JPY", {"USDJPY": 150.0}) == pytest.approx(1.0 / 150.0)
    assert resolve_quote_to_usd("JPY", {}, fallback=1.0) == 1.0


@pytest.mark.unit
def test_nzdjpy_constructor_sizes_realistic_lots_with_usdjpy_rate() -> None:
    slot = SlotSpec(
        slot_id="NZDJPY_SQZ_H4",
        strategy_id="P1_NZDJPY_SQZ_H4_STD",
        symbol="NZDJPY",
        instrument=NZDJPY_STD,
        priority=1,
        slot_risk_pct=0.01,
        fx_to_usd=1.0,
    )
    ctor = EqualWeightPortfolioConstructor(
        [slot],
        default_entry_prices={"NZDJPY": 92.0},
    )
    weights = EqualWeightSelector().compute_weights([slot.strategy_id], timestamp=NOW)
    state = PortfolioState(
        timestamp=NOW,
        equity_usd=10_000.0,
        peak_equity_usd=10_000.0,
        mark_prices={"NZDJPY": 92.0},
    )
    signal = Signal(
        "P1_NZDJPY_SQZ_H4_STD",
        "NZDJPY",
        Timeframe.H4,
        NOW,
        1,
        stop_distance=0.30,
        target_distance=0.75,
    )

    dropped = ctor.build_intents([signal], weights, state)
    assert dropped.intents == ()
    assert ctor.last_skipped[0].reason == "below_min_lot"

    sized = ctor.build_intents(
        [signal],
        weights,
        state,
        fx_rates={"JPY": 1.0 / 150.0, "USDJPY": 150.0},
    )
    assert len(sized.intents) == 1
    # 1% of 10_000 = 100 USD risk; loss/lot = 0.30 * 100_000 / 150 = 200 USD
    assert sized.intents[0].lots == pytest.approx(0.50)

"""Unit tests for pre-trade spread, rollover, and NFP hygiene helpers."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from apex.domain import Bar, Timeframe
from apex.runtime.hygiene import (
    DEFAULT_SPREAD_CAPS_POINTS,
    canonical_point_size,
    is_nfp_event,
    is_rollover_blackout,
    spread_points,
    spread_price_from_bar,
)

NOW_ROLLOVER = datetime(2026, 6, 16, 21, 30, tzinfo=UTC)
NOW_OPEN = datetime(2026, 6, 16, 14, 0, tzinfo=UTC)


@pytest.mark.unit
def test_default_spread_caps_match_tier1_table() -> None:
    assert DEFAULT_SPREAD_CAPS_POINTS["USDJPY"] == 15.0
    assert DEFAULT_SPREAD_CAPS_POINTS["AUDCAD"] == 35.0
    assert DEFAULT_SPREAD_CAPS_POINTS["NZDJPY"] == 45.0
    assert DEFAULT_SPREAD_CAPS_POINTS["GBPAUD"] == 45.0
    assert DEFAULT_SPREAD_CAPS_POINTS["XAUUSD"] == 350.0
    assert DEFAULT_SPREAD_CAPS_POINTS["BTCUSD"] == 3500.0


@pytest.mark.unit
@pytest.mark.parametrize(
    ("symbol", "spread_price", "expected_points"),
    [
        ("USDJPY", 0.016, 16.0),
        ("AUDCAD", 0.00036, 36.0),
        ("NZDJPY", 0.046, 46.0),
        ("GBPAUD", 0.00046, 46.0),
        ("XAUUSD", 3.51, 351.0),
        ("BTCUSD", 35.01, 3501.0),
    ],
)
def test_spread_points_reject_each_symbol_above_cap(
    symbol: str, spread_price: float, expected_points: float
) -> None:
    points = spread_points(spread_price, symbol=symbol)
    assert points == pytest.approx(expected_points)
    assert points > DEFAULT_SPREAD_CAPS_POINTS[symbol]
    assert canonical_point_size(symbol) > 0.0


@pytest.mark.unit
def test_spread_price_from_bar_prefers_bar_spread() -> None:
    bar = Bar(
        symbol="USDJPY",
        timeframe=Timeframe.H4,
        timestamp=NOW_OPEN,
        open=150.0,
        high=150.2,
        low=149.8,
        close=150.1,
        spread=0.012,
    )
    assert spread_price_from_bar(bar, None) == pytest.approx(0.012)


@pytest.mark.unit
def test_rollover_blackout_blocks_fx_metals_and_exempts_btc() -> None:
    assert is_rollover_blackout(NOW_ROLLOVER, symbol="USDJPY") is True
    assert is_rollover_blackout(NOW_ROLLOVER, symbol="XAUUSD") is True
    assert is_rollover_blackout(NOW_ROLLOVER, symbol="AUDCAD") is True
    assert is_rollover_blackout(NOW_ROLLOVER, symbol="BTCUSD") is False
    assert is_rollover_blackout(NOW_OPEN, symbol="USDJPY") is False
    end = datetime(2026, 6, 16, 23, 0, tzinfo=UTC)
    assert is_rollover_blackout(end, symbol="EURUSD") is False


@pytest.mark.unit
def test_nfp_event_detection_uses_title_or_category() -> None:
    assert is_nfp_event(title="US Nonfarm Payrolls", category="") is True
    assert is_nfp_event(title="TEST_USD_HIGH", category="NFP") is True
    assert is_nfp_event(title="CPI", category="CPI") is False

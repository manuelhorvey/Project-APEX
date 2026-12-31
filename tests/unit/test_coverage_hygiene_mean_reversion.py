"""Coverage for pre-trade hygiene fallbacks and mean-reversion edge branches."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import pytest

from apex.brokers import SymbolSpec
from apex.domain import Bar, Instrument, Timeframe
from apex.runtime.hygiene import (
    canonical_point_size,
    is_rollover_blackout,
    spread_points,
    spread_price_from_bar,
)
from apex.strategies import StrategyContext, ZScoreMeanReversionStrategy

T0 = datetime(2026, 6, 1, tzinfo=UTC)


def _spec(
    symbol: str, *, point_size: float | None, pip: float, typical: float
) -> SymbolSpec:
    from apex.domain import AssetClass

    return SymbolSpec(
        canonical_symbol=symbol,
        broker_symbol=symbol,
        instrument=Instrument(
            symbol=symbol,
            asset_class=AssetClass.FX,
            base_currency=symbol[:3],
            quote_currency=symbol[3:],
            pip_size=pip,
            contract_size=100_000.0,
            min_lot=0.01,
            lot_step=0.01,
        ),
        typical_spread_pips=typical,
        point_size=point_size,
    )


def _bars(symbol: str, closes: list[float], *, flat: bool = False) -> list[Bar]:
    out = []
    for i, px in enumerate(closes):
        out.append(
            Bar(
                symbol=symbol,
                timeframe=Timeframe.H4,
                timestamp=T0 + timedelta(hours=4 * i),
                open=px,
                high=px if flat else px + 0.002,
                low=px if flat else px - 0.002,
                close=px,
                volume=10.0,
            )
        )
    return out


def test_point_size_falls_back_to_pip_then_jpy_then_default() -> None:
    spec = _spec("EURUSD", point_size=None, pip=0.0001, typical=0.8)
    assert canonical_point_size("EURUSD", spec) == pytest.approx(0.00001)
    assert canonical_point_size("EURJPY") == pytest.approx(0.001)


def test_spread_price_falls_back_to_profile_typical_spread() -> None:
    spec = _spec("EURUSD", point_size=0.00001, pip=0.0001, typical=0.8)
    bad_bar = Bar(
        symbol="EURUSD",
        timeframe=Timeframe.H4,
        timestamp=T0,
        open=1.1,
        high=1.1,
        low=1.1,
        close=1.1,
        spread=0.0,
    )
    assert spread_price_from_bar(bad_bar, spec) == pytest.approx(0.00008)
    assert spread_price_from_bar(None, None) is None
    zero = _spec("EURUSD", point_size=0.00001, pip=0.0001, typical=0.0)
    assert spread_price_from_bar(bad_bar, zero) is None


def test_spread_points_non_finite_spread_is_infinite() -> None:
    assert math.isinf(spread_points(float("nan"), symbol="EURUSD"))
    assert math.isinf(spread_points(float("inf"), symbol="EURUSD"))


def test_rollover_window_wrapping_midnight() -> None:
    late = datetime(2026, 6, 16, 23, 30, tzinfo=UTC)
    early = datetime(2026, 6, 16, 0, 30, tzinfo=UTC)
    midday = datetime(2026, 6, 16, 12, 0, tzinfo=UTC)
    assert is_rollover_blackout(
        late, symbol="EURUSD", start_hour_utc=23, end_hour_utc=1
    )
    assert is_rollover_blackout(
        early, symbol="EURUSD", start_hour_utc=23, end_hour_utc=1
    )
    assert not is_rollover_blackout(
        midday, symbol="EURUSD", start_hour_utc=23, end_hour_utc=1
    )


def _mr(**kw: object) -> ZScoreMeanReversionStrategy:
    return ZScoreMeanReversionStrategy(
        strategy_id="MR",
        symbol="AUDCAD",
        **kw,  # type: ignore[arg-type]
    )


def _ctx(bars: list[Bar], symbol: str = "AUDCAD") -> StrategyContext:
    return StrategyContext(symbol=symbol, timeframe=Timeframe.H4, bars=bars)


def _spike_series(n: int = 40, spike: float = 1.08) -> list[float]:
    closes = [1.0 + 0.0001 * i for i in range(n)]
    closes[-1] = spike
    return closes


def test_mr_rejects_non_positive_or_non_finite_z_entry() -> None:
    for bad in (0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="z_entry"):
            _mr(z_entry=bad)


def test_mr_ignores_other_symbols_short_history_and_flat_prices() -> None:
    strat = _mr()
    bars = _bars("AUDCAD", _spike_series())
    assert strat.generate_signal(_ctx(bars, "GBPAUD")) is None
    assert strat.generate_signal(_ctx(bars[:10])) is None
    flat = _bars("AUDCAD", [1.0] * 40, flat=True)
    assert strat.generate_signal(_ctx(flat)) is None


def test_mr_fades_downside_extreme_and_holds_same_direction() -> None:
    strat = _mr()
    closes = _spike_series(spike=0.92)
    sig = strat.generate_signal(_ctx(_bars("AUDCAD", closes)))
    assert sig is not None and sig.direction == 1
    again = strat.generate_signal(_ctx(_bars("AUDCAD", [*closes, 0.92])))
    assert again is None


def test_mr_time_stop_emits_flat_signal() -> None:
    strat = _mr(max_hold_bars=2)
    closes = _spike_series()
    first = strat.generate_signal(_ctx(_bars("AUDCAD", closes)))
    assert first is not None and first.direction == -1
    strat.generate_signal(_ctx(_bars("AUDCAD", [*closes, 1.004])))
    stop = strat.generate_signal(_ctx(_bars("AUDCAD", [*closes, 1.004, 1.0041])))
    assert stop is not None
    assert stop.direction == 0
    assert stop.tag == "mr_time_stop"


def test_mr_returns_none_inside_entry_band() -> None:
    strat = _mr()
    closes = [1.0 + 0.0001 * i for i in range(40)]
    assert strat.generate_signal(_ctx(_bars("AUDCAD", closes))) is None

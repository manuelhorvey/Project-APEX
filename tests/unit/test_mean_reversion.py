"""Unit tests for AUDCAD/GBPAUD H4 z-score mean-reversion diversifiers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from apex.domain import Bar, Timeframe
from apex.strategies import (
    StrategyContext,
    ZScoreMeanReversionStrategy,
    build_mr_diversifier_strategies,
)
from apex.strategies.mean_reversion import (
    AUDCAD_H4_MR_STRATEGY_ID,
    GBPAUD_H4_MR_STRATEGY_ID,
)


def _trend_then_spike(symbol: str, n: int = 40) -> list[Bar]:
    start = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    bars: list[Bar] = []
    px = 1.0
    for i in range(n):
        px = 1.0 + 0.0001 * i
        if i == n - 1:
            px = 1.08
        bars.append(
            Bar(
                symbol=symbol,
                timeframe=Timeframe.H4,
                timestamp=start + timedelta(hours=4 * i),
                open=px,
                high=px + 0.002,
                low=px - 0.002,
                close=px,
                volume=10.0,
            )
        )
    return bars


@pytest.mark.unit
def test_mr_diversifier_ids_and_symbols() -> None:
    strategies = build_mr_diversifier_strategies()
    ids = {strategy.metadata.strategy_id for strategy in strategies}
    assert ids == {AUDCAD_H4_MR_STRATEGY_ID, GBPAUD_H4_MR_STRATEGY_ID}
    symbols = {strategy.metadata.symbols[0] for strategy in strategies}
    assert symbols == {"AUDCAD", "GBPAUD"}


@pytest.mark.unit
def test_zscore_strategy_fades_upside_extreme() -> None:
    strategy = ZScoreMeanReversionStrategy(
        strategy_id=AUDCAD_H4_MR_STRATEGY_ID,
        symbol="AUDCAD",
    )
    bars = _trend_then_spike("AUDCAD")
    signal = strategy.generate_signal(
        StrategyContext(symbol="AUDCAD", timeframe=Timeframe.H4, bars=bars)
    )
    assert signal is not None
    assert signal.direction == -1
    assert signal.stop_distance is not None and signal.stop_distance > 0.0
    assert signal.target_distance == pytest.approx(signal.stop_distance * 2.5)


@pytest.mark.failure
def test_zscore_strategy_rejects_invalid_params() -> None:
    with pytest.raises(ValueError, match="window"):
        ZScoreMeanReversionStrategy(
            strategy_id="X",
            symbol="AUDCAD",
            window=1,
        )

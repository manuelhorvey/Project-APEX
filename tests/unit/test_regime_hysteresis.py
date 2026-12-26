"""Unit tests for volatility-axis hysteresis and contraction telemetry."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import pytest

from apex.domain import Bar, Timeframe
from apex.regimes import CausalTrendVolRegimeClassifier, RegimeLabel, RegimeState


def _vol_oscillation_bars(n: int = 220) -> list[Bar]:
    start = datetime(2024, 1, 1, 0, 0, tzinfo=UTC)
    bars: list[Bar] = []
    price = 100.0
    for i in range(n):
        # Keep realized vol hovering near a slowly drifting median.
        amp = 0.35 + 0.04 * math.sin(i / 3.0)
        step = amp * (1.0 if i % 2 == 0 else -1.0)
        price = max(10.0, price + step)
        bars.append(
            Bar(
                symbol="EURUSD",
                timeframe=Timeframe.H4,
                timestamp=start + timedelta(hours=4 * i),
                open=price - 0.05,
                high=price + amp,
                low=max(1.0, price - amp),
                close=price,
                volume=10.0,
            )
        )
    return bars


def _vol_flips(states: tuple[RegimeState, ...]) -> int:
    flags: list[bool] = []
    for state in states:
        flag = state.features.get("vol_axis_high")
        if flag is None:
            continue
        flags.append(flag >= 0.5)
    flips = 0
    for idx in range(1, len(flags)):
        if flags[idx] != flags[idx - 1]:
            flips += 1
    return flips


@pytest.mark.unit
def test_default_hysteresis_band_is_zero_and_backward_compatible() -> None:
    bars = _vol_oscillation_bars()
    baseline = CausalTrendVolRegimeClassifier()
    explicit = CausalTrendVolRegimeClassifier(hysteresis_band=0.0)
    left = baseline.classify_series(bars)
    right = explicit.classify_series(bars)
    assert [state.label for state in left] == [state.label for state in right]
    assert baseline.classify(bars) == explicit.classify(bars)


@pytest.mark.unit
def test_hysteresis_reduces_volatility_axis_whipsaw() -> None:
    bars = _vol_oscillation_bars()
    raw = CausalTrendVolRegimeClassifier(hysteresis_band=0.0).classify_series(bars)
    held = CausalTrendVolRegimeClassifier(hysteresis_band=0.15).classify_series(bars)
    assert _vol_flips(held) <= _vol_flips(raw)
    assert _vol_flips(held) < _vol_flips(raw) or _vol_flips(raw) == 0


@pytest.mark.unit
def test_trend_axis_labels_remain_available_as_telemetry_only() -> None:
    bars = _vol_oscillation_bars()
    state = CausalTrendVolRegimeClassifier(hysteresis_band=0.15).classify(bars)
    assert "trend_score" in state.features
    assert "rv20" in state.features
    assert "vol_contraction" in state.features
    assert state.label in {
        RegimeLabel.TRENDING_LOW_VOL,
        RegimeLabel.TRENDING_HIGH_VOL,
        RegimeLabel.RANGING_LOW_VOL,
        RegimeLabel.RANGING_HIGH_VOL,
        RegimeLabel.STRESS,
        RegimeLabel.UNKNOWN,
    }


@pytest.mark.failure
def test_negative_hysteresis_band_is_rejected() -> None:
    with pytest.raises(ValueError, match="hysteresis_band"):
        CausalTrendVolRegimeClassifier(hysteresis_band=-0.01)

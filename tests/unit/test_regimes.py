"""Unit, causality, and failure-mode tests for ``apex.regimes``."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import pytest

from apex.domain import Bar, DataQualityError, Timeframe
from apex.observability import MetricsRegistry
from apex.regimes import (
    CausalTrendVolRegimeClassifier,
    RegimeLabel,
    from_research_regime_code,
    to_research_regime_code,
)


def _synthetic_bars(n: int, *, spike_last: bool = False) -> list[Bar]:
    start = datetime(2024, 1, 1, 0, 0, tzinfo=UTC)
    bars: list[Bar] = []
    price = 100.0
    for i in range(n):
        # Alternate quiet ranging and trending phases with varying volatility
        phase = (i // 40) % 4
        if phase == 0:
            step = 0.05 * math.sin(i)
            rng = 0.3
        elif phase == 1:
            step = 0.6
            rng = 0.4
        elif phase == 2:
            step = 1.2 * (1.0 if i % 2 == 0 else -1.0)
            rng = 2.0
        else:
            step = -0.9
            rng = 1.8
        if spike_last and i >= n - 15:
            step = 6.0 * (1.0 if i % 2 == 0 else -1.0)
            rng = 8.0
        price = max(10.0, price + step)
        bars.append(
            Bar(
                symbol="BTCUSD",
                timeframe=Timeframe.D1,
                timestamp=start + timedelta(days=i),
                open=price - 0.1,
                high=price + rng,
                low=max(1.0, price - rng),
                close=price,
                volume=100.0,
            )
        )
    return bars


@pytest.mark.unit
def test_regime_code_roundtrip() -> None:
    for label in RegimeLabel:
        code = to_research_regime_code(label)
        assert from_research_regime_code(code) is label
    assert from_research_regime_code("NON_EXISTENT") is RegimeLabel.UNKNOWN


@pytest.mark.unit
def test_regime_classifier_warmup_and_classification() -> None:
    metrics = MetricsRegistry()
    clf = CausalTrendVolRegimeClassifier(metrics=metrics)
    bars = _synthetic_bars(220)

    # Short history -> UNKNOWN with 0 confidence
    early = clf.classify(bars[:30])
    assert early.label is RegimeLabel.UNKNOWN
    assert early.confidence == 0.0

    # Full history -> classified into one of the 4 canonical states
    states = clf.classify_series(bars)
    assert len(states) == len(bars)
    valid_labels = {
        RegimeLabel.TRENDING_LOW_VOL,
        RegimeLabel.TRENDING_HIGH_VOL,
        RegimeLabel.RANGING_LOW_VOL,
        RegimeLabel.RANGING_HIGH_VOL,
    }
    late_labels = {s.label for s in states[120:]}
    assert late_labels.issubset(valid_labels)
    assert len(late_labels) >= 2
    assert 0.0 <= states[-1].confidence <= 1.0
    assert "trend_score" in states[-1].features
    assert "rv20" in states[-1].features

    # Stress detection when enabled
    stress_clf = CausalTrendVolRegimeClassifier(stress_vol_multiplier=2.0)
    stress_state = stress_clf.classify(_synthetic_bars(220, spike_last=True))
    assert stress_state.label is RegimeLabel.STRESS


@pytest.mark.unit
def test_regime_classifier_strict_no_lookahead() -> None:
    bars = _synthetic_bars(200)
    clf = CausalTrendVolRegimeClassifier(shift_by_one=True, unknown_when_unready=False)
    cutoff = 150
    mutated = list(bars)
    for i in range(cutoff, len(mutated)):
        b = mutated[i]
        mutated[i] = Bar(
            symbol=b.symbol,
            timeframe=b.timeframe,
            timestamp=b.timestamp,
            open=b.open * 3.0,
            high=b.high * 4.0,
            low=b.low * 0.5,
            close=b.close * 3.5,
        )

    s_orig = clf.classify_series(bars)
    s_mut = clf.classify_series(mutated)
    # Every state at index <= cutoff only sees bars strictly < cutoff
    for i in range(cutoff + 1):
        assert s_orig[i] == s_mut[i]
    # Also verify classify(bars[:cutoff]) equals classify_series(bars)[cutoff - 1]
    assert clf.classify(bars[:cutoff]) == s_orig[cutoff - 1]


@pytest.mark.failure
def test_regime_classifier_rejects_bad_bars_and_params() -> None:
    with pytest.raises(ValueError, match="positive"):
        CausalTrendVolRegimeClassifier(atr_window=0)
    clf = CausalTrendVolRegimeClassifier()
    with pytest.raises(DataQualityError, match="empty"):
        clf.classify([])
    b0 = _synthetic_bars(2)
    dup_ts = [b0[0], b0[0]]
    with pytest.raises(DataQualityError, match="strictly increasing"):
        clf.classify(dup_ts)

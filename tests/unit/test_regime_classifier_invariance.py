"""Numerical invariance, cache safety, and causality for the regime classifier."""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from types import MappingProxyType

import pytest

from apex.domain import Bar, DataQualityError, Timeframe
from apex.regimes import CausalTrendVolRegimeClassifier, RegimeLabel, RegimeState

_FLOAT_ATOL = 1e-12
_INVARIANCE_BARS = 3000


def _synthetic_bars(
    n: int,
    *,
    symbol: str = "BTCUSD",
    timeframe: Timeframe = Timeframe.M15,
    seed_shift: float = 0.0,
) -> list[Bar]:
    start = datetime(2024, 1, 1, 0, 0, tzinfo=UTC)
    bars: list[Bar] = []
    price = 100.0 + seed_shift
    step_delta = (
        timedelta(minutes=15) if timeframe is Timeframe.M15 else timedelta(days=1)
    )
    for i in range(n):
        phase = (i // 40) % 4
        if phase == 0:
            step = 0.05 * math.sin(i + seed_shift)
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
        price = max(10.0, price + step)
        bars.append(
            Bar(
                symbol=symbol,
                timeframe=timeframe,
                timestamp=start + step_delta * i,
                open=price - 0.1,
                high=price + rng,
                low=max(1.0, price - rng),
                close=price,
                volume=100.0,
            )
        )
    return bars


def _ref_rolling_mean(
    values: Sequence[float], window: int, min_periods: int
) -> list[float | None]:
    out: list[float | None] = []
    for i in range(len(values)):
        start = max(0, i - window + 1)
        chunk = values[start : i + 1]
        if len(chunk) < min_periods:
            out.append(None)
        else:
            out.append(sum(chunk) / float(len(chunk)))
    return out


def _ref_rolling_std_ddof1(
    values: Sequence[float], window: int, min_periods: int
) -> list[float | None]:
    out: list[float | None] = []
    for i in range(len(values)):
        start = max(0, i - window + 1)
        chunk = values[start : i + 1]
        if len(chunk) < max(2, min_periods):
            out.append(None)
        else:
            out.append(statistics.stdev(chunk))
    return out


def _ref_rolling_median_optional(
    values: Sequence[float | None], window: int, min_periods: int
) -> list[float | None]:
    out: list[float | None] = []
    for i in range(len(values)):
        start = max(0, i - window + 1)
        valid = [v for v in values[start : i + 1] if v is not None and math.isfinite(v)]
        if len(valid) < min_periods:
            out.append(None)
        else:
            out.append(float(statistics.median(valid)))
    return out


def _reference_classify_series(
    bars: Sequence[Bar],
    *,
    hysteresis_band: float = 0.0,
    shift_by_one: bool = False,
    stress_vol_multiplier: float | None = None,
    unknown_when_unready: bool = True,
) -> tuple[RegimeState, ...]:
    """Full-history reference using the pre-optimization rolling statistics."""
    atr_window = 20
    atr_min_periods = 10
    fast_sma = 20
    fast_min_periods = 10
    slow_sma = 60
    slow_min_periods = 20
    vol_window = 20
    vol_min_periods = 10
    median_window = 252
    median_min_periods = 60

    closes = [b.close for b in bars]
    n = len(bars)
    rets: list[float] = [0.0]
    tr: list[float] = [bars[0].high - bars[0].low]
    for i in range(1, n):
        prev_c = closes[i - 1]
        rets.append((closes[i] / prev_c - 1.0) if prev_c != 0.0 else 0.0)
        hi = bars[i].high
        lo = bars[i].low
        tr.append(max(hi - lo, abs(hi - prev_c), abs(lo - prev_c)))

    atr20 = _ref_rolling_mean(tr, atr_window, atr_min_periods)
    sma20 = _ref_rolling_mean(closes, fast_sma, fast_min_periods)
    sma60 = _ref_rolling_mean(closes, slow_sma, slow_min_periods)

    trend_score: list[float | None] = []
    for s20, s60, a20 in zip(sma20, sma60, atr20, strict=True):
        if s20 is None or s60 is None or a20 is None or a20 == 0.0:
            trend_score.append(None)
        else:
            trend_score.append(abs(s20 - s60) / a20)

    trend_med = _ref_rolling_median_optional(
        trend_score, median_window, median_min_periods
    )
    rv20 = _ref_rolling_std_ddof1(rets, vol_window, vol_min_periods)
    rv_med = _ref_rolling_median_optional(rv20, median_window, median_min_periods)

    def vol_axis_high(
        rv_val: float | None, rm_val: float | None, prev_hvol: bool | None
    ) -> bool:
        if rv_val is None or rm_val is None:
            return False
        raw_high = rv_val > rm_val
        if hysteresis_band <= 0.0 or prev_hvol is None or rm_val <= 0.0:
            return raw_high
        if prev_hvol:
            return rv_val >= rm_val * (1.0 - hysteresis_band)
        return rv_val > rm_val * (1.0 + hysteresis_band)

    prev_hvol: bool | None = None
    states: list[RegimeState] = []
    for i, bar in enumerate(bars):
        feat_idx = i - 1 if shift_by_one else i
        if feat_idx < 0:
            label = (
                RegimeLabel.UNKNOWN
                if unknown_when_unready
                else RegimeLabel.RANGING_LOW_VOL
            )
            states.append(
                RegimeState(
                    symbol=bar.symbol,
                    timeframe=bar.timeframe,
                    timestamp=bar.timestamp,
                    label=label,
                    confidence=0.0,
                    features=MappingProxyType({}),
                )
            )
            continue

        ts_val = trend_score[feat_idx]
        tm_val = trend_med[feat_idx]
        rv_val = rv20[feat_idx]
        rm_val = rv_med[feat_idx]
        a_val = atr20[feat_idx]
        feats: dict[str, float] = {}
        if ts_val is not None:
            feats["trend_score"] = ts_val
        if tm_val is not None:
            feats["trend_median"] = tm_val
        if rv_val is not None:
            feats["rv20"] = rv_val
        if rm_val is not None:
            feats["rv_median"] = rm_val
        if a_val is not None:
            feats["atr20"] = a_val

        ready = (
            ts_val is not None
            and tm_val is not None
            and rv_val is not None
            and rm_val is not None
        )
        if not ready and unknown_when_unready:
            states.append(
                RegimeState(
                    symbol=bar.symbol,
                    timeframe=bar.timeframe,
                    timestamp=bar.timestamp,
                    label=RegimeLabel.UNKNOWN,
                    confidence=0.0,
                    features=MappingProxyType(feats),
                )
            )
            continue

        is_trend = ts_val is not None and tm_val is not None and ts_val > tm_val
        is_hvol = vol_axis_high(rv_val, rm_val, prev_hvol)
        if rv_val is not None:
            feats["vol_axis_high"] = 1.0 if is_hvol else 0.0
            if rm_val is not None:
                feats["vol_contraction"] = 0.0 if is_hvol else 1.0

        if (
            stress_vol_multiplier is not None
            and rv_val is not None
            and rm_val is not None
            and rm_val > 0.0
            and rv_val >= stress_vol_multiplier * rm_val
        ):
            label = RegimeLabel.STRESS
        elif is_trend and is_hvol:
            label = RegimeLabel.TRENDING_HIGH_VOL
        elif is_trend:
            label = RegimeLabel.TRENDING_LOW_VOL
        elif is_hvol:
            label = RegimeLabel.RANGING_HIGH_VOL
        else:
            label = RegimeLabel.RANGING_LOW_VOL

        confidence = 0.0
        if ready and tm_val is not None and rm_val is not None:
            t_margin = abs(ts_val - tm_val) / max(tm_val, 1e-12)  # type: ignore[operator]
            v_margin = abs(rv_val - rm_val) / max(rm_val, 1e-12)  # type: ignore[operator]
            confidence = min(1.0, 0.5 * (min(1.0, t_margin) + min(1.0, v_margin)))

        state = RegimeState(
            symbol=bar.symbol,
            timeframe=bar.timeframe,
            timestamp=bar.timestamp,
            label=label,
            confidence=confidence,
            features=MappingProxyType(feats),
        )
        high_flag = state.features.get("vol_axis_high")
        if high_flag is not None:
            prev_hvol = high_flag >= 0.5
        states.append(state)
    return tuple(states)


def _assert_states_match(
    actual: Sequence[RegimeState], expected: Sequence[RegimeState]
) -> None:
    assert len(actual) == len(expected)
    label_mismatches = 0
    max_diff = 0.0
    for got, want in zip(actual, expected, strict=True):
        if got.label is not want.label:
            label_mismatches += 1
        assert got.symbol == want.symbol
        assert got.timeframe == want.timeframe
        assert got.timestamp == want.timestamp
        max_diff = max(max_diff, abs(got.confidence - want.confidence))
        assert set(got.features) == set(want.features)
        for key, want_val in want.features.items():
            max_diff = max(max_diff, abs(got.features[key] - want_val))
    assert label_mismatches == 0
    assert max_diff <= _FLOAT_ATOL


@pytest.mark.unit
@pytest.mark.parametrize("hysteresis_band", [0.0, 0.15])
def test_optimized_classifier_matches_full_history_reference(
    hysteresis_band: float,
) -> None:
    bars = _synthetic_bars(_INVARIANCE_BARS)
    reference = _reference_classify_series(bars, hysteresis_band=hysteresis_band)
    optimized = CausalTrendVolRegimeClassifier(
        hysteresis_band=hysteresis_band
    ).classify_series(bars)
    _assert_states_match(optimized, reference)
    assert [state.label for state in optimized] == [state.label for state in reference]


@pytest.mark.unit
@pytest.mark.parametrize("hysteresis_band", [0.0, 0.15])
def test_incremental_classify_matches_reference_on_growing_history(
    hysteresis_band: float,
) -> None:
    bars = _synthetic_bars(800)
    clf = CausalTrendVolRegimeClassifier(hysteresis_band=hysteresis_band)
    for end in range(1, len(bars) + 1, 7):
        prefix = bars[:end]
        expected = _reference_classify_series(prefix, hysteresis_band=hysteresis_band)[
            -1
        ]
        got = clf.classify(prefix)
        _assert_states_match((got,), (expected,))
    last = clf.classify(bars)
    expected_last = _reference_classify_series(bars, hysteresis_band=hysteresis_band)[
        -1
    ]
    _assert_states_match((last,), (expected_last,))


@pytest.mark.unit
def test_shift_by_one_and_stress_match_reference() -> None:
    bars = _synthetic_bars(600)
    shifted = CausalTrendVolRegimeClassifier(
        shift_by_one=True, unknown_when_unready=False, hysteresis_band=0.15
    ).classify_series(bars)
    _assert_states_match(
        shifted,
        _reference_classify_series(
            bars,
            hysteresis_band=0.15,
            shift_by_one=True,
            unknown_when_unready=False,
        ),
    )
    stressed = CausalTrendVolRegimeClassifier(
        stress_vol_multiplier=2.0
    ).classify_series(bars)
    _assert_states_match(
        stressed,
        _reference_classify_series(bars, stress_vol_multiplier=2.0),
    )


@pytest.mark.unit
def test_cache_handles_prefix_reset_slide_mutation_and_symbols() -> None:
    bars = _synthetic_bars(400)
    other = _synthetic_bars(400, symbol="ETHUSD", seed_shift=3.0)
    clf = CausalTrendVolRegimeClassifier(hysteresis_band=0.15)

    full = clf.classify_series(bars)
    prefix = clf.classify(bars[:120])
    _assert_states_match((prefix,), (full[119],))

    # Exact duplicate call must stay causal and identical.
    _assert_states_match((clf.classify(bars),), (full[-1],))

    # Sliding window is not a prefix extension and must rebuild.
    slid = bars[50:300]
    slid_state = clf.classify(slid)
    fresh = CausalTrendVolRegimeClassifier(hysteresis_band=0.15).classify(slid)
    _assert_states_match((slid_state,), (fresh,))

    # Reset to a disjoint later slice.
    reset = bars[200:]
    reset_state = clf.classify(reset)
    fresh_reset = CausalTrendVolRegimeClassifier(hysteresis_band=0.15).classify(reset)
    _assert_states_match((reset_state,), (fresh_reset,))

    mutated = list(bars)
    last = mutated[-1]
    mutated[-1] = Bar(
        symbol=last.symbol,
        timeframe=last.timeframe,
        timestamp=last.timestamp,
        open=last.open,
        high=last.high * 1.5,
        low=last.low,
        close=last.close * 1.25,
        volume=last.volume,
    )
    mutated_state = clf.classify(mutated)
    fresh_mut = CausalTrendVolRegimeClassifier(hysteresis_band=0.15).classify(mutated)
    _assert_states_match((mutated_state,), (fresh_mut,))
    assert mutated_state.timestamp == bars[-1].timestamp

    # Interleaved symbols must not leak cache state across books.
    btc_state = clf.classify(bars)
    eth_state = clf.classify(other)
    _assert_states_match(
        (btc_state,),
        (CausalTrendVolRegimeClassifier(hysteresis_band=0.15).classify(bars),),
    )
    _assert_states_match(
        (eth_state,),
        (CausalTrendVolRegimeClassifier(hysteresis_band=0.15).classify(other),),
    )


@pytest.mark.unit
def test_classify_series_prefix_after_longer_cache() -> None:
    bars = _synthetic_bars(360)
    clf = CausalTrendVolRegimeClassifier(hysteresis_band=0.0)
    full = clf.classify_series(bars)
    prefix_states = clf.classify_series(bars[:180])
    _assert_states_match(prefix_states, full[:180])


@pytest.mark.failure
def test_invalid_histories_do_not_poison_cache() -> None:
    bars = _synthetic_bars(80)
    clf = CausalTrendVolRegimeClassifier()
    baseline = clf.classify(bars)
    with pytest.raises(DataQualityError, match="empty"):
        clf.classify([])
    with pytest.raises(DataQualityError, match="strictly increasing"):
        clf.classify([bars[0], bars[0]])
    with pytest.raises(DataQualityError, match="strictly increasing"):
        clf.classify([bars[1], bars[0]])
    recovered = clf.classify(bars)
    _assert_states_match((recovered,), (baseline,))


@pytest.mark.unit
def test_long_history_classify_matches_series_tail() -> None:
    """5,000-bar smoke: cached classify equals the causal series tail."""
    bars = _synthetic_bars(5000)
    clf = CausalTrendVolRegimeClassifier(hysteresis_band=0.15)
    series = clf.classify_series(bars)
    tail = clf.classify(bars)
    _assert_states_match((tail,), (series[-1],))
    _assert_states_match((clf.classify(bars[:500]),), (series[499],))

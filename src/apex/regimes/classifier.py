"""Causal Q07-style trend/range x volatility market-regime classifier (Layer 3).

Port of the strictly causal 4-state regime baseline from
``research/gate3c/selection/stage1_generate_components.py``.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType

from apex.domain import Bar, DataQualityError, Timeframe
from apex.observability import MetricsRegistry, get_logger
from apex.regimes.interfaces import RegimeLabel, RegimeState

__all__ = [
    "CausalTrendVolRegimeClassifier",
    "from_research_regime_code",
    "to_research_regime_code",
]

LOGGER = get_logger("apex.regimes.classifier")

_BarFingerprint = tuple[str, Timeframe, datetime, float, float, float]
_CacheKey = tuple[str, Timeframe]

_LABEL_TO_RESEARCH: MappingProxyType[RegimeLabel, str] = MappingProxyType(
    {
        RegimeLabel.TRENDING_LOW_VOL: "TREND_LOWVOL",
        RegimeLabel.TRENDING_HIGH_VOL: "TREND_HIGHVOL",
        RegimeLabel.RANGING_LOW_VOL: "RANGE_LOWVOL",
        RegimeLabel.RANGING_HIGH_VOL: "RANGE_HIGHVOL",
        RegimeLabel.STRESS: "STRESS",
        RegimeLabel.UNKNOWN: "UNKNOWN",
    }
)

_RESEARCH_TO_LABEL: MappingProxyType[str, RegimeLabel] = MappingProxyType(
    {v: k for k, v in _LABEL_TO_RESEARCH.items()}
)


def to_research_regime_code(label: RegimeLabel) -> str:
    """Convert ``RegimeLabel`` to Gate 3C research code (e.g. TREND_LOWVOL)."""
    return _LABEL_TO_RESEARCH[label]


def from_research_regime_code(code: str) -> RegimeLabel:
    """Convert a Gate 3C research regime string to canonical ``RegimeLabel``."""
    return _RESEARCH_TO_LABEL.get(code.strip().upper(), RegimeLabel.UNKNOWN)


def _bar_fingerprint(bar: Bar) -> _BarFingerprint:
    return (bar.symbol, bar.timeframe, bar.timestamp, bar.high, bar.low, bar.close)


def _median_from_sorted(ordered: Sequence[float]) -> float:
    n = len(ordered)
    if n % 2 == 1:
        return float(ordered[n // 2])
    mid = n // 2
    return float((ordered[mid - 1] + ordered[mid]) / 2)


def _sample_stdev(chunk: Sequence[float]) -> float:
    """Two-pass sample standard deviation (ddof=1) in float64."""
    n = len(chunk)
    mean = sum(chunk) / float(n)
    var = sum((value - mean) ** 2 for value in chunk) / float(n - 1)
    return math.sqrt(var)


def _rolling_mean_at(
    values: Sequence[float], index: int, window: int, min_periods: int
) -> float | None:
    start = max(0, index - window + 1)
    chunk = values[start : index + 1]
    if len(chunk) < min_periods:
        return None
    return sum(chunk) / float(len(chunk))


def _rolling_std_at(
    values: Sequence[float], index: int, window: int, min_periods: int
) -> float | None:
    start = max(0, index - window + 1)
    chunk = values[start : index + 1]
    if len(chunk) < max(2, min_periods):
        return None
    return _sample_stdev(chunk)


def _rolling_median_optional(
    values: Sequence[float | None], window: int, min_periods: int
) -> list[float | None]:
    """Causal rolling median with an ordered window; matches ``statistics.median``."""
    out: list[float | None] = []
    ordered: list[float] = []
    for i, value in enumerate(values):
        if value is not None and math.isfinite(value):
            bisect.insort(ordered, value)
        drop_idx = i - window
        if drop_idx >= 0:
            dropped = values[drop_idx]
            if dropped is not None and math.isfinite(dropped):
                pos = bisect.bisect_left(ordered, dropped)
                del ordered[pos]
        if len(ordered) < min_periods:
            out.append(None)
        else:
            out.append(_median_from_sorted(ordered))
    return out


def _rolling_median_at(
    values: Sequence[float | None], index: int, window: int, min_periods: int
) -> float | None:
    start = max(0, index - window + 1)
    valid = [
        value
        for value in values[start : index + 1]
        if value is not None and math.isfinite(value)
    ]
    if len(valid) < min_periods:
        return None
    valid.sort()
    return _median_from_sorted(valid)


def _validate_bars(bars: Sequence[Bar]) -> None:
    if not bars:
        msg = "Cannot classify regime on empty bar sequence"
        raise DataQualityError(msg)
    prev_ts = bars[0].timestamp
    for idx in range(1, len(bars)):
        cur_ts = bars[idx].timestamp
        if cur_ts <= prev_ts:
            msg = f"Bars must have strictly increasing timestamps at index {idx}"
            raise DataQualityError(msg)
        prev_ts = cur_ts


def _true_range(bar: Bar, prev_close: float | None) -> float:
    if prev_close is None:
        return bar.high - bar.low
    return max(
        bar.high - bar.low, abs(bar.high - prev_close), abs(bar.low - prev_close)
    )


def _pct_return(close: float, prev_close: float | None) -> float:
    if prev_close is None:
        return 0.0
    return (close / prev_close - 1.0) if prev_close != 0.0 else 0.0


@dataclass
class _SeriesCache:
    """Per-symbol causal feature/state cache keyed by bar fingerprints."""

    fingerprints: list[_BarFingerprint] = field(default_factory=list)
    closes: list[float] = field(default_factory=list)
    rets: list[float] = field(default_factory=list)
    tr: list[float] = field(default_factory=list)
    atr20: list[float | None] = field(default_factory=list)
    sma_fast: list[float | None] = field(default_factory=list)
    sma_slow: list[float | None] = field(default_factory=list)
    trend_score: list[float | None] = field(default_factory=list)
    trend_med: list[float | None] = field(default_factory=list)
    rv20: list[float | None] = field(default_factory=list)
    rv_med: list[float | None] = field(default_factory=list)
    states: list[RegimeState] = field(default_factory=list)
    prev_hvol: bool | None = None


class CausalTrendVolRegimeClassifier:
    """Strictly causal 4-state (trend/range x low/high vol) regime classifier.

    Matches the Q07-style baseline in Gate 3C ``stage1_generate_components.py``:
    - ``trend_score = |SMA(fast) - SMA(slow)| / ATR(atr_window)`` vs trailing median
    - ``rv = rolling_std(pct_change(close), vol_window)`` vs trailing median
    - Optional ``shift_by_one=True`` uses features strictly at ``t - 1`` for bar ``t``
      decisions (exact Stage 1 parity). ``shift_by_one=False`` uses closed bar ``t``.

    Repeated ``classify`` / ``classify_series`` calls reuse a per-symbol cache when
    the incoming history is an exact match, a prefix, or a causal extension of the
    previously seen bars. Cold starts, sliding windows, resets, and mutated OHLC
    values rebuild from the provided sequence so cached state cannot leak lookahead
    or stale labels.
    """

    def __init__(
        self,
        *,
        atr_window: int = 20,
        atr_min_periods: int = 10,
        fast_sma: int = 20,
        fast_min_periods: int = 10,
        slow_sma: int = 60,
        slow_min_periods: int = 20,
        vol_window: int = 20,
        vol_min_periods: int = 10,
        median_window: int = 252,
        median_min_periods: int = 60,
        shift_by_one: bool = False,
        stress_vol_multiplier: float | None = None,
        unknown_when_unready: bool = True,
        hysteresis_band: float = 0.0,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        if min(atr_window, fast_sma, slow_sma, vol_window, median_window) <= 0:
            msg = "All regime window lengths must be positive"
            raise ValueError(msg)
        if hysteresis_band < 0.0 or not math.isfinite(hysteresis_band):
            msg = "hysteresis_band must be finite and >= 0"
            raise ValueError(msg)
        self._atr_window = atr_window
        self._atr_min_periods = atr_min_periods
        self._fast_sma = fast_sma
        self._fast_min_periods = fast_min_periods
        self._slow_sma = slow_sma
        self._slow_min_periods = slow_min_periods
        self._vol_window = vol_window
        self._vol_min_periods = vol_min_periods
        self._median_window = median_window
        self._median_min_periods = median_min_periods
        self._shift_by_one = shift_by_one
        self._stress_vol_multiplier = stress_vol_multiplier
        self._unknown_when_unready = unknown_when_unready
        self._hysteresis_band = float(hysteresis_band)
        self._metrics = metrics
        self._caches: dict[_CacheKey, _SeriesCache] = {}

    def _cache_key(self, bars: Sequence[Bar]) -> _CacheKey:
        first = bars[0]
        return (first.symbol, first.timeframe)

    def _trend_score_at(self, cache: _SeriesCache, index: int) -> float | None:
        s20 = cache.sma_fast[index]
        s60 = cache.sma_slow[index]
        a20 = cache.atr20[index]
        if s20 is None or s60 is None or a20 is None or a20 == 0.0:
            return None
        return abs(s20 - s60) / a20

    def _append_bar_features(self, cache: _SeriesCache, bar: Bar) -> None:
        prev_close = cache.closes[-1] if cache.closes else None
        cache.closes.append(bar.close)
        cache.rets.append(_pct_return(bar.close, prev_close))
        cache.tr.append(_true_range(bar, prev_close))
        index = len(cache.closes) - 1
        cache.atr20.append(
            _rolling_mean_at(cache.tr, index, self._atr_window, self._atr_min_periods)
        )
        cache.sma_fast.append(
            _rolling_mean_at(
                cache.closes, index, self._fast_sma, self._fast_min_periods
            )
        )
        cache.sma_slow.append(
            _rolling_mean_at(
                cache.closes, index, self._slow_sma, self._slow_min_periods
            )
        )
        cache.trend_score.append(self._trend_score_at(cache, index))
        cache.trend_med.append(
            _rolling_median_at(
                cache.trend_score,
                index,
                self._median_window,
                self._median_min_periods,
            )
        )
        cache.rv20.append(
            _rolling_std_at(cache.rets, index, self._vol_window, self._vol_min_periods)
        )
        cache.rv_med.append(
            _rolling_median_at(
                cache.rv20, index, self._median_window, self._median_min_periods
            )
        )

    def _append_state(self, cache: _SeriesCache, bar: Bar) -> None:
        index = len(cache.states)
        feat_idx = index - 1 if self._shift_by_one else index
        state = self._state_at(
            bar,
            feat_idx,
            cache.trend_score,
            cache.trend_med,
            cache.rv20,
            cache.rv_med,
            cache.atr20,
            prev_hvol=cache.prev_hvol,
        )
        high_flag = state.features.get("vol_axis_high")
        if high_flag is not None:
            cache.prev_hvol = high_flag >= 0.5
        cache.states.append(state)

    def _rebuild_cache(self, bars: Sequence[Bar]) -> _SeriesCache:
        cache = _SeriesCache()
        for i, bar in enumerate(bars):
            prev_close = cache.closes[-1] if cache.closes else None
            cache.fingerprints.append(_bar_fingerprint(bar))
            cache.closes.append(bar.close)
            cache.rets.append(_pct_return(bar.close, prev_close))
            cache.tr.append(_true_range(bar, prev_close))
            cache.atr20.append(
                _rolling_mean_at(cache.tr, i, self._atr_window, self._atr_min_periods)
            )
            cache.sma_fast.append(
                _rolling_mean_at(
                    cache.closes, i, self._fast_sma, self._fast_min_periods
                )
            )
            cache.sma_slow.append(
                _rolling_mean_at(
                    cache.closes, i, self._slow_sma, self._slow_min_periods
                )
            )
            cache.trend_score.append(self._trend_score_at(cache, i))
            cache.rv20.append(
                _rolling_std_at(cache.rets, i, self._vol_window, self._vol_min_periods)
            )
        cache.trend_med = _rolling_median_optional(
            cache.trend_score, self._median_window, self._median_min_periods
        )
        cache.rv_med = _rolling_median_optional(
            cache.rv20, self._median_window, self._median_min_periods
        )
        for bar in bars:
            self._append_state(cache, bar)
        self._caches[self._cache_key(bars)] = cache
        return cache

    def _extend_cache(self, cache: _SeriesCache, bars: Sequence[Bar]) -> None:
        for bar in bars[len(cache.fingerprints) :]:
            cache.fingerprints.append(_bar_fingerprint(bar))
            self._append_bar_features(cache, bar)
            self._append_state(cache, bar)

    def _resolve_cache(self, bars: Sequence[Bar]) -> _SeriesCache:
        fingerprints = [_bar_fingerprint(bar) for bar in bars]
        cached = self._caches.get(self._cache_key(bars))
        if cached is not None:
            cached_n = len(cached.fingerprints)
            new_n = len(fingerprints)
            if new_n == cached_n and fingerprints == cached.fingerprints:
                return cached
            if new_n > cached_n and fingerprints[:cached_n] == cached.fingerprints:
                self._extend_cache(cached, bars)
                return cached
            if new_n < cached_n and fingerprints == cached.fingerprints[:new_n]:
                return cached
        return self._rebuild_cache(bars)

    def _state_at(
        self,
        bar: Bar,
        feat_idx: int,
        trend_score: Sequence[float | None],
        trend_med: Sequence[float | None],
        rv20: Sequence[float | None],
        rv_med: Sequence[float | None],
        atr20: Sequence[float | None],
        *,
        prev_hvol: bool | None = None,
    ) -> RegimeState:
        if feat_idx < 0:
            label = (
                RegimeLabel.UNKNOWN
                if self._unknown_when_unready
                else RegimeLabel.RANGING_LOW_VOL
            )
            return RegimeState(
                symbol=bar.symbol,
                timeframe=bar.timeframe,
                timestamp=bar.timestamp,
                label=label,
                confidence=0.0,
                features=MappingProxyType({}),
            )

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
        if not ready and self._unknown_when_unready:
            return RegimeState(
                symbol=bar.symbol,
                timeframe=bar.timeframe,
                timestamp=bar.timestamp,
                label=RegimeLabel.UNKNOWN,
                confidence=0.0,
                features=MappingProxyType(feats),
            )

        is_trend = ts_val is not None and tm_val is not None and ts_val > tm_val
        is_hvol = self._vol_axis_high(rv_val, rm_val, prev_hvol=prev_hvol)
        if rv_val is not None:
            feats["vol_axis_high"] = 1.0 if is_hvol else 0.0
            if rm_val is not None:
                feats["vol_contraction"] = 0.0 if is_hvol else 1.0

        if (
            self._stress_vol_multiplier is not None
            and rv_val is not None
            and rm_val is not None
            and rm_val > 0.0
            and rv_val >= self._stress_vol_multiplier * rm_val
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

        return RegimeState(
            symbol=bar.symbol,
            timeframe=bar.timeframe,
            timestamp=bar.timestamp,
            label=label,
            confidence=confidence,
            features=MappingProxyType(feats),
        )

    def _vol_axis_high(
        self,
        rv_val: float | None,
        rm_val: float | None,
        *,
        prev_hvol: bool | None,
    ) -> bool:
        """Return the volatility-axis high/low state, optionally with hysteresis."""
        if rv_val is None or rm_val is None:
            return False
        raw_high = rv_val > rm_val
        band = self._hysteresis_band
        if band <= 0.0 or prev_hvol is None or rm_val <= 0.0:
            return raw_high
        if prev_hvol:
            return rv_val >= rm_val * (1.0 - band)
        return rv_val > rm_val * (1.0 + band)

    def classify(self, bars: Sequence[Bar]) -> RegimeState:
        """Classify the regime at the final bar ``t`` using only bars ``<= t``."""
        _validate_bars(bars)
        cache = self._resolve_cache(bars)
        state = cache.states[len(bars) - 1]
        if self._metrics is not None:
            self._metrics.inc("apex.regimes.classifications")
        return state

    def classify_series(self, bars: Sequence[Bar]) -> tuple[RegimeState, ...]:
        """Classify every bar ``t`` in ``bars`` strictly causally."""
        _validate_bars(bars)
        cache = self._resolve_cache(bars)
        states = tuple(cache.states[: len(bars)])
        if self._metrics is not None:
            self._metrics.inc("apex.regimes.classifications", float(len(states)))
        return states

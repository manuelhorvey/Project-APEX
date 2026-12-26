"""Causal Q07-style trend/range x volatility market-regime classifier (Layer 3).

Port of the strictly causal 4-state regime baseline from
``research/gate3c/selection/stage1_generate_components.py``.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from types import MappingProxyType

from apex.domain import Bar, DataQualityError
from apex.observability import MetricsRegistry, get_logger
from apex.regimes.interfaces import RegimeLabel, RegimeState

__all__ = [
    "CausalTrendVolRegimeClassifier",
    "from_research_regime_code",
    "to_research_regime_code",
]

LOGGER = get_logger("apex.regimes.classifier")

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


def _rolling_mean(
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


def _rolling_std_ddof1(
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


def _rolling_median_optional(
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


class CausalTrendVolRegimeClassifier:
    """Strictly causal 4-state (trend/range x low/high vol) regime classifier.

    Matches the Q07-style baseline in Gate 3C ``stage1_generate_components.py``:
    - ``trend_score = |SMA(fast) - SMA(slow)| / ATR(atr_window)`` vs trailing median
    - ``rv = rolling_std(pct_change(close), vol_window)`` vs trailing median
    - Optional ``shift_by_one=True`` uses features strictly at ``t - 1`` for bar ``t``
      decisions (exact Stage 1 parity). ``shift_by_one=False`` uses closed bar ``t``.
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

    def _compute_series_features(
        self, bars: Sequence[Bar]
    ) -> tuple[
        list[float | None],
        list[float | None],
        list[float | None],
        list[float | None],
        list[float | None],
    ]:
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

        atr20 = _rolling_mean(tr, self._atr_window, self._atr_min_periods)
        sma20 = _rolling_mean(closes, self._fast_sma, self._fast_min_periods)
        sma60 = _rolling_mean(closes, self._slow_sma, self._slow_min_periods)

        trend_score: list[float | None] = []
        for s20, s60, a20 in zip(sma20, sma60, atr20, strict=True):
            if s20 is None or s60 is None or a20 is None or a20 == 0.0:
                trend_score.append(None)
            else:
                trend_score.append(abs(s20 - s60) / a20)

        trend_med = _rolling_median_optional(
            trend_score, self._median_window, self._median_min_periods
        )
        rv20 = _rolling_std_ddof1(rets, self._vol_window, self._vol_min_periods)
        rv_med = _rolling_median_optional(
            rv20, self._median_window, self._median_min_periods
        )
        return trend_score, trend_med, rv20, rv_med, atr20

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

    def _states_for_series(
        self,
        bars: Sequence[Bar],
        trend_score: Sequence[float | None],
        trend_med: Sequence[float | None],
        rv20: Sequence[float | None],
        rv_med: Sequence[float | None],
        atr20: Sequence[float | None],
    ) -> tuple[RegimeState, ...]:
        prev_hvol: bool | None = None
        states: list[RegimeState] = []
        for i in range(len(bars)):
            feat_idx = i - 1 if self._shift_by_one else i
            state = self._state_at(
                bars[i],
                feat_idx,
                trend_score,
                trend_med,
                rv20,
                rv_med,
                atr20,
                prev_hvol=prev_hvol,
            )
            high_flag = state.features.get("vol_axis_high")
            if high_flag is not None:
                prev_hvol = high_flag >= 0.5
            states.append(state)
        return tuple(states)

    def classify(self, bars: Sequence[Bar]) -> RegimeState:
        """Classify the regime at the final bar ``t`` using only bars ``<= t``."""
        _validate_bars(bars)
        trend_score, trend_med, rv20, rv_med, atr20 = self._compute_series_features(
            bars
        )
        states = self._states_for_series(
            bars, trend_score, trend_med, rv20, rv_med, atr20
        )
        state = states[-1]
        if self._metrics is not None:
            self._metrics.inc("apex.regimes.classifications")
        return state

    def classify_series(self, bars: Sequence[Bar]) -> tuple[RegimeState, ...]:
        """Classify every bar ``t`` in ``bars`` strictly causally."""
        _validate_bars(bars)
        trend_score, trend_med, rv20, rv_med, atr20 = self._compute_series_features(
            bars
        )
        states = self._states_for_series(
            bars, trend_score, trend_med, rv20, rv_med, atr20
        )
        if self._metrics is not None:
            self._metrics.inc("apex.regimes.classifications", float(len(states)))
        return states

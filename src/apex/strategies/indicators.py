"""Pure-Python causal technical indicator helpers for ``apex.strategies``.

All functions operate strictly on the provided sequence of closed bars (up to
and including bar ``t``) and return finite floats or ``0.0`` when insufficient
history is available. Zero third-party array dependencies.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from apex.domain import Bar

__all__ = [
    "atr",
    "atr_short_window",
    "percentile_linear",
    "sma_closes",
]


def atr(bars: Sequence[Bar], period: int = 14) -> float:
    """Compute simple moving average of True Range over the last ``period`` bars.

    Requires at least ``period + 1`` bars (matching ``calc_atr14``, ``_atr``,
    ``_atr_fast``, and ``strategies_btc.atr``). Returns ``0.0`` when history is
    too short or non-finite.
    """
    n = len(bars)
    if period <= 0 or n < period + 1:
        return 0.0
    total = 0.0
    start = n - period
    for i in range(start, n):
        hi = bars[i].high
        lo = bars[i].low
        prev_c = bars[i - 1].close
        tr = max(hi - lo, abs(hi - prev_c), abs(lo - prev_c))
        total += tr
    val = total / float(period)
    return val if math.isfinite(val) and val > 0.0 else 0.0


def atr_short_window(bars: Sequence[Bar], period: int = 14) -> float:
    """Compute True Range mean over ``min(len(bars) - 1, period)`` bars.

    Matches ``apexlive.registry._atr`` which accepts ``len(bars) >= 2`` and
    averages the available tail up to ``period`` bars.
    """
    n = len(bars)
    if period <= 0 or n < 2:
        return 0.0
    count = min(n - 1, period)
    start = n - count
    total = 0.0
    for i in range(start, n):
        hi = bars[i].high
        lo = bars[i].low
        prev_c = bars[i - 1].close
        tr = max(hi - lo, abs(hi - prev_c), abs(lo - prev_c))
        total += tr
    val = total / float(count)
    return val if math.isfinite(val) and val > 0.0 else 0.0


def sma_closes(bars: Sequence[Bar], period: int) -> float:
    """Compute simple moving average of close prices over the last ``period`` bars."""
    if period <= 0 or len(bars) < period:
        return 0.0
    total = 0.0
    for bar in bars[-period:]:
        total += bar.close
    val = total / float(period)
    return val if math.isfinite(val) else 0.0


def percentile_linear(values: Sequence[float], q: float) -> float:
    """Compute the ``q``-th percentile (0..100) using linear interpolation.

    Matches ``numpy.percentile(values, q, method="linear")`` exactly.
    """
    if not values:
        msg = "Cannot compute percentile of empty sequence"
        raise ValueError(msg)
    if not 0.0 <= q <= 100.0:
        msg = f"Percentile q must be in [0, 100], got {q}"
        raise ValueError(msg)
    ordered = sorted(values)
    n = len(ordered)
    if n == 1:
        return ordered[0]
    pos = (q / 100.0) * (n - 1)
    lo_idx = math.floor(pos)
    hi_idx = math.ceil(pos)
    if lo_idx == hi_idx:
        return ordered[lo_idx]
    frac = pos - lo_idx
    return ordered[lo_idx] + frac * (ordered[hi_idx] - ordered[lo_idx])

"""Date-window and true-resolution trimming for Exness bar series."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from apex.domain import Bar

TIMEFRAME_SECONDS: dict[str, int] = {
    "M15": 15 * 60,
    "H1": 60 * 60,
    "H4": 4 * 60 * 60,
    "D1": 24 * 60 * 60,
}

DAILY_SECONDS = 24 * 60 * 60
INTRADAY_TIMEFRAMES = frozenset({"M15", "H1", "H4"})


@dataclass(frozen=True, slots=True)
class SeriesWindow:
    """Filtered bar series plus trim accounting."""

    bars: tuple[Bar, ...]
    raw_bar_count: int
    trimmed_bars: int
    date_filtered_bars: int
    effective_start_ts: str | None
    effective_end_ts: str | None
    resolution_trim_applied: bool
    detected_prefix_step_seconds: float | None


def apply_series_window(
    bars: tuple[Bar, ...],
    *,
    timeframe: str,
    start_date: datetime | None,
    end_date: datetime | None,
    trim_to_true_resolution: bool,
) -> SeriesWindow:
    """Trim a daily-bar prefix, then apply optional start/end dates."""
    raw_count = len(bars)
    working = bars
    prefix_step: float | None = None
    resolution_applied = False
    trimmed = 0
    if trim_to_true_resolution and timeframe in INTRADAY_TIMEFRAMES and working:
        start_index, prefix_step = detect_true_resolution_index(working, timeframe)
        if start_index > 0:
            working = working[start_index:]
            trimmed = start_index
            resolution_applied = True
    dated, date_filtered = filter_bars_by_date(working, start_date, end_date)
    effective_start = dated[0].timestamp.isoformat() if dated else None
    effective_end = dated[-1].timestamp.isoformat() if dated else None
    return SeriesWindow(
        bars=dated,
        raw_bar_count=raw_count,
        trimmed_bars=trimmed,
        date_filtered_bars=date_filtered,
        effective_start_ts=effective_start,
        effective_end_ts=effective_end,
        resolution_trim_applied=resolution_applied,
        detected_prefix_step_seconds=prefix_step,
    )


def filter_bars_by_date(
    bars: tuple[Bar, ...],
    start_date: datetime | None,
    end_date: datetime | None,
) -> tuple[tuple[Bar, ...], int]:
    """Keep bars whose timestamps fall inside the inclusive window."""
    kept: list[Bar] = []
    for bar in bars:
        ts = bar.timestamp
        if start_date is not None and ts < start_date:
            continue
        if end_date is not None and ts > end_date:
            continue
        kept.append(bar)
    return tuple(kept), len(bars) - len(kept)


def detect_true_resolution_index(
    bars: tuple[Bar, ...], timeframe: str
) -> tuple[int, float | None]:
    """Return the first index of true intraday spacing, if a daily prefix exists."""
    if len(bars) < 8:
        return 0, None
    expected = TIMEFRAME_SECONDS.get(timeframe)
    if expected is None or timeframe not in INTRADAY_TIMEFRAMES:
        return 0, None
    deltas = [
        (bars[i].timestamp - bars[i - 1].timestamp).total_seconds()
        for i in range(1, len(bars))
    ]
    prefix_end = 0
    for index, delta in enumerate(deltas):
        if _looks_daily(delta):
            prefix_end = index + 1
            continue
        if prefix_end == 0:
            return 0, None
        break
    if prefix_end <= 0:
        return 0, None
    prefix_deltas = deltas[:prefix_end]
    prefix_step = float(median(prefix_deltas)) if prefix_deltas else None
    suffix = deltas[prefix_end:]
    if not suffix:
        return 0, prefix_step
    suffix_step = _modal_step(suffix)
    if suffix_step is None:
        return 0, prefix_step
    if suffix_step > expected * 1.75:
        return 0, prefix_step
    if prefix_step is not None and prefix_step < DAILY_SECONDS * 0.75:
        return 0, prefix_step
    return prefix_end, prefix_step


def _looks_daily(delta_seconds: float) -> bool:
    if delta_seconds <= 0:
        return False
    days = delta_seconds / DAILY_SECONDS
    nearest = round(days)
    return nearest >= 1 and abs(delta_seconds - nearest * DAILY_SECONDS) <= 3 * 3600


def _modal_step(deltas: list[float]) -> float | None:
    positive = [delta for delta in deltas if delta > 0]
    if not positive:
        return None
    rounded = [round(delta / 60.0) * 60.0 for delta in positive]
    counts = Counter(rounded)
    step, _count = counts.most_common(1)[0]
    return float(step)


def bar_holding_days(opened_at: datetime, closed_at: datetime) -> int:
    """Return overnight holding days, minimum 0."""
    delta = closed_at.date() - opened_at.date()
    return max(0, delta.days)


def timeframe_delta(timeframe: str) -> timedelta:
    """Return the nominal bar duration for `timeframe`."""
    seconds = TIMEFRAME_SECONDS.get(timeframe, 3600)
    return timedelta(seconds=seconds)

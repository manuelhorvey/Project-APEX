"""Fail-closed data-quality validation and blocking gate.

Ports `apexlive/feed.py` blocking DQ behaviour with structured reason codes,
session-aware gap detection, staleness checks, and observability hooks.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from apex.data.interfaces import DataQualityReport
from apex.data.sessions import (
    SessionSchedule,
    is_expected_closure_gap,
    is_market_closed_for_staleness,
)
from apex.data.timeframes import get_timeframe_spec
from apex.domain import Bar, DataQualityError, Timeframe
from apex.observability import MetricsRegistry, get_logger

__all__ = [
    "DQ_BAD_OHLC",
    "DQ_CLOCK_SKEW",
    "DQ_DUPLICATE_TIMESTAMPS",
    "DQ_EMPTY_BARS",
    "DQ_FEED_UNHEALTHY",
    "DQ_GAP_OPEN_MARKET",
    "DQ_OUT_OF_ORDER",
    "DQ_STALE_FEED",
    "BarGap",
    "BarValidationResult",
    "FailClosedDataQualityGate",
    "assert_data_healthy",
    "is_bar_ohlc_valid",
    "validate_bars",
]

DQ_EMPTY_BARS = "DQ_EMPTY_BARS"
DQ_FEED_UNHEALTHY = "DQ_FEED_UNHEALTHY"
DQ_BAD_OHLC = "DQ_BAD_OHLC"
DQ_CLOCK_SKEW = "DQ_CLOCK_SKEW"
DQ_GAP_OPEN_MARKET = "DQ_GAP_OPEN_MARKET"
DQ_STALE_FEED = "DQ_STALE_FEED"
DQ_DUPLICATE_TIMESTAMPS = "DQ_DUPLICATE_TIMESTAMPS"
DQ_OUT_OF_ORDER = "DQ_OUT_OF_ORDER"

_LOGGER = get_logger("apex.data.quality")


@dataclass(frozen=True, slots=True)
class BarGap:
    """Detected missing-bar interval between consecutive bars."""

    prev_open_time: datetime
    next_open_time: datetime
    missing_bars: int
    expected_closure: bool = False


@dataclass(frozen=True, slots=True)
class BarValidationResult:
    """Summary returned by `validate_bars`."""

    cleaned_bars: tuple[Bar, ...]
    duplicates_removed: int
    invalid_ohlc_count: int
    gaps: tuple[BarGap, ...]
    open_market_gaps: tuple[BarGap, ...]


def is_bar_ohlc_valid(bar: Bar) -> bool:
    """Return True iff a bar satisfies all finite, positive OHLCV invariants."""
    vals = (bar.open, bar.high, bar.low, bar.close, bar.volume)
    return (
        all(math.isfinite(v) for v in vals)
        and bar.open > 0.0
        and bar.low > 0.0
        and bar.high >= max(bar.open, bar.close)
        and bar.low <= min(bar.open, bar.close)
        and bar.volume >= 0.0
        and (bar.spread is None or (math.isfinite(bar.spread) and bar.spread >= 0.0))
    )


def validate_bars(
    bars: Sequence[Bar],
    timeframe: Timeframe,
    *,
    schedule: SessionSchedule | None = None,
) -> BarValidationResult:
    """Deduplicate, sort, validate OHLCV invariants, and classify gaps."""
    spec = get_timeframe_spec(timeframe)
    if not bars:
        return BarValidationResult(
            cleaned_bars=(),
            duplicates_removed=0,
            invalid_ohlc_count=0,
            gaps=(),
            open_market_gaps=(),
        )

    by_ts: dict[datetime, Bar] = {}
    duplicates = 0
    invalid = 0
    for bar in bars:
        if not is_bar_ohlc_valid(bar):
            invalid += 1
            continue
        ts_utc = bar.timestamp.astimezone(UTC)
        if ts_utc in by_ts:
            duplicates += 1
        by_ts[ts_utc] = bar

    cleaned = tuple(by_ts[ts] for ts in sorted(by_ts))
    step_s = spec.duration_seconds
    all_gaps: list[BarGap] = []
    open_gaps: list[BarGap] = []

    for prev, curr in itertools.pairwise(cleaned):
        delta_s = round(
            (
                curr.timestamp.astimezone(UTC) - prev.timestamp.astimezone(UTC)
            ).total_seconds()
        )
        if delta_s > step_s:
            missing = max(1, (delta_s // step_s) - 1)
            expected = is_expected_closure_gap(
                curr.symbol,
                prev.timestamp,
                curr.timestamp,
                schedule=schedule,
            )
            gap = BarGap(
                prev_open_time=prev.timestamp,
                next_open_time=curr.timestamp,
                missing_bars=missing,
                expected_closure=expected,
            )
            all_gaps.append(gap)
            if not expected:
                open_gaps.append(gap)

    return BarValidationResult(
        cleaned_bars=cleaned,
        duplicates_removed=duplicates,
        invalid_ohlc_count=invalid,
        gaps=tuple(all_gaps),
        open_market_gaps=tuple(open_gaps),
    )


class FailClosedDataQualityGate:
    """Fail-closed `DataQualityGate` matching `apexlive` blocking DQ semantics.

    Any failed check produces `is_healthy=False` with explicit machine-readable
    reason codes (`DQ_*`). Callers should block downstream decisions or invoke
    `assert_data_healthy(report)`.
    """

    def __init__(
        self,
        *,
        max_allowed_skew_ms: float = 10_000.0,
        max_staleness_mult: float = 2.0,
        min_staleness_seconds: float = 1_800.0,
        session_schedules: dict[str, SessionSchedule] | None = None,
        metrics: MetricsRegistry | None = None,
        default_symbol: str = "UNKNOWN",
        default_timeframe: Timeframe = Timeframe.H1,
    ) -> None:
        self._max_allowed_skew_ms = max_allowed_skew_ms
        self._max_staleness_mult = max_staleness_mult
        self._min_staleness_seconds = min_staleness_seconds
        self._session_schedules = {
            k.upper(): v for k, v in (session_schedules or {}).items()
        }
        self._metrics = metrics
        self._default_symbol = default_symbol
        self._default_timeframe = default_timeframe

    def evaluate(
        self,
        bars: Sequence[Bar],
        now: datetime,
        *,
        clock_skew_ms: float = 0.0,
        feed_healthy: bool = True,
        check_staleness: bool = True,
        market_closed: bool | None = None,
        symbol: str | None = None,
        timeframe: Timeframe | None = None,
    ) -> DataQualityReport:
        """Assess bar freshness, continuity, clock skew, feed health, and OHLC."""
        now_utc = now.replace(tzinfo=UTC) if now.tzinfo is None else now.astimezone(UTC)
        resolved_symbol = (
            symbol.upper()
            if symbol
            else (bars[0].symbol.upper() if bars else self._default_symbol)
        )
        resolved_tf = (
            timeframe
            if timeframe is not None
            else (bars[0].timeframe if bars else self._default_timeframe)
        )
        spec = get_timeframe_spec(resolved_tf)
        step_s = spec.duration_seconds
        sched = self._session_schedules.get(resolved_symbol)

        reasons: list[str] = []

        if not feed_healthy:
            reasons.append(DQ_FEED_UNHEALTHY)

        if abs(clock_skew_ms) > self._max_allowed_skew_ms:
            reasons.append(DQ_CLOCK_SKEW)

        if not bars:
            reasons.append(DQ_EMPTY_BARS)
            report = DataQualityReport(
                symbol=resolved_symbol,
                timeframe=resolved_tf,
                checked_at=now_utc,
                is_healthy=False,
                stale_seconds=float("inf"),
                gap_count=0,
                reasons=tuple(reasons),
            )
            self._record_metrics(report)
            return report

        if _has_duplicate_timestamps(bars):
            reasons.append(DQ_DUPLICATE_TIMESTAMPS)
        if _has_out_of_order_timestamps(bars):
            reasons.append(DQ_OUT_OF_ORDER)

        validation = validate_bars(bars, resolved_tf, schedule=sched)
        if validation.invalid_ohlc_count > 0:
            reasons.append(DQ_BAD_OHLC)

        if validation.open_market_gaps:
            reasons.append(DQ_GAP_OPEN_MARKET)

        if not validation.cleaned_bars:
            if DQ_BAD_OHLC not in reasons:
                reasons.append(DQ_EMPTY_BARS)
            stale_seconds = float("inf")
        else:
            latest_bar = validation.cleaned_bars[-1]
            latest_close = latest_bar.timestamp.astimezone(UTC) + timedelta(
                seconds=step_s
            )
            stale_seconds = max(0.0, (now_utc - latest_close).total_seconds())
            is_closed = (
                market_closed
                if market_closed is not None
                else is_market_closed_for_staleness(
                    resolved_symbol,
                    now_utc,
                    latest_close,
                    schedule=sched,
                )
            )
            if check_staleness and not is_closed:
                max_age_s = max(
                    float(step_s) * self._max_staleness_mult,
                    self._min_staleness_seconds,
                )
                if stale_seconds > max_age_s:
                    reasons.append(DQ_STALE_FEED)

        is_healthy = len(reasons) == 0
        report = DataQualityReport(
            symbol=resolved_symbol,
            timeframe=resolved_tf,
            checked_at=now_utc,
            is_healthy=is_healthy,
            stale_seconds=stale_seconds,
            gap_count=len(validation.open_market_gaps),
            reasons=tuple(reasons),
        )
        self._record_metrics(report)
        if not is_healthy:
            _LOGGER.warning(
                "Data quality gate blocked decision",
                extra={
                    "extra_fields": {
                        "symbol": resolved_symbol,
                        "timeframe": resolved_tf.value,
                        "reasons": list(report.reasons),
                        "stale_seconds": round(stale_seconds, 2)
                        if math.isfinite(stale_seconds)
                        else "inf",
                        "gap_count": report.gap_count,
                        "clock_skew_ms": round(clock_skew_ms, 2),
                    }
                },
            )
        return report

    def _record_metrics(self, report: DataQualityReport) -> None:
        if self._metrics is None:
            return
        self._metrics.inc("apex.data.dq.evaluations")
        if report.is_healthy:
            self._metrics.inc("apex.data.dq.passed")
        else:
            self._metrics.inc("apex.data.dq.blocked")
            for code in report.reasons:
                self._metrics.inc(f"apex.data.dq.reason.{code.lower()}")
        if math.isfinite(report.stale_seconds):
            self._metrics.set_gauge("apex.data.dq.stale_seconds", report.stale_seconds)


def _has_duplicate_timestamps(bars: Sequence[Bar]) -> bool:
    """Return True when two or more bars share the same UTC timestamp."""
    seen: set[datetime] = set()
    for bar in bars:
        ts_utc = bar.timestamp.astimezone(UTC)
        if ts_utc in seen:
            return True
        seen.add(ts_utc)
    return False


def _has_out_of_order_timestamps(bars: Sequence[Bar]) -> bool:
    """Return True when consecutive bars are not strictly increasing in UTC."""
    prev: datetime | None = None
    for bar in bars:
        ts_utc = bar.timestamp.astimezone(UTC)
        if prev is not None and ts_utc < prev:
            return True
        prev = ts_utc
    return False


def assert_data_healthy(report: DataQualityReport) -> None:
    """Raise `DataQualityError` if a `DataQualityReport` is unhealthy."""
    if not report.is_healthy:
        reasons = ", ".join(report.reasons) or "UNKNOWN"
        msg = (
            f"Data quality gate blocked {report.symbol} {report.timeframe.value}: "
            f"{reasons}"
        )
        raise DataQualityError(msg)

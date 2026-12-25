"""Canonical timeframe metadata and nanosecond-UTC timestamp helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from apex.domain import DataQualityError, Timeframe

__all__ = [
    "NS_PER_SECOND",
    "TIMEFRAME_SPECS",
    "TimeframeSpec",
    "get_timeframe_spec",
    "normalize_timestamp_ns",
    "ns_to_utc_datetime",
    "parse_timeframe",
]

NS_PER_SECOND: int = 1_000_000_000
_NS_PER_MS: int = 1_000_000
_NS_PER_US: int = 1_000
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class TimeframeSpec:
    """Metadata for one canonical APEX timeframe."""

    timeframe: Timeframe
    binance_interval: str
    duration_seconds: int
    bars_per_year: int


TIMEFRAME_SPECS: dict[Timeframe, TimeframeSpec] = {
    Timeframe.M15: TimeframeSpec(
        timeframe=Timeframe.M15,
        binance_interval="15m",
        duration_seconds=900,
        bars_per_year=35_040,
    ),
    Timeframe.H1: TimeframeSpec(
        timeframe=Timeframe.H1,
        binance_interval="1h",
        duration_seconds=3_600,
        bars_per_year=8_760,
    ),
    Timeframe.H4: TimeframeSpec(
        timeframe=Timeframe.H4,
        binance_interval="4h",
        duration_seconds=14_400,
        bars_per_year=2_190,
    ),
    Timeframe.D1: TimeframeSpec(
        timeframe=Timeframe.D1,
        binance_interval="1d",
        duration_seconds=86_400,
        bars_per_year=365,
    ),
}


def parse_timeframe(value: str | Timeframe) -> Timeframe:
    """Normalize a string or enum into a canonical `Timeframe`."""
    if isinstance(value, Timeframe):
        return value
    upper = value.strip().upper()
    try:
        return Timeframe(upper)
    except ValueError as exc:
        supported = ", ".join(tf.value for tf in Timeframe)
        msg = f"Unsupported timeframe {value!r}; expected one of: {supported}"
        raise DataQualityError(msg) from exc


def get_timeframe_spec(value: str | Timeframe) -> TimeframeSpec:
    """Return canonical `TimeframeSpec` for a timeframe."""
    return TIMEFRAME_SPECS[parse_timeframe(value)]


def normalize_timestamp_ns(value: object) -> int:
    """Convert a datetime, ISO string, or Unix epoch into UTC nanoseconds.

    Supports mixed-resolution Parquet / feed sources (seconds, milliseconds,
    microseconds, or nanoseconds) and always produces an integer nanosecond
    timestamp in UTC, matching `apexbt.data.normalize_timestamps_utc_ns`.
    """
    if isinstance(value, datetime):
        dt = (
            value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        )
        delta = dt - _EPOCH
        whole_seconds = delta.days * 86_400 + delta.seconds
        return whole_seconds * NS_PER_SECOND + delta.microseconds * _NS_PER_US

    if isinstance(value, str):
        text = value.strip()
        if not text:
            msg = "Empty timestamp string cannot be normalized"
            raise DataQualityError(msg)
        if text.endswith("Z"):
            text = f"{text[:-1]}+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError as exc:
            msg = f"Invalid ISO-8601 timestamp: {value!r}"
            raise DataQualityError(msg) from exc
        return normalize_timestamp_ns(dt)

    if isinstance(value, bool):
        msg = f"Boolean value {value!r} is not a valid timestamp"
        raise DataQualityError(msg)

    if isinstance(value, (int, float)):
        num = float(value)
        abs_num = abs(num)
        # Heuristic matching epoch magnitudes:
        # >= 1e17 -> ns, >= 1e14 -> us, >= 1e11 -> ms, else seconds.
        if abs_num >= 1e17:
            return int(value)
        if abs_num >= 1e14:
            return round(num * _NS_PER_US)
        if abs_num >= 1e11:
            return round(num * _NS_PER_MS)
        return round(num * NS_PER_SECOND)

    msg = f"Unsupported timestamp type: {type(value).__name__}"
    raise DataQualityError(msg)


def ns_to_utc_datetime(timestamp_ns: int) -> datetime:
    """Convert a UTC nanosecond epoch integer to a timezone-aware UTC datetime."""
    seconds, rem_ns = divmod(timestamp_ns, NS_PER_SECOND)
    microseconds = rem_ns // _NS_PER_US
    return datetime.fromtimestamp(seconds, tz=UTC).replace(microsecond=microseconds)

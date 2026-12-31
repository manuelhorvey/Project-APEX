"""Market session calendars for gap and staleness classification."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from importlib.resources import files

__all__ = [
    "CRYPTO_24_7_SYMBOLS",
    "DEFAULT_FX_METALS_SCHEDULE",
    "EXNESS_METALS_SCHEDULE",
    "SessionSchedule",
    "is_bar_in_session",
    "is_expected_closure_gap",
    "is_market_closed_for_staleness",
    "resolve_broker_session_schedule",
]

CRYPTO_24_7_SYMBOLS: frozenset[str] = frozenset(
    {
        "BTCUSD",
        "BTCUSDT",
        "ETHUSD",
        "ETHUSDT",
    }
)

_DEFAULT_HOLIDAY_DAYS: frozenset[tuple[int, int]] = frozenset(
    {
        (12, 24),
        (12, 25),
        (12, 26),
        (12, 31),
        (1, 1),
        (1, 2),
    }
)


@dataclass(frozen=True, slots=True)
class SessionSchedule:
    """Broker trading-session calendar for an instrument class.

    Defaults match Exness / standard FX & metals UTC schedules verified in
    `research/live/src/apexlive/feed.py` and `monitor.py`.
    """

    trades_24_7: bool = False
    weekend_close_weekday: int = 4  # Friday
    weekend_close_hour_utc: int = 17
    weekend_reopen_sunday_hour_utc: int = 20
    weekend_reopen_monday_max_hour_utc: int = 4
    max_weekend_gap_hours: float = 60.0
    holiday_days: frozenset[tuple[int, int]] = _DEFAULT_HOLIDAY_DAYS
    max_holiday_gap_hours: float = 96.0
    session_close_hour_utc: int = 22
    session_reopen_sunday_hour_utc: int = 21
    allow_friday_close_boundary_bar: bool = False


DEFAULT_FX_METALS_SCHEDULE = SessionSchedule()

# Exness XAUUSD/XAGUSD H4/H1 bars emit UTC-aligned boundary bars at Friday 22:00 UTC
# (settlement/DST boundary) and Sunday 20:00 UTC (H4 bucket spanning reopen).
EXNESS_METALS_SCHEDULE = SessionSchedule(
    session_close_hour_utc=23,
    session_reopen_sunday_hour_utc=20,
    allow_friday_close_boundary_bar=True,
)

_METALS_SYMBOLS: frozenset[str] = frozenset({"XAUUSD", "XAGUSD", "XPTUSD", "XPDUSD"})


def _resolve_schedule(
    symbol: str,
    schedule: SessionSchedule | None,
) -> SessionSchedule:
    if schedule is not None:
        return schedule
    if symbol.upper() in CRYPTO_24_7_SYMBOLS:
        return SessionSchedule(trades_24_7=True)
    return DEFAULT_FX_METALS_SCHEDULE


_HOLIDAY_CALENDAR_NAME = "broker_holiday_calendar.json"


def _parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def load_broker_holiday_closures() -> tuple[dict[str, object], ...]:
    """Load the committed broker holiday/session closure calendar."""
    raw = (
        files("apex.data").joinpath(_HOLIDAY_CALENDAR_NAME).read_text(encoding="utf-8")
    )
    payload = json.loads(raw)
    closures = payload.get("closures", [])
    if not isinstance(closures, list):
        return ()
    return tuple(item for item in closures if isinstance(item, dict))


def _calendar_closure_matches(
    symbol: str,
    prev_open: datetime,
    curr_open: datetime,
    bar_duration: timedelta,
) -> bool:
    """Return True when a gap is exactly one listed broker closure.

    The previous bar must open at or after the listed close, and the next bar
    must open inside the listed reopen window. Gaps that start before the
    closure, or resume after the reopen window, stay unexplained.
    """
    sym = symbol.strip().upper()
    prev_u = prev_open.astimezone(UTC)
    curr_u = curr_open.astimezone(UTC)
    for item in load_broker_holiday_closures():
        symbols = item.get("symbols", [])
        if not isinstance(symbols, list) or sym not in {
            str(x).upper() for x in symbols
        }:
            continue
        closed_from = _parse_utc(str(item["closed_from_utc"]))
        reopen_from = _parse_utc(str(item["reopen_from_utc"]))
        reopen_until = _parse_utc(str(item["reopen_until_utc"]))
        if prev_u < closed_from or prev_u >= reopen_from:
            continue
        if curr_u < reopen_from or curr_u > reopen_until:
            continue
        if prev_u + bar_duration < closed_from:
            continue
        return True
    return False


def is_within_listed_closure(
    symbol: str,
    now_utc: datetime,
    last_bar_open: datetime | None = None,
) -> bool:
    """Return True when now is inside a listed closure and the last bar is from it."""
    sym = symbol.strip().upper()
    now = now_utc.astimezone(UTC)
    for item in load_broker_holiday_closures():
        symbols = item.get("symbols", [])
        if not isinstance(symbols, list) or sym not in {
            str(x).upper() for x in symbols
        }:
            continue
        closed_from = _parse_utc(str(item["closed_from_utc"]))
        reopen_until = _parse_utc(str(item["reopen_until_utc"]))
        if not (closed_from <= now <= reopen_until):
            continue
        if last_bar_open is None:
            return True
        last_u = last_bar_open.astimezone(UTC)
        if (
            closed_from - timedelta(hours=4)
            <= last_u
            < _parse_utc(str(item["reopen_from_utc"]))
        ):
            return True
    return False


def is_expected_closure_gap(
    symbol: str,
    prev_open: datetime,
    curr_open: datetime,
    *,
    schedule: SessionSchedule | None = None,
) -> bool:
    """Return True only when a gap matches a normal weekend or holiday closure."""
    sched = _resolve_schedule(symbol, schedule)
    if sched.trades_24_7:
        return False

    prev_u = prev_open.astimezone(UTC)
    curr_u = curr_open.astimezone(UTC)
    delta_h = (curr_u - prev_u).total_seconds() / 3600.0
    if delta_h <= 0.0:
        return False

    # Normal FX/metals weekend closure: Fri >=17:00 -> Sun >=20:00 / Mon <=04:00 UTC
    if (
        prev_u.weekday() == sched.weekend_close_weekday
        and prev_u.hour >= sched.weekend_close_hour_utc
        and (
            (
                curr_u.weekday() == 6
                and curr_u.hour >= sched.weekend_reopen_sunday_hour_utc
            )
            or (
                curr_u.weekday() == 0
                and curr_u.hour <= sched.weekend_reopen_monday_max_hour_utc
            )
        )
        and delta_h <= sched.max_weekend_gap_hours
    ):
        return True

    # Christmas / New Year holiday closures (Dec 24-26 or Dec 31-Jan 2)
    if (
        (prev_u.month, prev_u.day) in sched.holiday_days
        and (curr_u.month, curr_u.day) in sched.holiday_days
        and delta_h <= sched.max_holiday_gap_hours
    ):
        return True

    # Committed broker holiday calendar, including closures that reopen on a
    # date outside the holiday-day list (for example Sunday 27 Dec 2026).
    return _calendar_closure_matches(symbol, prev_u, curr_u, timedelta(0))


def is_market_closed_for_staleness(
    symbol: str,
    now_utc: datetime,
    last_bar_close: datetime | None = None,
    *,
    schedule: SessionSchedule | None = None,
) -> bool:
    """Return True only during a genuine weekend or Dec 25 / Jan 1 closure.

    Matches the WP-04 audit fix in `apexlive/monitor.py`: a holiday day alone
    never hides a multi-day outage; when `last_bar_close` is supplied, it must
    originate from the immediately preceding pre-holiday session (< 2.5 days old).
    """
    sched = _resolve_schedule(symbol, schedule)
    if sched.trades_24_7:
        return False

    now = now_utc.astimezone(UTC)
    # Weekend window: Fri >= 21:00 UTC through Sun < 22:00 UTC
    if (
        (now.weekday() == 4 and now.hour >= 21)
        or now.weekday() == 5
        or (now.weekday() == 6 and now.hour < 22)
    ):
        return True

    if last_bar_close is None:
        return (now.month, now.day) in ((12, 25), (1, 1))

    last_close = last_bar_close.astimezone(UTC)
    age_s = (now - last_close).total_seconds()
    recent = 0.0 <= age_s <= 2.5 * 86_400.0
    holiday_today = (now.month, now.day) in ((12, 25), (1, 1))
    holiday_reopen = (now.month, now.day) in ((12, 26), (1, 2))
    holiday_last = (last_close.month, last_close.day) in (
        (12, 24),
        (12, 25),
        (12, 31),
        (1, 1),
    )
    if recent and holiday_last and (holiday_today or holiday_reopen):
        return True
    last_open = None if last_bar_close is None else last_close
    return is_within_listed_closure(symbol, now, last_open)


def resolve_broker_session_schedule(
    symbol: str,
    broker_name: str | None = None,
) -> SessionSchedule:
    """Resolve the broker-specific trading session schedule for `symbol`.

    Maps 24/7 crypto to continuous trading, Exness precious metals (XAUUSD/XAGUSD)
    to `EXNESS_METALS_SCHEDULE` (resolving Friday 22:00 UTC / Sunday 20:00 UTC H4
    boundary bars observed in WP-10), and standard FX/commodities to
    `DEFAULT_FX_METALS_SCHEDULE`.
    """
    sym = symbol.strip().upper()
    if sym in CRYPTO_24_7_SYMBOLS:
        return SessionSchedule(trades_24_7=True)
    broker_norm = (broker_name or "exness").strip().lower()
    if sym in _METALS_SYMBOLS and ("exness" in broker_norm or not broker_name):
        return EXNESS_METALS_SCHEDULE
    return DEFAULT_FX_METALS_SCHEDULE


def is_bar_in_session(
    symbol: str,
    bar_open_utc: datetime,
    *,
    bar_duration_hours: float = 0.0,
    schedule: SessionSchedule | None = None,
    broker_name: str | None = None,
) -> bool:
    """Return True if a bar at `bar_open_utc` overlaps an open trading session.

    When `bar_duration_hours > 0` (e.g. 4.0 for H4), a Sunday 20:00 UTC bar whose
    interval `[20:00, 24:00)` overlaps the Sunday reopen hour is treated as open.
    Saturday bars and deep Sunday-morning bars remain closed.
    """
    sched = (
        schedule
        if schedule is not None
        else resolve_broker_session_schedule(symbol, broker_name)
    )
    if sched.trades_24_7:
        return True

    ts = bar_open_utc.astimezone(UTC)
    wd = ts.weekday()
    if wd == 5:  # Saturday is always closed for non-24/7 symbols
        return False

    end_hour = float(ts.hour) + float(ts.minute) / 60.0 + max(0.0, bar_duration_hours)
    if wd == 6:  # Sunday
        if ts.hour >= sched.session_reopen_sunday_hour_utc:
            return True
        return (
            bar_duration_hours > 0.0 and end_hour > sched.session_reopen_sunday_hour_utc
        )

    if wd == 4:  # Friday
        if ts.hour < sched.session_close_hour_utc:
            return True
        return (
            sched.allow_friday_close_boundary_bar
            and ts.hour == sched.session_close_hour_utc
        )

    return True

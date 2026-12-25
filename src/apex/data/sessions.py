"""Market session calendars for gap and staleness classification."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

__all__ = [
    "CRYPTO_24_7_SYMBOLS",
    "DEFAULT_FX_METALS_SCHEDULE",
    "SessionSchedule",
    "is_expected_closure_gap",
    "is_market_closed_for_staleness",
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


DEFAULT_FX_METALS_SCHEDULE = SessionSchedule()


def _resolve_schedule(
    symbol: str,
    schedule: SessionSchedule | None,
) -> SessionSchedule:
    if schedule is not None:
        return schedule
    if symbol.upper() in CRYPTO_24_7_SYMBOLS:
        return SessionSchedule(trades_24_7=True)
    return DEFAULT_FX_METALS_SCHEDULE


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
    return (
        (prev_u.month, prev_u.day) in sched.holiday_days
        and (curr_u.month, curr_u.day) in sched.holiday_days
        and delta_h <= sched.max_holiday_gap_hours
    )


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
    return recent and holiday_last and (holiday_today or holiday_reopen)

"""Fetch the public ForexFactory weekly export into a verified local snapshot.

Only this module performs network refreshes. Runtime consumers read the local
file through the existing EconomicCalendarAdapter. Cached data is for local
trading use; it is not redistributed with the repository.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from apex.trade_management.calendar import (
    CALENDAR_SCHEMA_VERSION,
    PUBLIC_CALENDAR_SOURCE_ID,
    CalendarError,
    HttpCalendarFeed,
    ImpactLevel,
    calendar_content_sha256,
    classify_impact,
    event_relevant_to_symbol,
    normalize_calendar_timestamp,
    parse_calendar_snapshot,
    relevant_currencies_for_symbol,
)

FOREX_FACTORY_WEEKLY_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
DEFAULT_REFRESH_SECONDS = 4 * 60 * 60
MIN_REQUEST_SECONDS = 60 * 60
DEFAULT_CALENDAR_STALE_SECONDS = 24 * 60 * 60
_SOURCE_TZ = ZoneInfo("America/New_York")

CALENDAR_SYMBOLS: tuple[str, ...] = (
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "USDCHF",
    "AUDUSD",
    "NZDUSD",
    "USDCAD",
    "EURGBP",
    "EURJPY",
    "EURCHF",
    "EURAUD",
    "EURNZD",
    "EURCAD",
    "GBPJPY",
    "GBPCHF",
    "GBPAUD",
    "GBPCAD",
    "GBPNZD",
    "AUDJPY",
    "AUDCHF",
    "AUDCAD",
    "AUDNZD",
    "NZDJPY",
    "NZDCHF",
    "NZDCAD",
    "CADJPY",
    "CADCHF",
    "CHFJPY",
    "XAUUSD",
    "XAGUSD",
    "USOIL",
    "UKOIL",
    "XNGUSD",
    "BTCUSD",
    "ETHUSD",
    "US30",
    "US500",
    "USTEC",
    "DE30",
    "UK100",
    "JP225",
)

HttpGet = Callable[[str, float, Mapping[str, str]], object]


def default_calendar_snapshot_path() -> Path:
    """Resolve the shared local snapshot path for runtime, scalping and CLI."""
    override = os.environ.get("APEX_CALENDAR__SNAPSHOT_PATH", "").strip()
    if override:
        return Path(override).expanduser()
    if Path("/workspace").is_dir():
        return Path("/workspace/apex-calendar/snapshot.json")
    state = os.environ.get("XDG_STATE_HOME", "").strip()
    root = Path(state) if state else Path.home() / ".local" / "state"
    return root / "apex" / "calendar" / "snapshot.json"


def default_calendar_stale_seconds() -> float:
    """Resolve the default maximum snapshot age (24 hours)."""
    raw = os.environ.get("APEX_CALENDAR__STALE_AFTER_SECONDS", "").strip()
    if not raw:
        return float(DEFAULT_CALENDAR_STALE_SECONDS)
    try:
        value = float(raw)
    except ValueError as exc:
        raise CalendarError(
            "APEX_CALENDAR__STALE_AFTER_SECONDS must be a positive number"
        ) from exc
    if not math.isfinite(value) or value <= 0:
        raise CalendarError(
            "APEX_CALENDAR__STALE_AFTER_SECONDS must be a positive number"
        )
    return value


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _text(item: Mapping[str, object], key: str, index: int) -> str:
    value = item.get(key)
    if not isinstance(value, str) or not value.strip():
        raise CalendarError(f"ForexFactory event {index} has no valid {key}")
    return value.strip()


def _category(title: str, currency: str, impact: str) -> str:
    upper = title.upper()
    if impact.upper() == "HOLIDAY":
        return "HOLIDAY"
    if (
        currency == "USD"
        and "ADP" not in upper
        and ("NON-FARM" in upper or "NONFARM" in upper or upper == "NFP")
    ):
        return "NFP"
    if "CRUDE OIL INVENTORIES" in upper or "EIA CRUDE" in upper:
        return "EIA_CRUDE"
    if "NATURAL GAS STORAGE" in upper:
        return "EIA_NATGAS"
    if "OPEC" in upper:
        return "OPEC"
    if "FOMC" in upper or "FEDERAL FUNDS RATE" in upper:
        return "FOMC"
    if "CPI" in upper:
        return "CPI"
    if "PCE" in upper:
        return "PCE"
    if "GDP" in upper:
        return "GDP"
    return ""


def build_forexfactory_snapshot(
    payload: object, *, refreshed_at: datetime
) -> dict[str, object]:
    """Convert and validate a ForexFactory JSON export into canonical snapshot JSON."""
    fetched = normalize_calendar_timestamp(refreshed_at, field_name="refreshed_at")
    if not isinstance(payload, list) or not payload:
        raise CalendarError("ForexFactory calendar must be a non-empty JSON array")
    events: dict[str, dict[str, object]] = {}
    weeks: set[str] = set()
    for index, item in enumerate(payload):
        if not isinstance(item, Mapping):
            raise CalendarError(f"ForexFactory event {index} is not an object")
        title = _text(item, "title", index)
        currency = _text(item, "country", index).upper()
        if not currency.isalpha() or len(currency) != 3:
            raise CalendarError(
                f"ForexFactory event {index} has invalid currency {currency!r}"
            )
        scheduled = normalize_calendar_timestamp(
            item.get("date"), field_name=f"events[{index}].date"
        )
        # ForexFactory weekly exports run Sunday to Saturday, US Eastern time.
        day = scheduled.astimezone(_SOURCE_TZ).date()
        sunday = day - timedelta(days=(day.weekday() + 1) % 7)
        weeks.add(sunday.isoformat())
        raw_impact = item.get("impact")
        source_impact = raw_impact.strip() if isinstance(raw_impact, str) else ""
        # Bank holidays are liquidity notices, not scheduled macro releases.
        impact = (
            ImpactLevel.LOW
            if source_impact.upper() == "HOLIDAY"
            else classify_impact(raw_impact)
        )
        category = _category(title, currency, source_impact)
        if category == "NFP":
            impact = ImpactLevel.HIGH
        identity = f"{currency}|{title.upper()}|{scheduled.isoformat()}"
        event_id = "ff-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]
        event: dict[str, object] = {
            "event_id": event_id,
            "title": title,
            "currency": currency,
            "impact": impact.value,
            "scheduled_at": scheduled.isoformat(),
            "category": category,
            "source_id": PUBLIC_CALENDAR_SOURCE_ID,
            "source_impact": source_impact,
            "source_forecast": str(item.get("forecast") or ""),
            "source_previous": str(item.get("previous") or ""),
        }
        existing = events.get(event_id)
        if existing is not None and existing != event:
            raise CalendarError(f"conflicting duplicate ForexFactory event: {title}")
        events[event_id] = event

    if len(weeks) != 1:
        raise CalendarError("ForexFactory export contains events from multiple weeks")
    first_day = datetime.fromisoformat(next(iter(weeks))).date()
    coverage_start = datetime.combine(
        first_day, time.min, tzinfo=_SOURCE_TZ
    ).astimezone(UTC)
    coverage_end = datetime.combine(
        first_day + timedelta(days=7), time.min, tzinfo=_SOURCE_TZ
    ).astimezone(UTC)
    if not coverage_start <= fetched < coverage_end:
        raise CalendarError(
            "ForexFactory export is unavailable for the current week: "
            f"coverage {coverage_start.isoformat()} to {coverage_end.isoformat()}"
        )

    ordered = sorted(
        events.values(), key=lambda e: (str(e["scheduled_at"]), str(e["event_id"]))
    )
    snapshot: dict[str, object] = {
        "schema_version": CALENDAR_SCHEMA_VERSION,
        "source_id": PUBLIC_CALENDAR_SOURCE_ID,
        "source_url": FOREX_FACTORY_WEEKLY_URL,
        "refreshed_at": fetched.isoformat(),
        "coverage_start": coverage_start.isoformat(),
        "coverage_end": coverage_end.isoformat(),
        "events": ordered,
    }
    parsed = parse_calendar_snapshot(
        {**snapshot, "content_sha256": calendar_content_sha256(snapshot)}
    )
    for raw, event_obj in zip(ordered, parsed.events, strict=True):
        raw["affected_symbols"] = [
            symbol
            for symbol in CALENDAR_SYMBOLS
            if event_relevant_to_symbol(event_obj, symbol)
        ]
    snapshot["currency_symbols"] = {
        currency: [
            symbol
            for symbol in CALENDAR_SYMBOLS
            if currency == "ALL" or currency in relevant_currencies_for_symbol(symbol)
        ]
        for currency in sorted({str(e["currency"]) for e in ordered})
    }
    snapshot["content_sha256"] = calendar_content_sha256(snapshot)
    parse_calendar_snapshot(snapshot)
    return snapshot


def _atomic_write(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(
        payload, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False
    )
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def _refresh_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    with lock_path.open("a+b") as handle:
        if os.name == "nt":  # pragma: no cover - Windows deployment
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)  # type: ignore[attr-defined,unused-ignore]
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined,unused-ignore]
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise CalendarError("another calendar refresh is in progress") from exc
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@dataclass(frozen=True, slots=True)
class CalendarRefreshResult:
    """Outcome of a refresh; cached statuses mean no new data was downloaded."""

    path: Path
    status: str
    refreshed_at: datetime
    event_count: int
    content_sha256: str
    coverage_end: datetime

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-serialisable summary."""
        return {
            "path": str(self.path),
            "status": self.status,
            "refreshed_at": self.refreshed_at.isoformat(),
            "event_count": self.event_count,
            "content_sha256": self.content_sha256,
            "coverage_end": self.coverage_end.isoformat(),
        }


def calendar_cache_path(path: Path) -> Path:
    """Return the persistent download cache and rate-limit state path."""
    return path.with_name(path.name + ".cache.json")


def _load_cache(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    try:
        data: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CalendarError(
            f"calendar download cache is unreadable: {path}; "
            "wait at least one hour since the last download before removing it"
        ) from exc
    if not isinstance(data, dict):
        raise CalendarError(f"calendar download cache is malformed: {path}")
    return {str(k): v for k, v in data.items()}


def _cached_time(cache: Mapping[str, object], key: str) -> datetime | None:
    value = cache.get(key)
    if value is None:
        return None
    return normalize_calendar_timestamp(value, field_name=f"cache.{key}")


def refresh_calendar_snapshot(
    path: Path | None = None,
    *,
    refresh_seconds: float = DEFAULT_REFRESH_SECONDS,
    http_get: HttpGet | None = None,
    clock: Callable[[], datetime] = _utc_now,
) -> CalendarRefreshResult:
    """Refresh the local snapshot, respecting a persistent cache and rate limit.

    A failed download or invalid response never changes the previous data's
    refresh time. There is no option to bypass the rate limit.
    """
    if not math.isfinite(refresh_seconds) or refresh_seconds < MIN_REQUEST_SECONDS:
        raise CalendarError(
            f"calendar refresh interval must be at least {MIN_REQUEST_SECONDS} seconds"
        )
    target = (path or default_calendar_snapshot_path()).expanduser()
    cache_path = calendar_cache_path(target)

    def finish(status: str, snapshot: Mapping[str, object]) -> CalendarRefreshResult:
        parsed = parse_calendar_snapshot(snapshot)
        if parsed.coverage_end is None:
            raise CalendarError("calendar coverage is missing")
        return CalendarRefreshResult(
            path=target,
            status=status,
            refreshed_at=parsed.refreshed_at,
            event_count=len(parsed.events),
            content_sha256=str(snapshot["content_sha256"]),
            coverage_end=parsed.coverage_end,
        )

    try:
        with _refresh_lock(target):
            now = normalize_calendar_timestamp(clock(), field_name="now")
            cache = _load_cache(cache_path)
            attempted = _cached_time(cache, "last_attempt_at")
            fetched = _cached_time(cache, "fetched_at")
            cached: dict[str, object] | None = None
            if (
                fetched is not None
                and "payload" in cache
                and timedelta(0)
                <= now - fetched
                < timedelta(seconds=DEFAULT_CALENDAR_STALE_SECONDS)
            ):
                try:
                    candidate = build_forexfactory_snapshot(
                        cache["payload"], refreshed_at=fetched
                    )
                    end = normalize_calendar_timestamp(
                        candidate["coverage_end"], field_name="coverage_end"
                    )
                    if now + timedelta(minutes=30) < end:
                        cached = candidate
                except CalendarError:
                    cached = None

            if (
                cached is not None
                and fetched is not None
                and now - fetched < timedelta(seconds=refresh_seconds)
            ):
                _ensure_snapshot(target, cached)
                return finish("cached", cached)

            if attempted is not None and now - attempted < timedelta(
                seconds=MIN_REQUEST_SECONDS
            ):
                if cached is not None:
                    _ensure_snapshot(target, cached)
                    return finish("cached", cached)
                retry = attempted + timedelta(seconds=MIN_REQUEST_SECONDS)
                raise CalendarError(
                    "calendar source is unavailable; retry deferred until "
                    f"{retry.isoformat()} to respect the source rate limit"
                )

            # Persist the attempt first so crashes and failures also count.
            cache["last_attempt_at"] = now.isoformat()
            _atomic_write(cache_path, cache)
            feed = HttpCalendarFeed(
                FOREX_FACTORY_WEEKLY_URL, timeout_s=20.0, http_get=http_get
            )
            try:
                payload = feed.fetch_payload()
                received = normalize_calendar_timestamp(clock(), field_name="now")
                snapshot = build_forexfactory_snapshot(payload, refreshed_at=received)
            except CalendarError as exc:
                cache["last_error"] = str(exc)
                _atomic_write(cache_path, cache)
                if cached is not None:
                    _ensure_snapshot(target, cached)
                    return finish("cached_after_error", cached)
                raise

            _atomic_write(
                cache_path,
                {
                    "source_url": FOREX_FACTORY_WEEKLY_URL,
                    "last_attempt_at": now.isoformat(),
                    "fetched_at": received.isoformat(),
                    "payload": payload,
                    "last_error": None,
                },
            )
            _atomic_write(target, snapshot)
            return finish("refreshed", snapshot)
    except OSError as exc:
        raise CalendarError(f"unable to write calendar snapshot: {exc}") from exc


def _ensure_snapshot(target: Path, snapshot: Mapping[str, object]) -> None:
    """Restore a missing or altered snapshot from cache without changing its age."""
    expected = snapshot.get("content_sha256")
    try:
        current: object = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(current, dict) and current.get("content_sha256") == expected:
            parse_calendar_snapshot(current)
            return
    except (OSError, UnicodeError, json.JSONDecodeError, CalendarError):
        pass
    _atomic_write(target, snapshot)

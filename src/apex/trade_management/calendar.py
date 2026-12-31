"""Economic calendar adapter and fail-safe event-risk policy layer.

Layer 4 module (`apex.trade_management`). Loads only caller-supplied snapshots
or injected HTTP transports. Never fabricates events or release times, never
embeds API keys, and never unlocks live execution.

`NullCalendarProvider` and `StaticCalendarProvider` remain the deterministic
test/replay implementations in `apex.trade_management.types`.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from apex.domain import DataQualityError
from apex.trade_management.types import EventRiskWindow

__all__ = [
    "CALENDAR_SCHEMA_VERSION",
    "FAILSAFE_EVENT_ID",
    "CalendarError",
    "CalendarEvent",
    "CalendarFeed",
    "CalendarHealth",
    "CalendarHealthStatus",
    "CalendarSnapshot",
    "CompositeCalendarFeed",
    "CsvSnapshotFeed",
    "EconomicCalendarAdapter",
    "EventRiskPolicy",
    "FailSafeMode",
    "HttpCalendarFeed",
    "ImpactLevel",
    "InMemoryCalendarFeed",
    "JsonSnapshotFeed",
    "classify_impact",
    "event_relevant_to_symbol",
    "normalize_calendar_timestamp",
    "parse_calendar_snapshot",
    "relevant_currencies_for_symbol",
]

CALENDAR_SCHEMA_VERSION = "1.0.0"
FAILSAFE_EVENT_ID = "CALENDAR_FAILSAFE"

_ISO_Z_SUFFIX = "Z"
_FX_CURRENCIES: frozenset[str] = frozenset(
    {"AUD", "CAD", "CHF", "EUR", "GBP", "JPY", "NZD", "USD"}
)
_SYMBOL_ALIASES: dict[str, str] = {
    "USOIL": "WTI",
    "UKOIL": "BRENT",
    "XNGUSD": "NATGAS",
    "BTCUSDT": "BTCUSD",
    "XAUUSD247": "XAUUSD",
    "XTIUSD": "WTI",
    "XBRUSD": "BRENT",
    "ETHUSDT": "ETHUSD",
    "XAU": "XAUUSD",
    "XAG": "XAGUSD",
}
_METAL_SYMBOLS: frozenset[str] = frozenset({"XAUUSD", "XAGUSD"})
_OIL_SYMBOLS: frozenset[str] = frozenset({"WTI", "BRENT"})
_NATGAS_SYMBOLS: frozenset[str] = frozenset({"NATGAS"})
_BTC_SYMBOLS: frozenset[str] = frozenset({"BTCUSD", "ETHUSD"})
_INDEX_CURRENCIES: dict[str, frozenset[str]] = {
    "US30": frozenset({"USD"}),
    "US500": frozenset({"USD"}),
    "USTEC": frozenset({"USD"}),
    "NAS100": frozenset({"USD"}),
    "SPX500": frozenset({"USD"}),
    "DE30": frozenset({"EUR", "USD"}),
    "DE40": frozenset({"EUR", "USD"}),
    "GER40": frozenset({"EUR", "USD"}),
    "STOXX50": frozenset({"EUR", "USD"}),
    "UK100": frozenset({"GBP", "USD"}),
    "JP225": frozenset({"JPY", "USD"}),
    "AU200": frozenset({"AUD", "USD"}),
}
_ENERGY_CATEGORIES: frozenset[str] = frozenset(
    {
        "EIA_CRUDE",
        "EIA_NATGAS",
        "API_CRUDE",
        "OPEC",
        "OPEC_MEETING",
        "CRUDE_INVENTORIES",
        "NATGAS_STORAGE",
    }
)
_BTC_MACRO_CATEGORIES: frozenset[str] = frozenset(
    {
        "FOMC",
        "CPI",
        "NFP",
        "RATE",
        "INTEREST_RATE",
        "FED",
        "GDP",
        "PCE",
        "UNEMPLOYMENT",
        "NONFARM",
        "PAYROLLS",
    }
)
_BTC_TITLE_TOKENS: tuple[str, ...] = (
    "FOMC",
    "CPI",
    "NFP",
    "NONFARM",
    "NON-FARM",
    "PAYROLL",
    "INTEREST RATE",
    "FEDERAL FUNDS",
    "FED RATE",
    "PCE",
)
_IMPACT_ALIASES: dict[str, ImpactLevel] = {}


class CalendarError(DataQualityError):
    """Raised when a calendar feed fails a fail-closed quality gate."""


class ImpactLevel(StrEnum):
    """Canonical event-impact classification."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    UNKNOWN = "UNKNOWN"


_IMPACT_ALIASES.update(
    {
        "HIGH": ImpactLevel.HIGH,
        "H": ImpactLevel.HIGH,
        "3": ImpactLevel.HIGH,
        "RED": ImpactLevel.HIGH,
        "HIGH_IMPACT": ImpactLevel.HIGH,
        "MEDIUM": ImpactLevel.MEDIUM,
        "MED": ImpactLevel.MEDIUM,
        "M": ImpactLevel.MEDIUM,
        "2": ImpactLevel.MEDIUM,
        "ORANGE": ImpactLevel.MEDIUM,
        "MODERATE": ImpactLevel.MEDIUM,
        "LOW": ImpactLevel.LOW,
        "L": ImpactLevel.LOW,
        "1": ImpactLevel.LOW,
        "YELLOW": ImpactLevel.LOW,
        "UNKNOWN": ImpactLevel.UNKNOWN,
        "": ImpactLevel.UNKNOWN,
    }
)


class CalendarHealthStatus(StrEnum):
    """Calendar assessment status at evaluation time."""

    HEALTHY = "HEALTHY"
    MISSING = "MISSING"
    STALE = "STALE"
    MALFORMED = "MALFORMED"
    CONFLICT = "CONFLICT"
    UNAVAILABLE = "UNAVAILABLE"


class FailSafeMode(StrEnum):
    """Documented behaviour when event risk cannot be assessed."""

    TREAT_AS_ACTIVE = "TREAT_AS_ACTIVE"
    RAISE = "RAISE"


@dataclass(frozen=True, slots=True)
class CalendarEvent:
    """One scheduled calendar event with UTC-normalised release time."""

    event_id: str
    title: str
    currency: str
    scheduled_at: datetime
    impact: ImpactLevel
    country: str = ""
    category: str = ""
    actual: float | None = None
    forecast: float | None = None
    previous: float | None = None
    source_id: str = ""

    def __post_init__(self) -> None:
        if not self.event_id.strip():
            msg = "event_id must be non-empty"
            raise CalendarError(msg)
        if not self.title.strip():
            msg = "title must be non-empty"
            raise CalendarError(msg)
        if not self.currency.strip():
            msg = "currency must be non-empty"
            raise CalendarError(msg)
        if self.scheduled_at.tzinfo is None:
            msg = "scheduled_at must be timezone-aware (UTC)"
            raise CalendarError(msg)
        for name, value in (
            ("actual", self.actual),
            ("forecast", self.forecast),
            ("previous", self.previous),
        ):
            if value is not None and not math.isfinite(value):
                msg = f"{name} must be finite when present"
                raise CalendarError(msg)


@dataclass(frozen=True, slots=True)
class CalendarSnapshot:
    """Validated calendar snapshot with last-refresh metadata."""

    schema_version: str
    source_id: str
    refreshed_at: datetime
    events: tuple[CalendarEvent, ...]
    coverage_start: datetime | None = None
    coverage_end: datetime | None = None

    def __post_init__(self) -> None:
        if self.refreshed_at.tzinfo is None:
            msg = "refreshed_at must be timezone-aware (UTC)"
            raise CalendarError(msg)
        if not self.source_id.strip():
            msg = "source_id must be non-empty"
            raise CalendarError(msg)


@dataclass(frozen=True, slots=True)
class CalendarHealth:
    """Freshness and integrity assessment for the active calendar snapshot."""

    status: CalendarHealthStatus
    evaluated_at: datetime
    refreshed_at: datetime | None
    source_ids: tuple[str, ...]
    detail: str
    event_count: int = 0

    @property
    def is_healthy(self) -> bool:
        """Return True only when event risk can be assessed from a fresh snapshot."""
        return self.status is CalendarHealthStatus.HEALTHY


SurpriseHook = Callable[[CalendarEvent, datetime], bool]


@dataclass(frozen=True, slots=True)
class EventRiskPolicy:
    """Configurable pre/post windows, stale detection, and fail-safe behaviour."""

    high_pre: timedelta = timedelta(minutes=30)
    high_post: timedelta = timedelta(minutes=30)
    medium_pre: timedelta = timedelta(minutes=15)
    medium_post: timedelta = timedelta(minutes=15)
    include_medium: bool = True
    include_low: bool = False
    stale_after: timedelta = timedelta(hours=6)
    surprise_rel_threshold: float | None = 0.25
    surprise_abs_threshold: float | None = None
    surprise_extend: timedelta = timedelta(minutes=30)
    conflict_tolerance: timedelta = timedelta(minutes=1)
    fail_safe_mode: FailSafeMode = FailSafeMode.TREAT_AS_ACTIVE
    treat_unknown_as_high: bool = True
    surprise_hook: SurpriseHook | None = field(default=None, compare=False, hash=False)
    nfp_pre: timedelta | None = None
    nfp_post: timedelta | None = None

    def __post_init__(self) -> None:
        for name, value in (
            ("high_pre", self.high_pre),
            ("high_post", self.high_post),
            ("medium_pre", self.medium_pre),
            ("medium_post", self.medium_post),
            ("stale_after", self.stale_after),
            ("surprise_extend", self.surprise_extend),
            ("nfp_pre", self.nfp_pre or timedelta(0)),
            ("nfp_post", self.nfp_post or timedelta(0)),
            ("conflict_tolerance", self.conflict_tolerance),
        ):
            if value < timedelta(0):
                msg = f"{name} must be non-negative"
                raise CalendarError(msg)
        if self.stale_after <= timedelta(0):
            msg = "stale_after must be strictly positive"
            raise CalendarError(msg)
        rel = self.surprise_rel_threshold
        if rel is not None and (rel < 0 or not math.isfinite(rel)):
            msg = "surprise_rel_threshold must be finite and non-negative"
            raise CalendarError(msg)
        abs_thr = self.surprise_abs_threshold
        if abs_thr is not None and (abs_thr < 0 or not math.isfinite(abs_thr)):
            msg = "surprise_abs_threshold must be finite and non-negative"
            raise CalendarError(msg)


class CalendarFeed(Protocol):
    """Load a validated calendar snapshot from a deterministic source."""

    def load(self) -> CalendarSnapshot:
        """Return a validated snapshot or raise `CalendarError`."""
        ...


def normalize_calendar_timestamp(value: object, *, field_name: str) -> datetime:
    """Parse an ISO-8601 or datetime value and normalise it to timezone-aware UTC.

    Naive timestamps are rejected. Numeric epoch values are rejected so callers
    cannot silently mis-scale seconds versus milliseconds.
    """
    if isinstance(value, datetime):
        if value.tzinfo is None:
            msg = f"{field_name} must be timezone-aware; naive timestamps are rejected"
            raise CalendarError(msg)
        return value.astimezone(UTC)
    if not isinstance(value, str):
        msg = f"{field_name} must be an ISO-8601 timestamp string"
        raise CalendarError(msg)
    text = value.strip()
    if not text:
        msg = f"{field_name} must be a non-empty ISO-8601 timestamp"
        raise CalendarError(msg)
    if text.endswith(_ISO_Z_SUFFIX):
        text = text[: -len(_ISO_Z_SUFFIX)] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        msg = f"{field_name} is not a valid ISO-8601 timestamp: {value!r}"
        raise CalendarError(msg) from exc
    if parsed.tzinfo is None:
        msg = f"{field_name} must include an explicit UTC offset; naive values rejected"
        raise CalendarError(msg)
    return parsed.astimezone(UTC)


def classify_impact(value: object) -> ImpactLevel:
    """Map vendor impact labels onto `ImpactLevel`."""
    if isinstance(value, ImpactLevel):
        return value
    if value is None:
        return ImpactLevel.UNKNOWN
    key = str(value).strip().upper()
    mapped = _IMPACT_ALIASES.get(key)
    if mapped is None:
        return ImpactLevel.UNKNOWN
    return mapped


def _canonical_symbol(symbol: str) -> str:
    text = symbol.strip()
    raw = text.upper()
    if raw in _SYMBOL_ALIASES:
        return _SYMBOL_ALIASES[raw]
    known = (
        raw in _INDEX_CURRENCIES
        or raw in _METAL_SYMBOLS
        or raw in _OIL_SYMBOLS
        or raw in _NATGAS_SYMBOLS
        or raw in _BTC_SYMBOLS
        or (len(raw) == 6 and raw[:3] in _FX_CURRENCIES and raw[3:] in _FX_CURRENCIES)
    )
    if not known:
        for suffix in ("m", "c", "z", ".pro", ".raw", ".a", "_SB"):
            if text.endswith(suffix) and len(text) > len(suffix):
                base = text[: -len(suffix)].upper()
                candidate = _SYMBOL_ALIASES.get(base, base)
                if (
                    candidate in _INDEX_CURRENCIES
                    or candidate in _METAL_SYMBOLS
                    or candidate in _OIL_SYMBOLS
                    or candidate in _NATGAS_SYMBOLS
                    or candidate in _BTC_SYMBOLS
                    or (
                        len(candidate) == 6
                        and candidate[:3] in _FX_CURRENCIES
                        and candidate[3:] in _FX_CURRENCIES
                    )
                ):
                    return candidate
    return raw


def relevant_currencies_for_symbol(symbol: str) -> frozenset[str]:
    """Return currencies whose events are relevant to `symbol`."""
    canon = _canonical_symbol(symbol)
    if canon in _METAL_SYMBOLS:
        metal = "XAU" if canon == "XAUUSD" else "XAG"
        return frozenset({metal, "USD"})
    if canon in _OIL_SYMBOLS or canon in _NATGAS_SYMBOLS:
        return frozenset({"USD"})
    if canon in _BTC_SYMBOLS:
        return frozenset({"USD"})
    if canon in _INDEX_CURRENCIES:
        return _INDEX_CURRENCIES[canon]
    if len(canon) == 6 and canon[:3] in _FX_CURRENCIES and canon[3:] in _FX_CURRENCIES:
        return frozenset({canon[:3], canon[3:]})
    if canon.endswith("USD") and len(canon) > 3:
        return frozenset({canon[:-3], "USD"})
    return frozenset({canon, "USD"} if canon else {"USD"})


def _category_key(event: CalendarEvent) -> str:
    return event.category.strip().upper().replace(" ", "_").replace("-", "_")


def _btc_macro_event(event: CalendarEvent) -> bool:
    category = _category_key(event)
    if category in _BTC_MACRO_CATEGORIES:
        return True
    title = event.title.upper()
    return any(token in title for token in _BTC_TITLE_TOKENS)


def _energy_event(event: CalendarEvent) -> bool:
    category = _category_key(event)
    if category in _ENERGY_CATEGORIES:
        return True
    title = event.title.upper()
    return any(
        token in title
        for token in ("EIA", "OPEC", "CRUDE", "NATGAS", "NATURAL GAS", "INVENTOR")
    )


def event_relevant_to_symbol(event: CalendarEvent, symbol: str) -> bool:
    """Return True when `event` is relevant to the APEX instrument `symbol`."""
    canon = _canonical_symbol(symbol)
    currency = event.currency.strip().upper()
    if currency == "ALL":
        return True
    if canon in _BTC_SYMBOLS:
        return currency == "USD" and (
            _btc_macro_event(event)
            or event.impact in {ImpactLevel.HIGH, ImpactLevel.UNKNOWN}
        )
    if canon in _OIL_SYMBOLS or canon in _NATGAS_SYMBOLS:
        if _energy_event(event):
            return True
        return currency == "USD" and event.impact in {
            ImpactLevel.HIGH,
            ImpactLevel.MEDIUM,
            ImpactLevel.UNKNOWN,
        }
    currencies = relevant_currencies_for_symbol(canon)
    if currency in currencies:
        return True
    return canon in {currency, event.country.strip().upper()}


def _optional_float(value: object, *, field_name: str) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        msg = f"{field_name} must be numeric when present"
        raise CalendarError(msg)
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        msg = f"{field_name} must be numeric when present"
        raise CalendarError(msg) from exc
    if not math.isfinite(number):
        msg = f"{field_name} must be finite when present"
        raise CalendarError(msg)
    return number


def _require_str(payload: Mapping[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        msg = f"{key} must be a non-empty string"
        raise CalendarError(msg)
    return value.strip()


def parse_calendar_event(
    payload: Mapping[str, object],
    *,
    default_source_id: str,
) -> CalendarEvent:
    """Validate and normalise one event mapping."""
    event_id = _require_str(payload, "event_id")
    title = _require_str(payload, "title")
    currency = _require_str(payload, "currency").upper()
    scheduled_at = normalize_calendar_timestamp(
        payload.get("scheduled_at"),
        field_name="scheduled_at",
    )
    impact = classify_impact(payload.get("impact"))
    country_raw = payload.get("country", "")
    category_raw = payload.get("category", "")
    source_raw = payload.get("source_id", default_source_id)
    country = country_raw.strip() if isinstance(country_raw, str) else ""
    category = category_raw.strip() if isinstance(category_raw, str) else ""
    source_id = (
        source_raw.strip()
        if isinstance(source_raw, str) and source_raw.strip()
        else default_source_id
    )
    return CalendarEvent(
        event_id=event_id,
        title=title,
        currency=currency,
        scheduled_at=scheduled_at,
        impact=impact,
        country=country,
        category=category,
        actual=_optional_float(payload.get("actual"), field_name="actual"),
        forecast=_optional_float(payload.get("forecast"), field_name="forecast"),
        previous=_optional_float(payload.get("previous"), field_name="previous"),
        source_id=source_id,
    )


PUBLIC_CALENDAR_SOURCE_ID = "forexfactory-weekly"


def calendar_content_sha256(payload: Mapping[str, object]) -> str:
    """Hash all snapshot content except the hash field itself (not a signature)."""
    body = {k: v for k, v in payload.items() if k != "content_sha256"}
    encoded = json.dumps(
        body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _snapshot_coverage(
    payload: Mapping[str, object], source_id: str
) -> tuple[datetime | None, datetime | None]:
    if "content_sha256" in payload or source_id == PUBLIC_CALENDAR_SOURCE_ID:
        digest = payload.get("content_sha256")
        try:
            expected = calendar_content_sha256(payload)
        except (TypeError, ValueError) as exc:
            raise CalendarError("calendar snapshot content is not valid JSON") from exc
        if not isinstance(digest, str) or not hmac.compare_digest(
            digest.encode("utf-8"), expected.encode("utf-8")
        ):
            raise CalendarError("calendar snapshot content hash mismatch")
    if (
        "coverage_start" not in payload
        and "coverage_end" not in payload
        and source_id != PUBLIC_CALENDAR_SOURCE_ID
    ):
        return None, None
    start = normalize_calendar_timestamp(
        payload.get("coverage_start"), field_name="coverage_start"
    )
    end = normalize_calendar_timestamp(
        payload.get("coverage_end"), field_name="coverage_end"
    )
    if start >= end:
        raise CalendarError("calendar coverage_start must precede coverage_end")
    return start, end


def parse_calendar_snapshot(payload: object) -> CalendarSnapshot:
    """Validate a canonical calendar snapshot object."""
    if not isinstance(payload, Mapping):
        msg = "calendar snapshot must be a JSON object"
        raise CalendarError(msg)
    schema_version = payload.get("schema_version")
    if schema_version != CALENDAR_SCHEMA_VERSION:
        msg = (
            f"unsupported calendar schema_version {schema_version!r}; "
            f"expected {CALENDAR_SCHEMA_VERSION!r}"
        )
        raise CalendarError(msg)
    source_id = _require_str(payload, "source_id")
    refreshed_at = normalize_calendar_timestamp(
        payload.get("refreshed_at"),
        field_name="refreshed_at",
    )
    coverage_start, coverage_end = _snapshot_coverage(payload, source_id)
    raw_events = payload.get("events")
    if not isinstance(raw_events, Sequence) or isinstance(raw_events, str | bytes):
        msg = "events must be a list of event objects"
        raise CalendarError(msg)
    events: list[CalendarEvent] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(raw_events):
        if not isinstance(item, Mapping):
            msg = f"events[{index}] must be an object"
            raise CalendarError(msg)
        event = parse_calendar_event(item, default_source_id=source_id)
        if event.event_id in seen_ids:
            msg = f"duplicate event_id {event.event_id!r} in source {source_id!r}"
            raise CalendarError(msg)
        seen_ids.add(event.event_id)
        events.append(event)
    events.sort(key=lambda item: (item.scheduled_at, item.event_id))
    return CalendarSnapshot(
        schema_version=CALENDAR_SCHEMA_VERSION,
        source_id=source_id,
        refreshed_at=refreshed_at,
        events=tuple(events),
        coverage_start=coverage_start,
        coverage_end=coverage_end,
    )


def _read_json_file(path: Path) -> object:
    if not path.is_file():
        msg = f"calendar snapshot file is missing: {path}"
        raise CalendarError(msg)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        msg = f"unable to read calendar snapshot: {path}"
        raise CalendarError(msg) from exc
    try:
        loaded: object = json.loads(text)
    except json.JSONDecodeError as exc:
        msg = f"calendar snapshot is not valid JSON: {path}"
        raise CalendarError(msg) from exc
    return loaded


class JsonSnapshotFeed:
    """Deterministic local JSON snapshot feed."""

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)

    def load(self) -> CalendarSnapshot:
        """Load and validate the JSON snapshot from disk."""
        return parse_calendar_snapshot(_read_json_file(self._path))


class CsvSnapshotFeed:
    """Deterministic local CSV snapshot feed.

    `refreshed_at` must be supplied by the caller from the snapshot metadata.
    The adapter never invents a refresh timestamp.
    """

    def __init__(
        self,
        path: Path | str,
        *,
        refreshed_at: datetime | str,
        source_id: str,
    ) -> None:
        self._path = Path(path)
        self._refreshed_at = normalize_calendar_timestamp(
            refreshed_at,
            field_name="refreshed_at",
        )
        if not source_id.strip():
            msg = "source_id must be non-empty"
            raise CalendarError(msg)
        self._source_id = source_id.strip()

    def load(self) -> CalendarSnapshot:
        """Load and validate the CSV snapshot from disk."""
        if not self._path.is_file():
            msg = f"calendar snapshot file is missing: {self._path}"
            raise CalendarError(msg)
        try:
            with self._path.open(encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                if reader.fieldnames is None:
                    msg = f"CSV calendar snapshot has no header: {self._path}"
                    raise CalendarError(msg)
                rows = list(reader)
        except OSError as exc:
            msg = f"unable to read calendar snapshot: {self._path}"
            raise CalendarError(msg) from exc
        events: list[dict[str, object]] = []
        for row in rows:
            events.append({key: value for key, value in row.items() if key is not None})
        payload = {
            "schema_version": CALENDAR_SCHEMA_VERSION,
            "source_id": self._source_id,
            "refreshed_at": self._refreshed_at.isoformat(),
            "events": events,
        }
        return parse_calendar_snapshot(payload)


class InMemoryCalendarFeed:
    """In-memory snapshot feed for tests and injected replay."""

    def __init__(self, snapshot: CalendarSnapshot) -> None:
        self._snapshot = snapshot

    def load(self) -> CalendarSnapshot:
        """Return the stored snapshot."""
        return self._snapshot


def _default_http_get_json(
    url: str,
    timeout_s: float,
    headers: Mapping[str, str],
) -> object:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        msg = f"Refusing non-HTTPS calendar URL: {url!r}"
        raise CalendarError(msg)
    req = urllib.request.Request(  # noqa: S310
        url,
        headers=dict(headers),
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
            body = resp.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        msg = f"calendar HTTP feed unavailable: {exc}"
        raise CalendarError(msg) from exc
    try:
        loaded: object = json.loads(body)
    except json.JSONDecodeError as exc:
        msg = "calendar HTTP feed returned invalid JSON"
        raise CalendarError(msg) from exc
    return loaded


class HttpCalendarFeed:
    """Optional HTTPS calendar feed with injectable transport.

    The request URL is caller-supplied. API keys are read from an environment
    variable at request time and are never hard-coded or written to snapshots.
    """

    def __init__(
        self,
        url: str,
        *,
        timeout_s: float = 10.0,
        api_key_env: str | None = None,
        api_key_header: str = "Authorization",
        api_key_prefix: str = "Bearer ",
        http_get: Callable[[str, float, Mapping[str, str]], object] | None = None,
    ) -> None:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or not parsed.netloc:
            msg = "HttpCalendarFeed requires an https URL with a host"
            raise CalendarError(msg)
        if timeout_s <= 0 or not math.isfinite(timeout_s):
            msg = "timeout_s must be finite and strictly positive"
            raise CalendarError(msg)
        self._url = url
        self._timeout_s = timeout_s
        self._api_key_env = api_key_env
        self._api_key_header = api_key_header
        self._api_key_prefix = api_key_prefix
        self._http_get = http_get or _default_http_get_json

    def fetch_payload(self) -> object:
        """Download the raw JSON payload over the existing HTTPS transport."""
        headers = {
            "User-Agent": "APEX-EconomicCalendar/1.0",
            "Accept": "application/json",
        }
        if self._api_key_env:
            secret = os.environ.get(self._api_key_env, "")
            if not secret:
                msg = (
                    f"calendar API key environment variable {self._api_key_env!r} "
                    "is unset"
                )
                raise CalendarError(msg)
            headers[self._api_key_header] = f"{self._api_key_prefix}{secret}"
        try:
            payload = self._http_get(self._url, self._timeout_s, headers)
        except CalendarError:
            raise
        except Exception as exc:
            msg = f"calendar HTTP feed unavailable: {exc}"
            raise CalendarError(msg) from exc
        return payload

    def load(self) -> CalendarSnapshot:
        """Fetch, validate, and normalise the remote snapshot."""
        return parse_calendar_snapshot(self.fetch_payload())


def _events_conflict(
    left: CalendarEvent,
    right: CalendarEvent,
    *,
    tolerance: timedelta,
) -> bool:
    if left.currency != right.currency:
        return True
    if left.impact != right.impact:
        return True
    delta = abs(left.scheduled_at - right.scheduled_at)
    return delta > tolerance


def merge_calendar_snapshots(
    snapshots: Sequence[CalendarSnapshot],
    *,
    conflict_tolerance: timedelta,
) -> CalendarSnapshot:
    """Merge snapshots, failing closed on conflicting source data."""
    if not snapshots:
        msg = "at least one calendar snapshot is required"
        raise CalendarError(msg)
    if len(snapshots) == 1:
        return snapshots[0]
    refreshed_at = min(item.refreshed_at for item in snapshots)
    source_id = "+".join(item.source_id for item in snapshots)
    by_id: dict[str, CalendarEvent] = {}
    by_identity: dict[tuple[str, str, str], CalendarEvent] = {}
    merged: list[CalendarEvent] = []
    for snapshot in snapshots:
        for event in snapshot.events:
            identity = (
                event.currency,
                event.title.strip().upper(),
                event.scheduled_at.replace(second=0, microsecond=0).isoformat(),
            )
            existing = by_id.get(event.event_id) or by_identity.get(identity)
            if existing is not None:
                if _events_conflict(
                    existing,
                    event,
                    tolerance=conflict_tolerance,
                ):
                    msg = (
                        "conflicting calendar sources for event "
                        f"{event.event_id!r} / {existing.event_id!r}"
                    )
                    raise CalendarError(msg)
                continue
            by_id[event.event_id] = event
            by_identity[identity] = event
            merged.append(event)
    merged.sort(key=lambda item: (item.scheduled_at, item.event_id))
    return CalendarSnapshot(
        schema_version=CALENDAR_SCHEMA_VERSION,
        source_id=source_id,
        refreshed_at=refreshed_at,
        events=tuple(merged),
    )


class CompositeCalendarFeed:
    """Load and merge multiple feeds, failing closed on source disagreement."""

    def __init__(
        self,
        feeds: Sequence[CalendarFeed],
        *,
        conflict_tolerance: timedelta = timedelta(minutes=1),
    ) -> None:
        if not feeds:
            msg = "CompositeCalendarFeed requires at least one feed"
            raise CalendarError(msg)
        self._feeds = tuple(feeds)
        self._conflict_tolerance = conflict_tolerance

    def load(self) -> CalendarSnapshot:
        """Load every feed and merge agreeing snapshots."""
        snapshots = tuple(feed.load() for feed in self._feeds)
        return merge_calendar_snapshots(
            snapshots,
            conflict_tolerance=self._conflict_tolerance,
        )


def _require_aware(now: datetime, *, field_name: str = "now") -> datetime:
    if now.tzinfo is None:
        msg = f"{field_name} must be timezone-aware (UTC)"
        raise CalendarError(msg)
    return now.astimezone(UTC)


def default_surprise_detected(
    event: CalendarEvent,
    now: datetime,
    policy: EventRiskPolicy,
) -> bool:
    """Return True when a released print surprises versus forecast.

    Actual/forecast values are ignored until `scheduled_at <= now` so the hook
    stays causal.
    """
    if now < event.scheduled_at:
        return False
    if event.actual is None or event.forecast is None:
        return False
    delta = abs(event.actual - event.forecast)
    if (
        policy.surprise_abs_threshold is not None
        and delta >= policy.surprise_abs_threshold
    ):
        return True
    if policy.surprise_rel_threshold is None:
        return False
    denom = abs(event.forecast) if event.forecast != 0.0 else 1.0
    return (delta / denom) >= policy.surprise_rel_threshold


def _effective_impact(event: CalendarEvent, policy: EventRiskPolicy) -> ImpactLevel:
    if event.impact is ImpactLevel.UNKNOWN and policy.treat_unknown_as_high:
        return ImpactLevel.HIGH
    return event.impact


def is_us_payrolls(event: CalendarEvent) -> bool:
    """Return True for the US headline non-farm payrolls release."""
    if event.currency.strip().upper() != "USD":
        return False
    title = event.title.upper()
    if "ADP" in title:
        return False
    return _category_key(event) in {"NFP", "NONFARM"} or any(
        token in title
        for token in ("NFP", "NONFARM", "NON-FARM", "NON FARM", "EMPLOYMENT SITUATION")
    )


def _windows_for_event(
    event: CalendarEvent,
    *,
    now: datetime,
    policy: EventRiskPolicy,
) -> tuple[datetime, datetime] | None:
    impact = _effective_impact(event, policy)
    if policy.nfp_pre is not None and is_us_payrolls(event):
        pre = max(policy.high_pre, policy.nfp_pre)
        post = max(policy.high_post, policy.nfp_post or policy.high_post)
    elif impact is ImpactLevel.HIGH:
        pre, post = policy.high_pre, policy.high_post
    elif impact is ImpactLevel.MEDIUM:
        if not policy.include_medium:
            return None
        pre, post = policy.medium_pre, policy.medium_post
    elif impact is ImpactLevel.LOW:
        if not policy.include_low:
            return None
        pre, post = policy.medium_pre, policy.medium_post
    else:
        return None
    surprise = False
    if policy.surprise_hook is not None:
        surprise = policy.surprise_hook(event, now)
    else:
        surprise = default_surprise_detected(event, now, policy)
    if surprise:
        post = post + policy.surprise_extend
    return (event.scheduled_at - pre, event.scheduled_at + post)


def failsafe_window(
    symbol: str,
    now: datetime,
    health: CalendarHealth,
) -> EventRiskWindow:
    """Build the documented fail-safe window used when risk cannot be assessed."""
    aware = _require_aware(now)
    return EventRiskWindow(
        event_id=FAILSAFE_EVENT_ID,
        symbol_or_currency=symbol.strip().upper() or "*",
        title=f"CALENDAR_UNASSESSED:{health.status.value}",
        starts_at=aware,
        ends_at=aware,
        impact="HIGH",
    )


class EconomicCalendarAdapter:
    """Feed-backed `EconomicCalendarProvider` with fail-safe event-risk policy."""

    def __init__(
        self,
        feed: CalendarFeed,
        *,
        policy: EventRiskPolicy | None = None,
        auto_refresh: bool = False,
    ) -> None:
        self._feed = feed
        self._policy = policy or EventRiskPolicy()
        self._auto_refresh = auto_refresh
        self._snapshot: CalendarSnapshot | None = None
        self._load_error: CalendarHealthStatus | None = None
        self._load_detail: str = "calendar has not been refreshed"

    @property
    def policy(self) -> EventRiskPolicy:
        """Return the active event-risk policy."""
        return self._policy

    @property
    def snapshot(self) -> CalendarSnapshot | None:
        """Return the last successfully loaded snapshot, if any."""
        return self._snapshot

    def refresh(self, now: datetime) -> CalendarHealth:
        """Reload the feed and return health at `now`."""
        aware = _require_aware(now)
        try:
            snapshot = self._feed.load()
        except CalendarError as exc:
            self._snapshot = None
            detail = str(exc)
            lowered = detail.lower()
            if "conflict" in lowered:
                self._load_error = CalendarHealthStatus.CONFLICT
            elif "missing" in lowered or "not been refreshed" in lowered:
                self._load_error = CalendarHealthStatus.MISSING
            elif "unavailable" in lowered or "http" in lowered:
                self._load_error = CalendarHealthStatus.UNAVAILABLE
            else:
                self._load_error = CalendarHealthStatus.MALFORMED
            self._load_detail = detail
            return self.health(aware)
        self._snapshot = snapshot
        self._load_error = None
        self._load_detail = "calendar snapshot loaded"
        return self.health(aware)

    def health(self, now: datetime) -> CalendarHealth:
        """Assess snapshot presence, freshness, and prior load failures."""
        aware = _require_aware(now)
        if self._load_error is not None and self._snapshot is None:
            return CalendarHealth(
                status=self._load_error,
                evaluated_at=aware,
                refreshed_at=None,
                source_ids=(),
                detail=self._load_detail,
                event_count=0,
            )
        if self._snapshot is None:
            return CalendarHealth(
                status=CalendarHealthStatus.MISSING,
                evaluated_at=aware,
                refreshed_at=None,
                source_ids=(),
                detail="calendar has not been refreshed",
                event_count=0,
            )
        refreshed = self._snapshot.refreshed_at.astimezone(UTC)
        source_ids = (self._snapshot.source_id,)
        if refreshed > aware:
            return CalendarHealth(
                status=CalendarHealthStatus.CONFLICT,
                evaluated_at=aware,
                refreshed_at=refreshed,
                source_ids=source_ids,
                detail="calendar refreshed_at is after evaluation time",
                event_count=len(self._snapshot.events),
            )
        age = aware - refreshed
        if age > self._policy.stale_after:
            return CalendarHealth(
                status=CalendarHealthStatus.STALE,
                evaluated_at=aware,
                refreshed_at=refreshed,
                source_ids=source_ids,
                detail=(
                    f"calendar age {age.total_seconds():.0f}s exceeds "
                    f"stale_after {self._policy.stale_after.total_seconds():.0f}s"
                ),
                event_count=len(self._snapshot.events),
            )
        cover_start = self._snapshot.coverage_start
        cover_end = self._snapshot.coverage_end
        lookahead = max(
            self._policy.high_pre,
            self._policy.medium_pre if self._policy.include_medium else timedelta(0),
            self._policy.nfp_pre or timedelta(0),
        )
        if (cover_start is not None and aware < cover_start) or (
            cover_end is not None and aware + lookahead >= cover_end
        ):
            return CalendarHealth(
                status=CalendarHealthStatus.STALE,
                evaluated_at=aware,
                refreshed_at=refreshed,
                source_ids=source_ids,
                detail="calendar snapshot does not cover the evaluation time",
                event_count=len(self._snapshot.events),
            )
        return CalendarHealth(
            status=CalendarHealthStatus.HEALTHY,
            evaluated_at=aware,
            refreshed_at=refreshed,
            source_ids=source_ids,
            detail="calendar snapshot is fresh",
            event_count=len(self._snapshot.events),
        )

    def _is_nfp_blackout(self, event: CalendarEvent) -> bool:
        return self._policy.nfp_pre is not None and is_us_payrolls(event)

    def active_windows(self, symbol: str, now: datetime) -> tuple[EventRiskWindow, ...]:
        """Return active event windows, or a fail-safe window if unassessed."""
        aware = _require_aware(now)
        never_loaded = self._snapshot is None and self._load_error is None
        if self._auto_refresh or never_loaded:
            self.refresh(aware)
        health = self.health(aware)
        if not health.is_healthy:
            if self._policy.fail_safe_mode is FailSafeMode.RAISE:
                msg = f"calendar fail-safe ({health.status.value}): {health.detail}"
                raise CalendarError(msg)
            return (failsafe_window(symbol, aware, health),)
        snapshot = self._snapshot
        if snapshot is None:
            missing = CalendarHealth(
                status=CalendarHealthStatus.MISSING,
                evaluated_at=aware,
                refreshed_at=None,
                source_ids=(),
                detail="calendar snapshot disappeared after health check",
            )
            if self._policy.fail_safe_mode is FailSafeMode.RAISE:
                msg = f"calendar fail-safe ({missing.status.value}): {missing.detail}"
                raise CalendarError(msg)
            return (failsafe_window(symbol, aware, missing),)
        matched: list[EventRiskWindow] = []
        for event in snapshot.events:
            if not event_relevant_to_symbol(event, symbol):
                continue
            bounds = _windows_for_event(event, now=aware, policy=self._policy)
            if bounds is None:
                continue
            starts_at, ends_at = bounds
            if starts_at <= aware <= ends_at:
                matched.append(
                    EventRiskWindow(
                        event_id=event.event_id,
                        symbol_or_currency=event.currency,
                        title=event.title,
                        starts_at=starts_at,
                        ends_at=ends_at,
                        impact=(
                            ImpactLevel.HIGH.value
                            if self._is_nfp_blackout(event)
                            else _effective_impact(event, self._policy).value
                        ),
                    )
                )
        return tuple(matched)

"""Data feed adapter interface, Binance public REST adapter, and SQLite/Parquet bar store."""

from __future__ import annotations

import json
import math
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from apexbt.types import Bar


@dataclass(frozen=True, slots=True)
class TimeframeSpec:
    """Canonical timeframe metadata."""

    name: str
    binance_interval: str
    duration_seconds: int
    bars_per_year: int


TIMEFRAMES: dict[str, TimeframeSpec] = {
    "M15": TimeframeSpec(
        name="M15", binance_interval="15m", duration_seconds=900, bars_per_year=35040
    ),
    "H1": TimeframeSpec(
        name="H1", binance_interval="1h", duration_seconds=3600, bars_per_year=8760
    ),
    "H4": TimeframeSpec(
        name="H4", binance_interval="4h", duration_seconds=14400, bars_per_year=2190
    ),
    "D1": TimeframeSpec(
        name="D1", binance_interval="1d", duration_seconds=86400, bars_per_year=365
    ),
}


def get_timeframe_spec(timeframe: str) -> TimeframeSpec:
    tf = timeframe.upper()
    if tf not in TIMEFRAMES:
        raise ValueError(
            f"Unsupported timeframe '{timeframe}'; expected one of {sorted(TIMEFRAMES)}"
        )
    return TIMEFRAMES[tf]


@dataclass(frozen=True, slots=True)
class FeedBar:
    """Canonical closed OHLCV bar from a live or historical market data feed."""

    symbol: str
    timeframe: str
    open_time: datetime
    close_time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    spread: float | None = None
    source: str = "binance_public"
    fetched_at: datetime | None = None

    def to_apexbt_bar(self) -> Bar:
        return Bar(
            ts=self.open_time,
            open=self.open,
            high=self.high,
            low=self.low,
            close=self.close,
            volume=self.volume,
            spread=self.spread,
        )


@dataclass(frozen=True, slots=True)
class BarGap:
    """Detected missing-bar gap between consecutive closed bars."""

    prev_open_time: datetime
    next_open_time: datetime
    missing_bars: int


@dataclass(frozen=True, slots=True)
class DataQualityGateResult:
    """Blocking data-quality gate verdict for a bar/poll cycle."""

    allowed: bool
    reason_codes: tuple[str, ...]
    details: dict[str, Any]


CRYPTO_24_7_SYMBOLS: frozenset[str] = frozenset({"BTCUSD", "BTCUSDT", "ETHUSD", "ETHUSDT"})


def is_expected_market_closure_gap(symbol: str, prev_open: datetime, curr_open: datetime) -> bool:
    """Return True only for normal FX/metals weekend or Dec 25 / Jan 1 closures."""
    if symbol.upper() in CRYPTO_24_7_SYMBOLS:
        return False
    prev_u = prev_open.astimezone(UTC)
    curr_u = curr_open.astimezone(UTC)
    delta_h = (curr_u - prev_u).total_seconds() / 3600.0
    if delta_h <= 0.0:
        return False
    # Normal FX/metals weekend close: Fri (>= 17:00 UTC) -> Sun (>= 20:00) or Mon (<= 04:00)
    if (
        prev_u.weekday() == 4
        and prev_u.hour >= 17
        and (
            (curr_u.weekday() == 6 and curr_u.hour >= 20)
            or (curr_u.weekday() == 0 and curr_u.hour <= 4)
        )
        and delta_h <= 60.0
    ):
        return True
    # Christmas / New Year holiday closures (Dec 24-26 or Dec 31-Jan 2)
    holiday_days = {(12, 24), (12, 25), (12, 26), (12, 31), (1, 1), (1, 2)}
    return (
        (prev_u.month, prev_u.day) in holiday_days
        and (curr_u.month, curr_u.day) in holiday_days
        and delta_h <= 96.0
    )


def evaluate_bar_data_quality(
    *,
    bar: FeedBar | None,
    dq: DataQualityReport | None,
    prev_open_time: datetime | None,
    timeframe: str,
    symbol: str,
    clock_skew_ms: float = 0.0,
    max_allowed_skew_ms: float = 10_000.0,
    now_utc: datetime | None = None,
    feed_healthy: bool = True,
    feed_health_detail: str = "ok",
    check_staleness: bool = True,
    market_closed: bool = False,
    max_staleness_mult: float = 2.0,
) -> DataQualityGateResult:
    """Evaluate blocking data-quality checks. Any failure yields allowed=False (NO_TRADE)."""
    spec = get_timeframe_spec(timeframe)
    step_s = spec.duration_seconds
    now = (now_utc or datetime.now(UTC)).astimezone(UTC)
    reasons: list[str] = []
    details: dict[str, Any] = {
        "symbol": symbol,
        "timeframe": spec.name,
        "clock_skew_ms": round(float(clock_skew_ms), 2),
        "feed_healthy": feed_healthy,
        "feed_health_detail": feed_health_detail,
    }

    if not feed_healthy:
        reasons.append("DQ_FEED_UNHEALTHY")

    if dq is not None and dq.invalid_ohlc_count > 0:
        reasons.append("DQ_BAD_OHLC")
        details["invalid_ohlc_count"] = dq.invalid_ohlc_count

    if bar is not None:
        vals = (bar.open, bar.high, bar.low, bar.close, bar.volume)
        ohlc_ok = (
            all(math.isfinite(v) for v in vals)
            and bar.open > 0.0
            and bar.high >= max(bar.open, bar.close)
            and bar.low <= min(bar.open, bar.close)
            and bar.low > 0.0
            and bar.volume >= 0.0
        )
        if not ohlc_ok and "DQ_BAD_OHLC" not in reasons:
            reasons.append("DQ_BAD_OHLC")

    if abs(clock_skew_ms) > max_allowed_skew_ms:
        reasons.append("DQ_CLOCK_SKEW")
        details["max_allowed_skew_ms"] = max_allowed_skew_ms

    if bar is not None and prev_open_time is not None:
        delta_s = int(
            round((bar.open_time.astimezone(UTC) - prev_open_time.astimezone(UTC)).total_seconds())
        )
        if delta_s > step_s and not is_expected_market_closure_gap(
            symbol, prev_open_time, bar.open_time
        ):
            reasons.append("DQ_GAP_OPEN_MARKET")
            details["gap_seconds"] = delta_s
            details["expected_step_seconds"] = step_s

    if bar is not None and check_staleness and not market_closed:
        age_s = (now - bar.close_time.astimezone(UTC)).total_seconds()
        max_age_s = max(float(step_s) * max_staleness_mult, 1800.0)
        details["bar_age_seconds"] = round(age_s, 2)
        details["max_allowed_age_seconds"] = max_age_s
        if age_s > max_age_s:
            reasons.append("DQ_STALE_FEED")

    return DataQualityGateResult(
        allowed=len(reasons) == 0,
        reason_codes=tuple(reasons),
        details=details,
    )


@dataclass(frozen=True, slots=True)
class DataQualityReport:
    """Summary of bar-series quality checks."""

    symbol: str
    timeframe: str
    total_bars: int
    duplicates_removed: int
    gaps: tuple[BarGap, ...]
    invalid_ohlc_count: int
    clock_skew_ms: float
    latest_open_time: datetime | None
    is_healthy: bool


class FeedError(RuntimeError):
    """Raised when a market data feed request fails after retries."""


class DataFeedAdapter(ABC):
    """Vendor-agnostic interface for closed-bar market data feeds."""

    @property
    @abstractmethod
    def source_name(self) -> str:
        """Identifier for the upstream data vendor."""

    @abstractmethod
    def fetch_server_time_ms(self) -> int:
        """Return upstream server UTC epoch time in milliseconds."""

    @abstractmethod
    def measure_clock_skew_ms(self) -> float:
        """Return (server_time_ms - local_time_ms)."""

    @abstractmethod
    def fetch_closed_bars(
        self,
        symbol: str,
        timeframe: str,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 500,
    ) -> list[FeedBar]:
        """Fetch strictly closed bars for symbol and timeframe."""

    def check_health(self) -> tuple[bool, str]:
        """Lightweight liveness check for this feed. Override for broker-specific probes."""
        try:
            self.fetch_server_time_ms()
            return True, "ok"
        except Exception as exc:
            return False, str(exc)

    @abstractmethod
    def poll_new_closed_bars(
        self,
        symbol: str,
        timeframe: str,
        *,
        last_open_time: datetime | None,
        warmup_bars: int = 500,
    ) -> list[FeedBar]:
        """Return newly closed bars strictly after last_open_time (or backfill warmup_bars)."""


HttpGetFn = Callable[[str, float], tuple[int, str]]


def _default_http_get(url: str, timeout_s: float) -> tuple[int, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Project-APEX-LiveShadow/0.1",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            status = int(getattr(resp, "status", 200))
            body = resp.read().decode("utf-8")
            return status, body
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace") if exc.fp is not None else ""
        return int(exc.code), body


class BinancePublicAdapter(DataFeedAdapter):
    """Free, no-API-key Binance public market-data adapter (REST klines + polling)."""

    DEFAULT_ENDPOINTS: tuple[str, ...] = (
        "https://data-api.binance.vision",
        "https://api.binance.com",
    )
    DEFAULT_SYMBOL_MAP: dict[str, str] = {
        "BTCUSD": "BTCUSDT",
        "BTCUSDT": "BTCUSDT",
    }

    def __init__(
        self,
        *,
        endpoints: tuple[str, ...] = DEFAULT_ENDPOINTS,
        symbol_map: dict[str, str] | None = None,
        timeout_s: float = 15.0,
        max_retries: int = 3,
        backoff_base_s: float = 0.5,
        close_safety_margin_ms: int = 1000,
        http_get: HttpGetFn | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        clock_ms_fn: Callable[[], int] | None = None,
    ) -> None:
        if not endpoints:
            raise ValueError("endpoints must not be empty")
        self.endpoints = tuple(ep.rstrip("/") for ep in endpoints)
        self.symbol_map = dict(self.DEFAULT_SYMBOL_MAP)
        if symbol_map:
            self.symbol_map.update(symbol_map)
        self.timeout_s = float(timeout_s)
        self.max_retries = int(max_retries)
        self.backoff_base_s = float(backoff_base_s)
        self.close_safety_margin_ms = int(close_safety_margin_ms)
        self._http_get: HttpGetFn = http_get or _default_http_get
        self._sleep = sleep_fn
        self._clock_ms = clock_ms_fn or (lambda: int(time.time() * 1000))
        self.last_clock_skew_ms: float = 0.0

    @property
    def source_name(self) -> str:
        return "binance_public"

    def _resolve_symbol(self, symbol: str) -> str:
        key = symbol.upper()
        return self.symbol_map.get(key, key)

    def _request_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        query = f"?{urllib.parse.urlencode(params)}" if params else ""
        errors: list[str] = []

        for endpoint in self.endpoints:
            url = f"{endpoint}{path}{query}"
            for attempt in range(self.max_retries):
                try:
                    status, body = self._http_get(url, self.timeout_s)
                except (urllib.error.URLError, TimeoutError, OSError) as exc:
                    errors.append(f"{endpoint} attempt {attempt + 1}: {exc}")
                    if attempt + 1 < self.max_retries:
                        self._sleep(self.backoff_base_s * (2**attempt))
                    continue

                if status == 200:
                    return json.loads(body)

                errors.append(f"{endpoint} HTTP {status}: {body[:160]}")
                # Geo-restriction or bad request: fail over immediately to next endpoint
                if status in (400, 403, 404, 451):
                    break
                # Rate limit or transient server error: retry with backoff
                if status in (418, 429, 500, 502, 503, 504) and attempt + 1 < self.max_retries:
                    self._sleep(self.backoff_base_s * (2**attempt))
                    continue
                break

        raise FeedError(f"All Binance endpoints failed for {path}: {'; '.join(errors)}")

    def fetch_server_time_ms(self) -> int:
        payload = self._request_json("/api/v3/time")
        server_ms = int(payload["serverTime"])
        local_ms = self._clock_ms()
        self.last_clock_skew_ms = float(server_ms - local_ms)
        return server_ms

    def measure_clock_skew_ms(self) -> float:
        _ = self.fetch_server_time_ms()
        return self.last_clock_skew_ms

    def fetch_closed_bars(
        self,
        symbol: str,
        timeframe: str,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 500,
    ) -> list[FeedBar]:
        spec = get_timeframe_spec(timeframe)
        exchange_symbol = self._resolve_symbol(symbol)
        server_ms = self.fetch_server_time_ms()
        cutoff_ms = server_ms - self.close_safety_margin_ms
        if end_time is not None:
            end_ms = int(end_time.astimezone(UTC).timestamp() * 1000)
            cutoff_ms = min(cutoff_ms, end_ms)

        fetched_at = datetime.fromtimestamp(server_ms / 1000.0, tz=UTC)
        collected: dict[int, FeedBar] = {}

        if start_time is None:
            batch_limit = min(1000, max(2, int(limit) + 2))
            params: dict[str, Any] = {
                "symbol": exchange_symbol,
                "interval": spec.binance_interval,
                "limit": batch_limit,
            }
            if end_time is not None:
                params["endTime"] = int(end_time.astimezone(UTC).timestamp() * 1000)
            raw = self._request_json("/api/v3/klines", params=params)
            for row in raw:
                bar = self._parse_kline(symbol, spec.name, row, fetched_at)
                close_ms = int(row[6])
                if close_ms <= cutoff_ms:
                    collected[int(row[0])] = bar
            bars = [collected[k] for k in sorted(collected)]
            return bars[-limit:] if len(bars) > limit else bars

        cursor_ms = int(start_time.astimezone(UTC).timestamp() * 1000)
        step_ms = spec.duration_seconds * 1000
        while cursor_ms <= cutoff_ms:
            params = {
                "symbol": exchange_symbol,
                "interval": spec.binance_interval,
                "startTime": cursor_ms,
                "endTime": cutoff_ms,
                "limit": 1000,
            }
            raw = self._request_json("/api/v3/klines", params=params)
            if not raw:
                break
            progressed = False
            last_open_ms = cursor_ms
            for row in raw:
                open_ms = int(row[0])
                close_ms = int(row[6])
                last_open_ms = max(last_open_ms, open_ms)
                if close_ms <= cutoff_ms:
                    collected[open_ms] = self._parse_kline(symbol, spec.name, row, fetched_at)
                    progressed = True
            next_cursor = last_open_ms + step_ms
            if not progressed or next_cursor <= cursor_ms or len(raw) < 1000:
                break
            cursor_ms = next_cursor

        return [collected[k] for k in sorted(collected)]

    def poll_new_closed_bars(
        self,
        symbol: str,
        timeframe: str,
        *,
        last_open_time: datetime | None,
        warmup_bars: int = 500,
    ) -> list[FeedBar]:
        spec = get_timeframe_spec(timeframe)
        if last_open_time is None:
            return self.fetch_closed_bars(symbol, timeframe, limit=warmup_bars)

        start_ms = int(last_open_time.astimezone(UTC).timestamp() * 1000) + (
            spec.duration_seconds * 1000
        )
        start_dt = datetime.fromtimestamp(start_ms / 1000.0, tz=UTC)
        bars = self.fetch_closed_bars(symbol, timeframe, start_time=start_dt)
        return [b for b in bars if b.open_time > last_open_time]

    def _parse_kline(
        self,
        canonical_symbol: str,
        timeframe: str,
        row: list[Any],
        fetched_at: datetime,
    ) -> FeedBar:
        open_ms = int(row[0])
        close_ms = int(row[6])
        return FeedBar(
            symbol=canonical_symbol.upper(),
            timeframe=timeframe,
            open_time=datetime.fromtimestamp(open_ms / 1000.0, tz=UTC),
            close_time=datetime.fromtimestamp(close_ms / 1000.0, tz=UTC),
            open=float(row[1]),
            high=float(row[2]),
            low=float(row[3]),
            close=float(row[4]),
            volume=float(row[5]),
            spread=None,
            source=self.source_name,
            fetched_at=fetched_at,
        )


def validate_bars(
    bars: list[FeedBar],
    timeframe: str,
    *,
    clock_skew_ms: float = 0.0,
    max_allowed_skew_ms: float = 10_000.0,
) -> tuple[list[FeedBar], DataQualityReport]:
    """Deduplicate, sort, validate OHLC invariants, and detect missing-bar gaps."""
    spec = get_timeframe_spec(timeframe)
    if not bars:
        return [], DataQualityReport(
            symbol="",
            timeframe=spec.name,
            total_bars=0,
            duplicates_removed=0,
            gaps=(),
            invalid_ohlc_count=0,
            clock_skew_ms=clock_skew_ms,
            latest_open_time=None,
            is_healthy=False,
        )

    symbol = bars[0].symbol
    by_ts: dict[datetime, FeedBar] = {}
    duplicates = 0
    invalid = 0

    for b in bars:
        vals = (b.open, b.high, b.low, b.close, b.volume)
        ohlc_ok = (
            all(math.isfinite(v) for v in vals)
            and b.open > 0.0
            and b.high >= max(b.open, b.close)
            and b.low <= min(b.open, b.close)
            and b.low > 0.0
            and b.volume >= 0.0
        )
        if not ohlc_ok:
            invalid += 1
            continue
        if b.open_time in by_ts:
            duplicates += 1
        by_ts[b.open_time] = b

    cleaned = [by_ts[ts] for ts in sorted(by_ts)]
    gaps: list[BarGap] = []
    step_s = spec.duration_seconds
    for prev, curr in zip(cleaned, cleaned[1:], strict=False):
        delta_s = int(round((curr.open_time - prev.open_time).total_seconds()))
        if delta_s > step_s:
            missing = max(1, (delta_s // step_s) - 1)
            gaps.append(
                BarGap(
                    prev_open_time=prev.open_time,
                    next_open_time=curr.open_time,
                    missing_bars=missing,
                )
            )

    healthy = (
        len(cleaned) > 0
        and invalid == 0
        and len(gaps) == 0
        and abs(clock_skew_ms) <= max_allowed_skew_ms
    )
    report = DataQualityReport(
        symbol=symbol,
        timeframe=spec.name,
        total_bars=len(cleaned),
        duplicates_removed=duplicates,
        gaps=tuple(gaps),
        invalid_ohlc_count=invalid,
        clock_skew_ms=clock_skew_ms,
        latest_open_time=cleaned[-1].open_time if cleaned else None,
        is_healthy=healthy,
    )
    return cleaned, report


class BarStore:
    """Durable SQLite + Parquet bar store for live shadow feeds."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.parquet_dir = self.root_dir / "parquet"
        self.parquet_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root_dir / "bars.sqlite"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bars (
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    open_time_ms INTEGER NOT NULL,
                    close_time_ms INTEGER NOT NULL,
                    open REAL NOT NULL,
                    high REAL NOT NULL,
                    low REAL NOT NULL,
                    close REAL NOT NULL,
                    volume REAL NOT NULL,
                    spread REAL,
                    source TEXT NOT NULL,
                    fetched_at_ms INTEGER,
                    PRIMARY KEY (symbol, timeframe, open_time_ms)
                )
                """
            )
            conn.commit()

    def upsert_bars(self, bars: list[FeedBar], *, export_parquet: bool = True) -> int:
        """Insert or update bars in SQLite and optionally refresh Parquet."""
        if not bars:
            return 0
        rows = [
            (
                b.symbol.upper(),
                b.timeframe.upper(),
                int(round(b.open_time.astimezone(UTC).timestamp() * 1000)),
                int(round(b.close_time.astimezone(UTC).timestamp() * 1000)),
                float(b.open),
                float(b.high),
                float(b.low),
                float(b.close),
                float(b.volume),
                None if b.spread is None else float(b.spread),
                b.source,
                None
                if b.fetched_at is None
                else int(round(b.fetched_at.astimezone(UTC).timestamp() * 1000)),
            )
            for b in bars
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO bars (
                    symbol, timeframe, open_time_ms, close_time_ms,
                    open, high, low, close, volume, spread, source, fetched_at_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.commit()

        if export_parquet:
            pairs = {(b.symbol.upper(), b.timeframe.upper()) for b in bars}
            for sym, tf in pairs:
                self.export_parquet(sym, tf)
        return len(rows)

    def load_bars(self, symbol: str, timeframe: str) -> list[FeedBar]:
        sym = symbol.upper()
        tf = timeframe.upper()
        with self._connect() as conn:
            cur = conn.execute(
                """
                SELECT symbol, timeframe, open_time_ms, close_time_ms,
                       open, high, low, close, volume, spread, source, fetched_at_ms
                FROM bars
                WHERE symbol = ? AND timeframe = ?
                ORDER BY open_time_ms ASC
                """,
                (sym, tf),
            )
            rows = cur.fetchall()
        return [
            FeedBar(
                symbol=r[0],
                timeframe=r[1],
                open_time=datetime.fromtimestamp(int(r[2]) / 1000.0, tz=UTC),
                close_time=datetime.fromtimestamp(int(r[3]) / 1000.0, tz=UTC),
                open=float(r[4]),
                high=float(r[5]),
                low=float(r[6]),
                close=float(r[7]),
                volume=float(r[8]),
                spread=None if r[9] is None else float(r[9]),
                source=str(r[10]),
                fetched_at=None
                if r[11] is None
                else datetime.fromtimestamp(int(r[11]) / 1000.0, tz=UTC),
            )
            for r in rows
        ]

    def latest_open_time(self, symbol: str, timeframe: str) -> datetime | None:
        sym = symbol.upper()
        tf = timeframe.upper()
        with self._connect() as conn:
            cur = conn.execute(
                "SELECT MAX(open_time_ms) FROM bars WHERE symbol = ? AND timeframe = ?",
                (sym, tf),
            )
            row = cur.fetchone()
        if row is None or row[0] is None:
            return None
        return datetime.fromtimestamp(int(row[0]) / 1000.0, tz=UTC)

    def to_dataframe(self, symbol: str, timeframe: str) -> pd.DataFrame:
        """Return bars in apexbt-compatible DataFrame schema."""
        bars = self.load_bars(symbol, timeframe)
        if not bars:
            return pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume", "spread"])
        return pd.DataFrame(
            {
                "ts": pd.DatetimeIndex([b.open_time for b in bars], tz="UTC").as_unit("ns"),
                "open": [b.open for b in bars],
                "high": [b.high for b in bars],
                "low": [b.low for b in bars],
                "close": [b.close for b in bars],
                "volume": [b.volume for b in bars],
                "spread": [float("nan") if b.spread is None else b.spread for b in bars],
            }
        )

    def export_parquet(self, symbol: str, timeframe: str) -> Path:
        df = self.to_dataframe(symbol, timeframe)
        path = self.parquet_dir / f"{symbol.upper()}_{timeframe.upper()}.parquet"
        df.to_parquet(path, index=False)
        return path

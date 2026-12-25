"""Binance public REST market data feed adapter (read-only).

Ports `research/live/src/apexlive/feed.py::BinancePublicFeed` behind the
`MarketDataFeed` protocol with endpoint failover, bounded retries, closed-bar
filtering, and injectable HTTP transport for deterministic offline testing.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from apex.data.timeframes import get_timeframe_spec, parse_timeframe
from apex.domain import Bar, DataQualityError, Timeframe
from apex.observability import MetricsRegistry, get_logger

__all__ = [
    "DEFAULT_BINANCE_ENDPOINTS",
    "DEFAULT_BINANCE_SYMBOL_MAP",
    "BinancePublicFeed",
]

_LOGGER = get_logger("apex.data.binance")

DEFAULT_BINANCE_ENDPOINTS: tuple[str, ...] = (
    "https://api.binance.com",
    "https://data-api.binance.vision",
)

DEFAULT_BINANCE_SYMBOL_MAP: dict[str, str] = {
    "BTCUSD": "BTCUSDT",
    "BTCUSDT": "BTCUSDT",
    "ETHUSD": "ETHUSDT",
    "ETHUSDT": "ETHUSDT",
}


def _default_http_get_json(url: str, timeout_s: float) -> object:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        msg = f"Refusing non-HTTPS URL for Binance public feed: {url!r}"
        raise DataQualityError(msg)
    req = urllib.request.Request(  # noqa: S310
        url,
        headers={"User-Agent": "APEX-DataFeed/1.0", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


class BinancePublicFeed:
    """Read-only Binance Spot public REST `MarketDataFeed` adapter."""

    def __init__(
        self,
        *,
        endpoints: tuple[str, ...] = DEFAULT_BINANCE_ENDPOINTS,
        symbol_map: Mapping[str, str] | None = None,
        timeout_s: float = 15.0,
        max_retries: int = 3,
        backoff_base_s: float = 0.5,
        http_get: Callable[[str, float], object] | None = None,
        clock: Callable[[], datetime] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        if not endpoints:
            msg = "At least one Binance REST endpoint is required"
            raise DataQualityError(msg)
        self._endpoints = tuple(ep.rstrip("/") for ep in endpoints)
        self._symbol_map = {
            k.upper(): v.upper()
            for k, v in (symbol_map or DEFAULT_BINANCE_SYMBOL_MAP).items()
        }
        self._timeout_s = timeout_s
        self._max_retries = max(1, max_retries)
        self._backoff_base_s = backoff_base_s
        self._http_get = http_get or _default_http_get_json
        self._clock = clock or (lambda: datetime.now(UTC))
        self._sleep = sleep_fn
        self._metrics = metrics
        self._last_clock_skew_ms: float = 0.0

    @property
    def last_clock_skew_ms(self) -> float:
        """Return the most recently measured server-minus-local clock skew (ms)."""
        return self._last_clock_skew_ms

    def _resolve_symbol(self, canonical_symbol: str) -> str:
        key = canonical_symbol.strip().upper()
        return self._symbol_map.get(key, key)

    def _request_json(
        self,
        path: str,
        params: Mapping[str, object] | None = None,
    ) -> object:
        query = f"?{urllib.parse.urlencode(params)}" if params else ""
        errors: list[str] = []
        for endpoint in self._endpoints:
            url = f"{endpoint}{path}{query}"
            for attempt in range(self._max_retries):
                try:
                    return self._http_get(url, self._timeout_s)
                except (
                    urllib.error.URLError,
                    TimeoutError,
                    OSError,
                    ValueError,
                ) as exc:
                    errors.append(f"{endpoint} attempt {attempt + 1}: {exc}")
                    if self._metrics is not None:
                        self._metrics.inc("apex.data.binance.request_errors")
                    if attempt + 1 < self._max_retries:
                        self._sleep(self._backoff_base_s * (2**attempt))
        msg = f"All Binance REST endpoints failed for {path}: {'; '.join(errors)}"
        raise DataQualityError(msg)

    def measure_clock_skew_ms(self) -> float:
        """Query `/api/v3/time` and return server-minus-local skew in ms."""
        local_ms = int(self._clock().astimezone(UTC).timestamp() * 1000)
        payload = self._request_json("/api/v3/time")
        if not isinstance(payload, Mapping) or "serverTime" not in payload:
            msg = f"Unexpected Binance /api/v3/time payload: {payload!r}"
            raise DataQualityError(msg)
        server_ms = int(payload["serverTime"])
        self._last_clock_skew_ms = float(server_ms - local_ms)
        if self._metrics is not None:
            self._metrics.set_gauge(
                "apex.data.binance.clock_skew_ms",
                self._last_clock_skew_ms,
            )
        return self._last_clock_skew_ms

    def fetch_closed_bars(
        self,
        symbol: str,
        timeframe: Timeframe | str,
        *,
        limit: int = 500,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> tuple[Bar, ...]:
        """Fetch strictly closed OHLCV bars from Binance `/api/v3/klines`."""
        if limit <= 0:
            msg = f"limit must be positive, got {limit}"
            raise DataQualityError(msg)
        tf = parse_timeframe(timeframe)
        spec = get_timeframe_spec(tf)
        exchange_sym = self._resolve_symbol(symbol)
        now_utc = self._clock().astimezone(UTC)
        cutoff = (
            min(now_utc, end_time.astimezone(UTC)) if end_time is not None else now_utc
        )

        # Request one extra bar to account for the still-open candle that gets filtered.
        params: dict[str, object] = {
            "symbol": exchange_sym,
            "interval": spec.binance_interval,
            "limit": min(1_000, limit + 1),
        }
        if start_time is not None:
            params["startTime"] = int(start_time.astimezone(UTC).timestamp() * 1000)
        if end_time is not None:
            params["endTime"] = int(end_time.astimezone(UTC).timestamp() * 1000)

        rows = self._request_json("/api/v3/klines", params)
        if not isinstance(rows, list):
            msg = f"Unexpected Binance klines payload type: {type(rows).__name__}"
            raise DataQualityError(msg)

        canonical = symbol.strip().upper()
        bars: list[Bar] = []
        for idx, row in enumerate(rows):
            if not isinstance(row, (list, tuple)) or len(row) < 7:
                msg = f"Malformed Binance kline row at index {idx}: {row!r}"
                raise DataQualityError(msg)
            open_ms = int(row[0])
            close_ms = int(row[6])
            open_dt = datetime.fromtimestamp(open_ms / 1000.0, tz=UTC)
            close_dt = datetime.fromtimestamp(close_ms / 1000.0, tz=UTC)
            # Only emit bars whose close_time <= cutoff (closed bars only).
            if close_dt > cutoff:
                continue
            try:
                bars.append(
                    Bar(
                        symbol=canonical,
                        timeframe=tf,
                        timestamp=open_dt,
                        open=float(row[1]),
                        high=float(row[2]),
                        low=float(row[3]),
                        close=float(row[4]),
                        volume=float(row[5]),
                        spread=None,
                    )
                )
            except ValueError as exc:
                msg = f"Invalid Binance kline OHLCV at index {idx}: {exc}"
                raise DataQualityError(msg) from exc

        result = tuple(bars[-limit:])
        if self._metrics is not None:
            self._metrics.inc("apex.data.binance.bars_fetched", float(len(result)))
        _LOGGER.debug(
            "Fetched closed Binance bars",
            extra={
                "extra_fields": {
                    "symbol": canonical,
                    "exchange_symbol": exchange_sym,
                    "timeframe": tf.value,
                    "count": len(result),
                }
            },
        )
        return result

    def fetch_bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        limit: int,
    ) -> tuple[Bar, ...]:
        """Fetch the most recent `limit` closed bars (implements `MarketDataFeed`)."""
        return self.fetch_closed_bars(symbol, timeframe, limit=limit)

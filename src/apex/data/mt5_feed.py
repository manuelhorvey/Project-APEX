"""MT5 read-only bridge market data feed adapter.

Ports `research/live/src/apexlive/mt5_feed.py` behind `MarketDataFeed` without
importing `apex.brokers` (respecting ADR-0005 Layer 2 boundaries via a local
structural `MT5BridgeClientProtocol`).
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, TypeVar

from apex.data.timeframes import get_timeframe_spec, parse_timeframe
from apex.domain import Bar, DataQualityError, Timeframe
from apex.observability import MetricsRegistry, get_logger

__all__ = [
    "DEFAULT_MT5_SYMBOL_MAP",
    "MT5BridgeClientProtocol",
    "MT5MarketDataFeed",
    "server_wall_to_utc",
]

_LOGGER = get_logger("apex.data.mt5_feed")
_T = TypeVar("_T")

DEFAULT_MT5_SYMBOL_MAP: dict[str, str] = {
    "EURUSD": "EURUSD",
    "GBPUSD": "GBPUSD",
    "USDJPY": "USDJPY",
    "USDCHF": "USDCHF",
    "AUDUSD": "AUDUSD",
    "NZDUSD": "NZDUSD",
    "USDCAD": "USDCAD",
    "EURGBP": "EURGBP",
    "GBPJPY": "GBPJPY",
    "EURJPY": "EURJPY",
    "AUDJPY": "AUDJPY",
    "AUDCAD": "AUDCAD",
    "GBPCHF": "GBPCHF",
    "CHFJPY": "CHFJPY",
    "NZDJPY": "NZDJPY",
    "XAUUSD": "XAUUSD",
    "XAGUSD": "XAGUSD",
    "WTI": "USOIL",
    "BRENT": "UKOIL",
    "NATGAS": "XNGUSD",
    "BTCUSD": "BTCUSD",
}


class MT5BridgeClientProtocol(Protocol):
    """Minimal read-only MT5 client protocol consumed by `MT5MarketDataFeed`."""

    def symbol_select(self, symbol: str, enable: bool = True) -> bool:
        """Ensure `symbol` is selected in MT5 MarketWatch."""
        ...

    def symbol_info(self, symbol: str) -> Mapping[str, Any] | None:
        """Return symbol metadata dict (including `point`)."""
        ...

    def symbol_info_tick(self, symbol: str) -> Mapping[str, Any] | None:
        """Return latest tick dict (including `time`)."""
        ...

    def copy_rates_from_pos(
        self,
        symbol: str,
        timeframe: str,
        start_pos: int,
        count: int,
    ) -> Sequence[Mapping[str, Any]] | None:
        """Fetch `count` bars starting from `start_pos` (0 = current bar)."""
        ...

    def close(self) -> None:
        """Close the underlying bridge transport."""
        ...


def server_wall_to_utc(server_wall: datetime, utc_offset_hours: float) -> datetime:
    """Convert an MT5 server wall-clock datetime (encoded as UTC epoch) to UTC."""
    wall_utc = (
        server_wall.replace(tzinfo=UTC)
        if server_wall.tzinfo is None
        else server_wall.astimezone(UTC)
    )
    return wall_utc - timedelta(hours=utc_offset_hours)


class MT5MarketDataFeed:
    """Read-only MT5 bridge `MarketDataFeed` adapter with reconnect and retries."""

    def __init__(
        self,
        bridge_factory: Callable[[], MT5BridgeClientProtocol],
        *,
        symbol_map: Mapping[str, str] | None = None,
        server_utc_offset_hours: float = 0.0,
        reference_symbol: str = "BTCUSD",
        fresh_tick_max_age_s: float = 60.0,
        max_retries: int = 3,
        backoff_base_s: float = 0.5,
        clock: Callable[[], datetime] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._bridge_factory = bridge_factory
        self._symbol_map = {
            k.upper(): v for k, v in (symbol_map or DEFAULT_MT5_SYMBOL_MAP).items()
        }
        self._server_utc_offset_hours = server_utc_offset_hours
        self._reference_symbol = reference_symbol
        self._fresh_tick_max_age_s = fresh_tick_max_age_s
        self._max_retries = max(1, max_retries)
        self._backoff_base_s = backoff_base_s
        self._clock = clock or (lambda: datetime.now(UTC))
        self._sleep = sleep_fn
        self._metrics = metrics
        self._client: MT5BridgeClientProtocol | None = None
        self._points: dict[str, float] = {}
        self._last_clock_skew_ms: float = 0.0

    @property
    def last_clock_skew_ms(self) -> float:
        """Return the most recently measured server-minus-local clock skew (ms)."""
        return self._last_clock_skew_ms

    def close(self) -> None:
        """Close the cached bridge client, if open."""
        if self._client is not None:
            with contextlib.suppress(Exception):
                self._client.close()
            self._client = None

    def _get_client(self) -> MT5BridgeClientProtocol:
        if self._client is None:
            self._client = self._bridge_factory()
        return self._client

    def _call(self, fn: Callable[[MT5BridgeClientProtocol], _T]) -> _T:
        errors: list[str] = []
        for attempt in range(self._max_retries):
            try:
                client = self._get_client()
                return fn(client)
            except Exception as exc:
                errors.append(f"attempt {attempt + 1}: {exc}")
                if self._metrics is not None:
                    self._metrics.inc("apex.data.mt5_feed.errors")
                self.close()
                if attempt + 1 < self._max_retries:
                    self._sleep(self._backoff_base_s * (2**attempt))
        msg = f"MT5 read-only bridge request failed: {'; '.join(errors)}"
        raise DataQualityError(msg)

    def _resolve_broker_symbol(self, canonical_symbol: str) -> str:
        key = canonical_symbol.strip().upper()
        return self._symbol_map.get(key, key)

    def _get_point(self, broker_symbol: str) -> float | None:
        if broker_symbol in self._points:
            return self._points[broker_symbol]

        def _read_point(client: MT5BridgeClientProtocol) -> float | None:
            client.symbol_select(broker_symbol, True)
            info = client.symbol_info(broker_symbol)
            if not info or info.get("point") is None:
                return None
            return float(info["point"])

        point: float | None = self._call(_read_point)
        if point is not None:
            self._points[broker_symbol] = point
        return point

    def measure_clock_skew_ms(self) -> float:
        """Estimate server-minus-local clock skew using a fresh reference tick."""
        local = self._clock().astimezone(UTC)
        local_ms = int(local.timestamp() * 1000)

        def _read_tick(client: MT5BridgeClientProtocol) -> Mapping[str, Any] | None:
            client.symbol_select(self._reference_symbol, True)
            return client.symbol_info_tick(self._reference_symbol)

        tick: Mapping[str, Any] | None = self._call(_read_tick)
        if tick and tick.get("time") is not None:
            raw_time = tick["time"]
            server_wall = (
                raw_time
                if isinstance(raw_time, datetime)
                else datetime.fromtimestamp(int(raw_time), tz=UTC)
            )
            server_utc = server_wall_to_utc(server_wall, self._server_utc_offset_hours)
            if abs((local - server_utc).total_seconds()) <= self._fresh_tick_max_age_s:
                server_ms = int(server_utc.timestamp() * 1000)
                self._last_clock_skew_ms = float(server_ms - local_ms)
                return self._last_clock_skew_ms

        self._last_clock_skew_ms = 0.0
        return self._last_clock_skew_ms

    def fetch_bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        limit: int,
    ) -> tuple[Bar, ...]:
        """Fetch the most recent `limit` closed bars from the MT5 bridge."""
        if limit <= 0:
            msg = f"limit must be positive, got {limit}"
            raise DataQualityError(msg)
        tf = parse_timeframe(timeframe)
        spec = get_timeframe_spec(tf)
        canonical = symbol.strip().upper()
        broker_sym = self._resolve_broker_symbol(canonical)
        point = self._get_point(broker_sym)
        cutoff = self._clock().astimezone(UTC)

        # Fetch limit + 2 bars from pos 0 so dropping an open bar still yields limit.
        request_count = limit + 2

        def _read_rates(
            client: MT5BridgeClientProtocol,
        ) -> Sequence[Mapping[str, Any]] | None:
            client.symbol_select(broker_sym, True)
            return client.copy_rates_from_pos(broker_sym, tf.value, 0, request_count)

        rows: Sequence[Mapping[str, Any]] | None = self._call(_read_rates)
        if not rows:
            return ()

        bars: list[Bar] = []
        for idx, row in enumerate(rows):
            raw_time = row.get("time")
            if raw_time is None:
                msg = f"MT5 rate row {idx} missing 'time' field for {broker_sym}"
                raise DataQualityError(msg)
            server_wall = (
                raw_time
                if isinstance(raw_time, datetime)
                else datetime.fromtimestamp(int(raw_time), tz=UTC)
            )
            open_time = server_wall_to_utc(server_wall, self._server_utc_offset_hours)
            close_time = open_time + timedelta(seconds=spec.duration_seconds)
            if close_time > cutoff:
                continue

            spread_price: float | None = None
            if row.get("spread") is not None and point is not None:
                spread_price = float(row["spread"]) * point
            raw_vol = row.get("tick_volume", row.get("volume", 0.0))
            volume = 0.0 if raw_vol is None else float(raw_vol)

            try:
                bars.append(
                    Bar(
                        symbol=canonical,
                        timeframe=tf,
                        timestamp=open_time,
                        open=float(row["open"]),
                        high=float(row["high"]),
                        low=float(row["low"]),
                        close=float(row["close"]),
                        volume=volume,
                        spread=spread_price,
                    )
                )
            except (KeyError, TypeError, ValueError) as exc:
                msg = f"Invalid MT5 bar row {idx} for {broker_sym}: {exc}"
                raise DataQualityError(msg) from exc

        bars.sort(key=lambda b: b.timestamp)
        result = tuple(bars[-limit:])
        if self._metrics is not None:
            self._metrics.inc("apex.data.mt5_feed.bars_fetched", float(len(result)))
        _LOGGER.debug(
            "Fetched closed MT5 bars",
            extra={
                "extra_fields": {
                    "symbol": canonical,
                    "broker_symbol": broker_sym,
                    "timeframe": tf.value,
                    "count": len(result),
                }
            },
        )
        return result

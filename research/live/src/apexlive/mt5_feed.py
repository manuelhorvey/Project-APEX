"""Read-only MT5 bridge feed adapter for closed bars.

Talks only to the APEX read-only bridge (default 127.0.0.1:18812). The bridge
rejects trading functions; this adapter never calls them. MT5 timestamps are
broker server wall-clock values labelled as UTC by the bridge conversion.
On Exness-MT5Trial9 the server clock is UTC (offset 0), measured 2026-12-25.
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from apexlive.feed import (
    DataFeedAdapter,
    DataQualityReport,
    FeedBar,
    FeedError,
    get_timeframe_spec,
    validate_bars,
)

DEFAULT_SYMBOL_MAP: dict[str, str] = {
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


class Mt5Bridge(Protocol):
    """Minimal read-only bridge surface used by the feed adapter."""

    def initialize_from_env(self) -> object: ...

    def symbol_select(self, symbol: str, enable: bool = True) -> bool: ...

    def symbol_info(self, symbol: str) -> dict[str, Any] | None: ...

    def symbol_info_tick(self, symbol: str) -> dict[str, Any] | None: ...

    def copy_rates_from_pos(
        self, symbol: str, timeframe: str, start_pos: int, count: int
    ) -> Any: ...

    def copy_rates_range(
        self,
        symbol: str,
        timeframe: str,
        start: datetime,
        end: datetime,
    ) -> Any: ...

    def close(self) -> None: ...


BridgeFactory = Callable[[], Mt5Bridge]


def server_wall_to_utc(server_wall: datetime, offset_hours: float) -> datetime:
    """Convert a server wall-clock timestamp labelled UTC into true UTC."""
    if server_wall.tzinfo is None:
        server_wall = server_wall.replace(tzinfo=UTC)
    return server_wall.astimezone(UTC) - timedelta(hours=offset_hours)


def utc_to_server_wall(utc_time: datetime, offset_hours: float) -> datetime:
    """Convert true UTC into the server wall clock labelled as UTC."""
    if utc_time.tzinfo is None:
        utc_time = utc_time.replace(tzinfo=UTC)
    return utc_time.astimezone(UTC) + timedelta(hours=offset_hours)


class Mt5BridgeAdapter(DataFeedAdapter):
    """Closed-bar adapter over the read-only MT5 bridge."""

    def __init__(
        self,
        *,
        bridge_factory: BridgeFactory,
        symbol_map: dict[str, str] | None = None,
        server_utc_offset_hours: float = 0.0,
        close_safety_margin_s: float = 1.0,
        max_retries: int = 3,
        backoff_base_s: float = 0.5,
        clock_fn: Callable[[], datetime] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        reference_symbol: str = "BTCUSD",
        fresh_tick_max_age_s: float = 180.0,
    ) -> None:
        self._factory = bridge_factory
        self.symbol_map = dict(DEFAULT_SYMBOL_MAP)
        if symbol_map:
            self.symbol_map.update(symbol_map)
        self.server_utc_offset_hours = float(server_utc_offset_hours)
        self.close_safety_margin_s = float(close_safety_margin_s)
        self.max_retries = int(max_retries)
        self.backoff_base_s = float(backoff_base_s)
        self._clock = clock_fn or (lambda: datetime.now(UTC))
        self._sleep = sleep_fn
        self.reference_symbol = reference_symbol
        self.fresh_tick_max_age_s = float(fresh_tick_max_age_s)
        self._bridge: Mt5Bridge | None = None
        self._points: dict[str, float] = {}
        self.last_clock_skew_ms: float = 0.0
        self.last_quality: DataQualityReport | None = None
        self.reconnects: int = 0

    @property
    def source_name(self) -> str:
        return "exness_mt5_bridge"

    def check_health(self) -> tuple[bool, str]:
        """Active read probe against the MT5 bridge to detect hung connections."""
        try:
            bridge = self._connect()
            tick = bridge.symbol_info_tick(self.reference_symbol)
            if tick is None:
                self._reset()
                return False, f"symbol_info_tick({self.reference_symbol}) returned None"
            return True, "ok"
        except Exception as exc:
            self._reset()
            return False, str(exc)

    def close(self) -> None:
        if self._bridge is not None:
            try:
                self._bridge.close()
            finally:
                self._bridge = None

    def _connect(self) -> Mt5Bridge:
        if self._bridge is None:
            bridge = self._factory()
            bridge.initialize_from_env()
            self._bridge = bridge
        return self._bridge

    def _reset(self) -> None:
        if self._bridge is not None:
            with contextlib.suppress(Exception):
                self._bridge.close()
            self._bridge = None
            self.reconnects += 1

    def _call(self, fn: Callable[[Mt5Bridge], Any]) -> Any:
        errors: list[str] = []
        for attempt in range(self.max_retries):
            try:
                return fn(self._connect())
            except Exception as exc:
                errors.append(f"attempt {attempt + 1}: {exc}")
                self._reset()
                if attempt + 1 < self.max_retries:
                    self._sleep(self.backoff_base_s * (2**attempt))
        raise FeedError("MT5 bridge request failed: " + "; ".join(errors))

    def _broker_symbol(self, symbol: str) -> str:
        key = symbol.upper()
        return self.symbol_map.get(key, key)

    def _point(self, broker_symbol: str) -> float | None:
        if broker_symbol in self._points:
            return self._points[broker_symbol]

        def _read(bridge: Mt5Bridge) -> float | None:
            bridge.symbol_select(broker_symbol, True)
            info = bridge.symbol_info(broker_symbol)
            if not info or info.get("point") is None:
                return None
            return float(info["point"])

        point_obj = self._call(_read)
        point = None if point_obj is None else float(point_obj)
        if point is not None:
            self._points[broker_symbol] = point
        return point

    def fetch_server_time_ms(self) -> int:
        local = self._clock()
        local_ms = int(local.timestamp() * 1000)

        def _tick(bridge: Mt5Bridge) -> dict[str, Any] | None:
            bridge.symbol_select(self.reference_symbol, True)
            tick = bridge.symbol_info_tick(self.reference_symbol)
            return None if tick is None else dict(tick)

        tick = self._call(_tick)
        if tick and tick.get("time") is not None:
            server_wall = datetime.fromtimestamp(int(tick["time"]), tz=UTC)
            server_utc = server_wall_to_utc(server_wall, self.server_utc_offset_hours)
            age_s = abs((local - server_utc).total_seconds())
            if age_s <= self.fresh_tick_max_age_s:
                server_ms = int(server_utc.timestamp() * 1000)
                self.last_clock_skew_ms = float(server_ms - local_ms)
                return server_ms
        self.last_clock_skew_ms = 0.0
        return local_ms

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
        broker = self._broker_symbol(symbol)
        now = self._clock()
        cutoff = now - timedelta(seconds=self.close_safety_margin_s)
        if end_time is not None:
            end_utc = end_time if end_time.tzinfo else end_time.replace(tzinfo=UTC)
            cutoff = min(cutoff, end_utc.astimezone(UTC))
        point = self._point(broker)
        fetched_at = now

        def _load(bridge: Mt5Bridge) -> Any:
            bridge.symbol_select(broker, True)
            if start_time is None:
                return bridge.copy_rates_from_pos(broker, spec.name, 0, max(2, int(limit) + 2))
            start_utc = start_time if start_time.tzinfo else start_time.replace(tzinfo=UTC)
            server_start = utc_to_server_wall(
                start_utc.astimezone(UTC), self.server_utc_offset_hours
            )
            server_end = utc_to_server_wall(
                cutoff + timedelta(seconds=spec.duration_seconds),
                self.server_utc_offset_hours,
            )
            return bridge.copy_rates_range(broker, spec.name, server_start, server_end)

        frame = self._call(_load)
        bars = self._frame_to_bars(
            frame,
            canonical=symbol.upper(),
            timeframe=spec.name,
            duration_s=spec.duration_seconds,
            point=point,
            cutoff=cutoff,
            fetched_at=fetched_at,
        )
        if start_time is not None:
            start_utc = (
                start_time if start_time.tzinfo else start_time.replace(tzinfo=UTC)
            ).astimezone(UTC)
            bars = [b for b in bars if b.open_time >= start_utc]
        cleaned, report = validate_bars(bars, spec.name, clock_skew_ms=self.last_clock_skew_ms)
        self.last_quality = report
        if start_time is None and len(cleaned) > limit:
            cleaned = cleaned[-limit:]
        return cleaned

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
        last = (
            last_open_time if last_open_time.tzinfo else last_open_time.replace(tzinfo=UTC)
        ).astimezone(UTC)
        start = last + timedelta(seconds=spec.duration_seconds)
        bars = self.fetch_closed_bars(symbol, timeframe, start_time=start)
        return [b for b in bars if b.open_time > last]

    def _frame_to_bars(
        self,
        frame: Any,
        *,
        canonical: str,
        timeframe: str,
        duration_s: int,
        point: float | None,
        cutoff: datetime,
        fetched_at: datetime,
    ) -> list[FeedBar]:
        if frame is None:
            return []
        rows: Sequence[Any]
        rows = frame.to_dict(orient="records") if hasattr(frame, "to_dict") else list(frame)
        out: list[FeedBar] = []
        for row in rows:
            raw_time = row["time"]
            if isinstance(raw_time, datetime):
                server_wall = raw_time
            else:
                server_wall = datetime.fromtimestamp(int(raw_time), tz=UTC)
            open_time = server_wall_to_utc(server_wall, self.server_utc_offset_hours)
            close_time = open_time + timedelta(seconds=duration_s)
            if close_time > cutoff:
                continue
            spread_price: float | None = None
            if row.get("spread") is not None and point is not None:
                spread_price = float(row["spread"]) * point
            volume = row.get("tick_volume", row.get("volume", 0.0))
            out.append(
                FeedBar(
                    symbol=canonical,
                    timeframe=timeframe,
                    open_time=open_time,
                    close_time=close_time,
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    volume=float(volume or 0.0),
                    spread=spread_price,
                    source=self.source_name,
                    fetched_at=fetched_at,
                )
            )
        return out

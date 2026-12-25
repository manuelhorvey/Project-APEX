"""Read-only MT5 bridge client implementing `MT5BridgeContract`.

Enforces the read-only whitelist on the client side as defense-in-depth,
supports bounded reconnects with exponential backoff, per-call timeouts,
and an active read-only health probe.
"""

from __future__ import annotations

import contextlib
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from apex.brokers.mt5_bridge.protocol import (
    BridgeTimeoutError,
    BridgeTransport,
    BridgeTransportError,
    RpcRequest,
    RpcResponse,
    TcpBridgeTransport,
)
from apex.brokers.mt5_bridge.whitelist import (
    READ_ONLY_RPC_METHODS,
    ReadOnlyViolationError,
    assert_method_allowed,
)
from apex.domain import Bar, BrokerError, Timeframe
from apex.observability import MetricsRegistry, get_logger

__all__ = [
    "MT5ReadOnlyClient",
    "check_bridge_health",
]

_LOGGER = get_logger("apex.brokers.mt5_bridge.client")


def _to_epoch_seconds(value: datetime | int) -> int:
    if isinstance(value, datetime):
        dt = (
            value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        )
        return int(dt.timestamp())
    return int(value)


def _unpack_rows(payload: object) -> list[dict[str, Any]]:
    if payload is None:
        return []
    if isinstance(payload, Mapping) and payload.get("__ndarray__"):
        cols = payload.get("columns")
        rows = payload.get("rows")
        if not isinstance(cols, list) or not isinstance(rows, list):
            msg = "Malformed __ndarray__ payload from MT5 bridge"
            raise BrokerError(msg)
        return [
            {str(col): row[idx] for idx, col in enumerate(cols)}
            for row in rows
            if isinstance(row, list) and len(row) == len(cols)
        ]
    if isinstance(payload, list):
        return [dict(item) for item in payload if isinstance(item, Mapping)]
    msg = f"Unexpected MT5 tabular payload type: {type(payload).__name__}"
    raise BrokerError(msg)


class MT5ReadOnlyClient:
    """Strictly read-only MT5 client implementing `MT5BridgeContract`."""

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 18812,
        timeout_s: float = 15.0,
        max_retries: int = 3,
        backoff_base_s: float = 0.5,
        account_currency_unit_factor: float = 1.0,
        transport_factory: Callable[[], BridgeTransport] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._host = host
        self._port = port
        self._timeout_s = timeout_s
        self._max_retries = max(1, max_retries)
        self._backoff_base_s = backoff_base_s
        self._unit_factor = account_currency_unit_factor
        self._transport_factory = transport_factory or (
            lambda: TcpBridgeTransport(host=self._host, port=self._port)
        )
        self._sleep = sleep_fn
        self._metrics = metrics
        self._transport: BridgeTransport | None = None

    def server_whitelist(self) -> frozenset[str]:
        """Return the set of read-only RPC methods permitted by the bridge."""
        return READ_ONLY_RPC_METHODS

    def close(self) -> None:
        """Close the active transport connection if open."""
        if self._transport is not None:
            with contextlib.suppress(Exception):
                self._transport.close()
            self._transport = None

    def _get_transport(self) -> BridgeTransport:
        if self._transport is None:
            self._transport = self._transport_factory()
        return self._transport

    def _send(self, request: RpcRequest) -> RpcResponse:
        errors: list[str] = []
        for attempt in range(self._max_retries):
            try:
                transport = self._get_transport()
                resp = transport.send_request(request, self._timeout_s)
            except (BridgeTimeoutError, BridgeTransportError, OSError) as exc:
                errors.append(f"attempt {attempt + 1}: {exc}")
                if self._metrics is not None:
                    self._metrics.inc("apex.brokers.mt5.transport_errors")
                self.close()
                if attempt + 1 < self._max_retries:
                    self._sleep(self._backoff_base_s * (2**attempt))
                continue

            if not resp.ok:
                if resp.error_code == "READ_ONLY_VIOLATION":
                    raise ReadOnlyViolationError(resp.error)
                msg = f"MT5 bridge error ({resp.error_code or 'ERROR'}): {resp.error}"
                raise BrokerError(msg)
            return resp

        msg = (
            f"MT5 bridge request {request.action}/{request.method} failed after "
            f"{self._max_retries} attempts: {'; '.join(errors)}"
        )
        raise BridgeTransportError(msg)

    def call_readonly(
        self,
        method: str,
        *args: object,
        **kwargs: object,
    ) -> object:
        """Invoke a whitelisted read-only MT5 RPC method."""
        assert_method_allowed(method)
        req = RpcRequest(
            action="call",
            method=method,
            args=args,
            kwargs=kwargs,
            request_id=uuid.uuid4().hex[:12],
        )
        return self._send(req).result

    def ping(self) -> bool:
        """Return True if the MT5 bridge responds to a ping probe."""
        try:
            resp = self._send(
                RpcRequest(action="ping", request_id=uuid.uuid4().hex[:12])
            )
            return isinstance(resp.result, str) and bool(resp.result)
        except BrokerError:
            return False

    def terminal_info(self) -> dict[str, Any] | None:
        """Return MT5 `terminal_info` dict or None."""
        res = self.call_readonly("terminal_info")
        return dict(res) if isinstance(res, Mapping) else None

    def account_info(self) -> dict[str, Any] | None:
        """Return MT5 `account_info` dict or None."""
        res = self.call_readonly("account_info")
        return dict(res) if isinstance(res, Mapping) else None

    def get_account_equity_usd(self) -> float:
        """Return current account equity converted to USD."""
        info = self.account_info()
        if not info or info.get("equity") is None:
            msg = "MT5 account_info returned no equity"
            raise BrokerError(msg)
        equity_acct = float(info["equity"])
        currency = str(info.get("currency", "USD")).upper()
        factor = 100.0 if currency == "USC" else self._unit_factor
        return equity_acct / factor

    def symbol_select(self, symbol: str, enable: bool = True) -> bool:
        """Ensure `symbol` is selected in MT5 MarketWatch."""
        return bool(self.call_readonly("symbol_select", symbol, enable))

    def symbol_info(self, symbol: str) -> dict[str, Any] | None:
        """Return MT5 `symbol_info` dict or None."""
        res = self.call_readonly("symbol_info", symbol)
        return dict(res) if isinstance(res, Mapping) else None

    def symbol_info_tick(self, symbol: str) -> dict[str, Any] | None:
        """Return MT5 `symbol_info_tick` dict or None."""
        res = self.call_readonly("symbol_info_tick", symbol)
        return dict(res) if isinstance(res, Mapping) else None

    def copy_rates_from_pos(
        self,
        symbol: str,
        timeframe: str,
        start_pos: int,
        count: int,
    ) -> list[dict[str, Any]]:
        """Fetch `count` OHLCV rate dicts starting at `start_pos`."""
        res = self.call_readonly(
            "copy_rates_from_pos",
            symbol,
            timeframe,
            start_pos,
            count,
        )
        return _unpack_rows(res)

    def copy_rates_range(
        self,
        symbol: str,
        timeframe: str,
        date_from: datetime | int,
        date_to: datetime | int,
    ) -> list[dict[str, Any]]:
        """Fetch OHLCV rate dicts between `date_from` and `date_to`."""
        res = self.call_readonly(
            "copy_rates_range",
            symbol,
            timeframe,
            _to_epoch_seconds(date_from),
            _to_epoch_seconds(date_to),
        )
        return _unpack_rows(res)

    def positions_get(self, **kwargs: object) -> Sequence[Mapping[str, Any]]:
        """Return currently open positions (read-only)."""
        res = self.call_readonly("positions_get", **kwargs)
        return _unpack_rows(res)

    def orders_get(self, **kwargs: object) -> Sequence[Mapping[str, Any]]:
        """Return active pending orders (read-only)."""
        res = self.call_readonly("orders_get", **kwargs)
        return _unpack_rows(res)

    def history_deals_get(
        self,
        date_from: datetime | int,
        date_to: datetime | int,
    ) -> Sequence[Mapping[str, Any]]:
        """Return historical deals in UTC range (read-only)."""
        res = self.call_readonly(
            "history_deals_get",
            _to_epoch_seconds(date_from),
            _to_epoch_seconds(date_to),
        )
        return _unpack_rows(res)

    def get_bars(
        self,
        broker_symbol: str,
        timeframe: Timeframe,
        limit: int,
    ) -> tuple[Bar, ...]:
        """Fetch historical `Bar` objects from MT5 without placing orders."""
        if limit <= 0:
            msg = f"limit must be positive, got {limit}"
            raise BrokerError(msg)
        self.symbol_select(broker_symbol, True)
        info = self.symbol_info(broker_symbol)
        point = (
            float(info["point"])
            if info is not None and info.get("point") is not None
            else None
        )
        rows = self.copy_rates_from_pos(broker_symbol, timeframe.value, 0, limit)
        bars: list[Bar] = []
        for row in rows:
            ts = datetime.fromtimestamp(int(row["time"]), tz=UTC)
            spread_val = (
                float(row["spread"]) * point
                if row.get("spread") is not None and point is not None
                else None
            )
            raw_vol = row.get("tick_volume", row.get("volume", 0.0))
            bars.append(
                Bar(
                    symbol=broker_symbol,
                    timeframe=timeframe,
                    timestamp=ts,
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    volume=0.0 if raw_vol is None else float(raw_vol),
                    spread=spread_val,
                )
            )
        bars.sort(key=lambda b: b.timestamp)
        return tuple(bars[-limit:])

    # Explicit client-side refusal of trading / order-book mutation calls.
    def order_send(self, *_args: object, **_kwargs: object) -> object:
        """Unconditionally refused: APEX MT5 bridge is strictly read-only."""
        assert_method_allowed("order_send")
        return None  # pragma: no cover

    def order_check(self, *_args: object, **_kwargs: object) -> object:
        """Unconditionally refused: APEX MT5 bridge is strictly read-only."""
        assert_method_allowed("order_check")
        return None  # pragma: no cover

    def market_book_add(self, *_args: object, **_kwargs: object) -> object:
        """Unconditionally refused: market_book_* is blocked on the read-only bridge."""
        assert_method_allowed("market_book_add")
        return None  # pragma: no cover

    def market_book_get(self, *_args: object, **_kwargs: object) -> object:
        """Unconditionally refused: market_book_* is blocked on the read-only bridge."""
        assert_method_allowed("market_book_get")
        return None  # pragma: no cover

    def market_book_release(self, *_args: object, **_kwargs: object) -> object:
        """Unconditionally refused: market_book_* is blocked on the read-only bridge."""
        assert_method_allowed("market_book_release")
        return None  # pragma: no cover


def check_bridge_health(
    client: MT5ReadOnlyClient,
    *,
    reference_symbol: str = "BTCUSD",
) -> tuple[bool, str]:
    """Active read-only probe detecting hung bridges, not just closed ports."""
    try:
        ti = client.terminal_info()
        if not ti:
            return (False, "terminal_info returned empty/None")
        if ti.get("connected") is False:
            return (False, "terminal reports connected=False")
        tick = client.symbol_info_tick(reference_symbol)
        if tick is None:
            return (False, f"symbol_info_tick({reference_symbol}) returned None")
        return (True, "ok")
    except Exception as exc:
        _LOGGER.warning(
            "MT5 bridge active health check failed",
            extra={"extra_fields": {"error": str(exc)}},
        )
        return (False, str(exc))

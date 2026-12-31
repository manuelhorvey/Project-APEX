"""Strictly read-only RPyC client for the Wine MT5 data bridge (127.0.0.1:18812)."""

from __future__ import annotations

import ast
import contextlib
import importlib
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

from apex.brokers.mt5_bridge.client import MT5ReadOnlyClient, _unpack_rows
from apex.brokers.mt5_bridge.protocol import (
    BridgeTimeoutError,
    BridgeTransportError,
    RpcRequest,
    RpcResponse,
)
from apex.brokers.mt5_bridge.whitelist import ReadOnlyViolationError

__all__ = [
    "RPYC_READ_ONLY_METHODS",
    "MT5RpycReadOnlyClient",
    "StrictRpycReadOnlyTransport",
    "materialize_rpyc",
]

# Only queries. No trading, login, shutdown or MarketWatch changes.
RPYC_READ_ONLY_METHODS: frozenset[str] = frozenset(
    {
        "version",
        "last_error",
        "terminal_info",
        "account_info",
        "symbols_total",
        "symbols_get",
        "symbol_info",
        "symbol_info_tick",
        "copy_rates_from",
        "copy_rates_from_pos",
        "copy_rates_range",
        "copy_ticks_from",
        "copy_ticks_range",
        "orders_total",
        "orders_get",
        "positions_total",
        "positions_get",
        "history_orders_total",
        "history_orders_get",
        "history_deals_total",
        "history_deals_get",
    }
)


def materialize_rpyc(obj: object) -> object:
    """Recursively copy RPyC netrefs to local values without pickling (PR #79)."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    # Netrefs pretend to be the remote built-in type. Avoid probing remote
    # lists for dict attributes.
    if isinstance(obj, (list, tuple)):
        return [materialize_rpyc(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): materialize_rpyc(v) for k, v in obj.items()}
    items_fn = getattr(obj, "items", None)
    if callable(items_fn):
        return {str(k): materialize_rpyc(v) for k, v in items_fn()}
    if isinstance(obj, Iterable):
        return [materialize_rpyc(x) for x in obj]
    return str(obj)


def _is_netref(obj: object) -> bool:
    return type(obj).__module__.startswith("rpyc.core.netref")


def _copy_result(obj: object) -> object:
    # A single repr request copies a large bar array far faster than one request
    # per field. literal_eval accepts literals only; fall back for other values.
    if _is_netref(obj):
        text = repr(obj)
        try:
            return materialize_rpyc(ast.literal_eval(text))
        except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
            return materialize_rpyc(obj)
    return materialize_rpyc(obj)


def _assert_allowed(method: str) -> None:
    if method not in RPYC_READ_ONLY_METHODS:
        msg = f"MT5 method {method!r} is rejected by the strict read-only RPyC feed"
        raise ReadOnlyViolationError(msg)


def _validate_endpoint(host: str, port: int) -> None:
    if port != 18812:
        msg = (
            f"RPyC read-only feed refuses port {port}; "
            "only read-only port 18812 is allowed"
        )
        raise ReadOnlyViolationError(msg)
    if host not in ("127.0.0.1", "localhost", "::1"):
        msg = f"RPyC read-only feed requires a loopback host, got {host!r}"
        raise ReadOnlyViolationError(msg)


def _wire(value: object) -> object:
    if isinstance(value, datetime):
        dt = (
            value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        )
        return int(dt.timestamp())
    return value


class StrictRpycReadOnlyTransport:
    """Short-lived RPyC connections; each result is copied before disconnecting."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 18812,
        *,
        connect: Callable[..., Any] | None = None,
    ) -> None:
        _validate_endpoint(host, port)
        self._host = host
        self._port = port
        self._connect = connect

    def send_request(self, request: RpcRequest, timeout_s: float) -> RpcResponse:
        if request.action == "call":
            _assert_allowed(request.method)
        elif request.action != "ping":
            msg = f"RPyC action {request.action!r} is rejected by the read-only feed"
            raise ReadOnlyViolationError(msg)

        connect = self._connect
        if connect is None:
            try:
                connect = importlib.import_module("rpyc").connect
            except ImportError as exc:
                msg = "RPyC feed requires the 'mt5' extra: uv sync --extra mt5"
                raise BridgeTransportError(msg) from exc
        if connect is None:
            raise BridgeTransportError("RPyC connector is unavailable")
        conn: Any = None
        try:
            conn = connect(
                self._host,
                self._port,
                config={
                    # The bridge reads the argument lists, as with apex_mt5.py.
                    "allow_public_attrs": True,
                    "allow_pickle": False,
                    "sync_request_timeout": timeout_s,
                },
            )
            root = conn.root
            banner = materialize_rpyc(root.ping())
            if banner != "apex-mt5-bridge":
                msg = f"Unexpected service on {self._host}:{self._port}"
                raise BridgeTransportError(msg)
            if request.action == "ping":
                result: object = banner
            else:
                result = _copy_result(
                    root.call(
                        request.method,
                        [_wire(a) for a in request.args],
                        {k: _wire(v) for k, v in request.kwargs.items()},
                    )
                )
            return RpcResponse(ok=True, result=result, request_id=request.request_id)
        except PermissionError as exc:
            return RpcResponse(
                ok=False,
                error=str(exc),
                error_code="READ_ONLY_VIOLATION",
                request_id=request.request_id,
            )
        except BridgeTransportError:
            raise
        except TimeoutError as exc:
            msg = f"RPyC read-only MT5 bridge timed out: {exc}"
            raise BridgeTimeoutError(msg.splitlines()[0]) from None
        except Exception as exc:
            msg = (
                f"RPyC read-only MT5 bridge request failed: {type(exc).__name__}: {exc}"
            )
            raise BridgeTransportError(msg.splitlines()[0]) from None
        finally:
            if conn is not None:
                with contextlib.suppress(Exception):
                    conn.close()

    def close(self) -> None:
        """Connections are already closed after every request."""


class MT5RpycReadOnlyClient(MT5ReadOnlyClient):
    """Read-only MT5 client for the live RPyC bridge; cannot reach port 18813."""

    supports_market_snapshot = True

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 18812,
        timeout_s: float = 10.0,
        max_retries: int = 2,
        backoff_base_s: float = 1.0,
        connect: Callable[..., Any] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        _validate_endpoint(host, port)
        self._unavailable_until = 0.0
        self._last_failure = ""
        super().__init__(
            host=host,
            port=port,
            timeout_s=timeout_s,
            max_retries=max_retries,
            backoff_base_s=backoff_base_s,
            transport_factory=lambda: StrictRpycReadOnlyTransport(
                host, port, connect=connect
            ),
            sleep_fn=sleep_fn,
        )

    def server_whitelist(self) -> frozenset[str]:
        return RPYC_READ_ONLY_METHODS

    def call_readonly(self, method: str, *args: object, **kwargs: object) -> object:
        _assert_allowed(method)
        if time.monotonic() < self._unavailable_until:
            msg = (
                "RPyC read-only bridge cooling down after failure: "
                f"{self._last_failure}"
            )
            raise BridgeTransportError(msg)
        try:
            return super().call_readonly(method, *args, **kwargs)
        except BridgeTransportError as exc:
            self._unavailable_until = time.monotonic() + 2.0
            self._last_failure = str(exc)
            raise

    def symbol_select(self, symbol: str, enable: bool = True) -> bool:
        """Check symbol availability without changing the terminal's MarketWatch."""
        if not enable:
            msg = "RPyC read-only feed cannot remove symbols from MarketWatch"
            raise ReadOnlyViolationError(msg)
        info = self.symbol_info(symbol)
        return bool(info)

    def copy_rates_from_pos(
        self, symbol: str, timeframe: str, start_pos: int, count: int
    ) -> list[dict[str, Any]]:
        res = self.call_readonly(
            "copy_rates_from_pos", symbol, timeframe, start_pos, count
        )
        if res is None:
            msg = f"MT5 returned no bars for {symbol} {timeframe}"
            raise BridgeTransportError(msg)
        return _unpack_rows(res)

    def copy_ticks_range(
        self,
        symbol: str,
        date_from: datetime | int,
        date_to: datetime | int,
        flags: int = 0,
    ) -> list[dict[str, Any]]:
        res = self.call_readonly("copy_ticks_range", symbol, date_from, date_to, flags)
        return _unpack_rows(res)

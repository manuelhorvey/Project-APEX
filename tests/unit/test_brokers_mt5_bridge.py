"""Unit, failure-mode, and integration tests for apex.brokers.mt5_bridge."""

from __future__ import annotations

import struct
from collections import namedtuple
from datetime import UTC, datetime

import pytest

from apex.brokers import (
    BRIDGE_BANNER,
    READ_ONLY_RPC_METHODS,
    BridgeTimeoutError,
    BridgeTransportError,
    MT5BridgeTcpServer,
    MT5ReadOnlyClient,
    ReadOnlyMT5BridgeDispatcher,
    ReadOnlyViolationError,
    RpcRequest,
    RpcResponse,
    assert_method_allowed,
    check_bridge_health,
    is_method_allowed,
)
from apex.brokers.mt5_bridge import decode_frame, encode_frame, to_plain_object
from apex.domain import BrokerError, Timeframe
from apex.observability import MetricsRegistry

_TerminalInfo = namedtuple("_TerminalInfo", ["connected", "build"])
_AccountInfo = namedtuple("_AccountInfo", ["login", "server", "equity", "currency"])


class _FakeMT5Backend:
    """In-memory MetaTrader5 module double for testing the read-only dispatcher."""

    def __init__(self, *, currency: str = "USD", equity: float = 500.0) -> None:
        self.currency = currency
        self.equity = equity
        self.connected = True
        self.shutdown_called = False
        self.last_login_password: str | None = None
        self.order_send_called = False

    def initialize(self, **kwargs: object) -> bool:
        return True

    def login(self, login: int, **kwargs: object) -> bool:
        self.last_login_password = str(kwargs.get("password", ""))
        return bool(self.last_login_password)

    def shutdown(self) -> None:
        self.shutdown_called = True

    def last_error(self) -> tuple[int, str]:
        return (1, "Success")

    def terminal_info(self) -> _TerminalInfo:
        return _TerminalInfo(connected=self.connected, build=6416)

    def account_info(self) -> _AccountInfo:
        return _AccountInfo(
            login=123456,
            server="Exness-MT5Trial9",
            equity=self.equity,
            currency=self.currency,
        )

    def symbol_select(self, symbol: str, enable: bool = True) -> bool:
        return True

    def symbol_info(self, symbol: str) -> dict[str, object]:
        return {"name": symbol, "point": 0.0001, "digits": 5}

    def symbol_info_tick(self, symbol: str) -> dict[str, object]:
        return {"time": 1_781_600_000, "bid": 1.1000, "ask": 1.1001}

    def copy_rates_from_pos(
        self,
        symbol: str,
        timeframe: int,
        start_pos: int,
        count: int,
    ) -> dict[str, object]:
        # Emulate structured numpy array wire format.
        return {
            "__ndarray__": True,
            "columns": [
                "time",
                "open",
                "high",
                "low",
                "close",
                "tick_volume",
                "spread",
            ],
            "rows": [
                [1_781_596_400, 1.10, 1.11, 1.09, 1.105, 100, 10],
                [1_781_600_000, 1.105, 1.12, 1.10, 1.115, 120, 12],
            ],
        }

    def copy_rates_range(
        self,
        symbol: str,
        timeframe: int,
        date_from: int,
        date_to: int,
    ) -> list[dict[str, object]]:
        return [
            {
                "time": date_from,
                "open": 1.10,
                "high": 1.11,
                "low": 1.09,
                "close": 1.105,
                "tick_volume": 90,
                "spread": 8,
            }
        ]

    def positions_get(self, **kwargs: object) -> list[dict[str, object]]:
        return []

    def orders_get(self, **kwargs: object) -> list[dict[str, object]]:
        return []

    def history_deals_get(
        self, date_from: int, date_to: int
    ) -> list[dict[str, object]]:
        return []

    # Trading method present on backend to prove dispatcher NEVER invokes it.
    def order_send(self, *args: object, **kwargs: object) -> dict[str, object]:
        self.order_send_called = True
        return {"retcode": 10009}


# ---------------------------------------------------------------------------
# Strict read-only whitelist proofs
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_whitelist_permits_all_24_readonly_methods() -> None:
    assert len(READ_ONLY_RPC_METHODS) == 24
    for method in READ_ONLY_RPC_METHODS:
        assert is_method_allowed(method) is True
        assert_method_allowed(method)


@pytest.mark.failure
@pytest.mark.parametrize(
    "blocked_method",
    [
        "order_send",
        "order_send_async",
        "order_check",
        "market_book_add",
        "market_book_get",
        "market_book_release",
        "login",
        "shutdown",
        "initialize",
        "__import__",
        "",
        "   ",
        "eval",
    ],
)
def test_whitelist_rejects_all_trading_and_non_whitelisted_methods(
    blocked_method: str,
) -> None:
    assert is_method_allowed(blocked_method) is False
    with pytest.raises(ReadOnlyViolationError) as exc_info:
        assert_method_allowed(blocked_method)
    assert isinstance(exc_info.value, BrokerError)
    assert isinstance(exc_info.value, PermissionError)


# ---------------------------------------------------------------------------
# Wire framing tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wire_framing_roundtrip_and_request_response_serialization() -> None:
    req = RpcRequest(
        action="call",
        method="symbol_info",
        args=("EURUSD",),
        kwargs={},
        request_id="req-1",
    )
    frame = encode_frame(req.to_payload())
    decoded = decode_frame(frame)
    restored = RpcRequest.from_payload(decoded)
    assert restored == req

    resp = RpcResponse(ok=True, result={"point": 0.0001}, request_id="req-1")
    resp_restored = RpcResponse.from_payload(
        decode_frame(encode_frame(resp.to_payload()))
    )
    assert resp_restored == resp


@pytest.mark.failure
def test_wire_framing_rejects_malformed_and_oversized_frames() -> None:
    with pytest.raises(BridgeTransportError, match="Truncated"):
        decode_frame(b"\x00\x01")
    with pytest.raises(BridgeTransportError, match="Invalid frame length"):
        decode_frame(struct.pack("!I", 0))
    with pytest.raises(BridgeTransportError, match="exceeds maximum"):
        encode_frame({"a": "x" * 100}, max_bytes=32)
    with pytest.raises(BridgeTransportError, match="Frame size mismatch"):
        decode_frame(struct.pack("!I", 10) + b"{}")
    with pytest.raises(BridgeTransportError, match="Malformed JSON"):
        decode_frame(struct.pack("!I", 3) + b"{{{")
    with pytest.raises(BridgeTransportError, match="JSON object"):
        decode_frame(struct.pack("!I", 2) + b"[]")


# ---------------------------------------------------------------------------
# Server dispatcher tests (whitelist + env password + to_plain_object)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_server_dispatcher_readonly_calls_and_env_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = _FakeMT5Backend()
    dispatcher = ReadOnlyMT5BridgeDispatcher(backend)
    assert dispatcher.ping() == BRIDGE_BANNER
    assert "H1" in dispatcher.timeframes()
    assert dispatcher.whitelist == READ_ONLY_RPC_METHODS

    # Missing env password fails closed
    monkeypatch.delenv("APEX_MT5_INVESTOR_PASSWORD", raising=False)
    res_no_pw = dispatcher.initialize(login=123456, server="Exness-MT5Trial9")
    assert res_no_pw["ok"] is False
    assert res_no_pw["stage"] == "login"

    # With env password succeeds
    fake_pw = "test-investor-val"
    monkeypatch.setenv("APEX_MT5_INVESTOR_PASSWORD", fake_pw)
    res_ok = dispatcher.initialize(login=123456, server="Exness-MT5Trial9")
    assert res_ok["ok"] is True
    assert backend.last_login_password == fake_pw

    status = dispatcher.login_status()
    assert status["connected"] is True
    assert status["login"] == 123456

    # Whitelisted call converts string timeframe and returns plain object
    rates = dispatcher.call("copy_rates_from_pos", ["EURUSD", "H1", 0, 2])
    assert isinstance(rates, dict)
    assert rates["__ndarray__"] is True

    # Server refuses order_send even though backend has it!
    resp = dispatcher.handle_request(
        RpcRequest(action="call", method="order_send", args=({"symbol": "EURUSD"},))
    )
    assert resp.ok is False
    assert resp.error_code == "READ_ONLY_VIOLATION"
    assert backend.order_send_called is False

    # Plain object conversion for scalar/ndarray-like/namedtuple
    assert to_plain_object(_TerminalInfo(connected=True, build=1)) == {
        "connected": True,
        "build": 1,
    }
    assert dispatcher.shutdown() is True
    assert backend.shutdown_called is True


# ---------------------------------------------------------------------------
# Client timeouts, reconnects, and client-side refusal (with fake transport)
# ---------------------------------------------------------------------------


class _FlakyTransport:
    def __init__(
        self,
        dispatcher: ReadOnlyMT5BridgeDispatcher,
        *,
        failures: list[Exception],
    ) -> None:
        self._dispatcher = dispatcher
        self._failures = failures
        self.closed = False

    def send_request(self, request: RpcRequest, timeout_s: float) -> RpcResponse:
        if self._failures:
            raise self._failures.pop(0)
        return self._dispatcher.handle_request(request)

    def close(self) -> None:
        self.closed = True


@pytest.mark.unit
def test_client_reconnects_after_timeout_and_fetches_bars() -> None:
    backend = _FakeMT5Backend(currency="USC", equity=50_000.0)
    dispatcher = ReadOnlyMT5BridgeDispatcher(backend)
    failures: list[Exception] = [
        BridgeTimeoutError("hung"),
        BridgeTransportError("eof"),
    ]
    transports: list[_FlakyTransport] = []
    sleeps: list[float] = []

    def _factory() -> _FlakyTransport:
        t = _FlakyTransport(dispatcher, failures=failures)
        transports.append(t)
        return t

    metrics = MetricsRegistry()
    client = MT5ReadOnlyClient(
        max_retries=3,
        backoff_base_s=0.25,
        transport_factory=_factory,
        sleep_fn=sleeps.append,
        metrics=metrics,
    )

    assert client.server_whitelist() == READ_ONLY_RPC_METHODS
    assert client.ping() is True
    # Two transient failures triggered exponential backoff (0.25, 0.5) and reconnects.
    assert sleeps == [0.25, 0.5]
    assert len(transports) == 3
    assert transports[0].closed is True
    assert transports[1].closed is True

    # Cent account equity converts USC -> USD (50,000 USC = $500 USD).
    assert client.get_account_equity_usd() == pytest.approx(500.0)

    bars = client.get_bars("EURUSD", Timeframe.H1, limit=2)
    assert len(bars) == 2
    assert bars[0].spread == pytest.approx(0.001)
    assert client.copy_rates_range(
        "EURUSD",
        "H1",
        datetime(2026, 6, 16, 10, 0, tzinfo=UTC),
        datetime(2026, 6, 16, 12, 0, tzinfo=UTC),
    )
    assert list(client.positions_get()) == []
    assert list(client.orders_get()) == []
    assert list(client.history_deals_get(1_781_500_000, 1_781_600_000)) == []

    ok, detail = check_bridge_health(client, reference_symbol="BTCUSD")
    assert ok is True
    assert detail == "ok"
    client.close()


@pytest.mark.failure
def test_client_refuses_trading_calls_and_handles_exhausted_retries() -> None:
    backend = _FakeMT5Backend()
    dispatcher = ReadOnlyMT5BridgeDispatcher(backend)
    client = MT5ReadOnlyClient(
        max_retries=2,
        backoff_base_s=0.0,
        transport_factory=lambda: _FlakyTransport(dispatcher, failures=[]),
        sleep_fn=lambda _s: None,
    )

    for fn in (
        client.order_send,
        client.order_check,
        client.market_book_add,
        client.market_book_get,
        client.market_book_release,
    ):
        with pytest.raises(ReadOnlyViolationError):
            fn({"symbol": "EURUSD"})

    with pytest.raises(ReadOnlyViolationError):
        client.call_readonly("order_send", {"symbol": "EURUSD"})
    assert backend.order_send_called is False

    # Disconnected terminal fails active health probe.
    backend.connected = False
    ok, detail = check_bridge_health(client)
    assert ok is False
    assert "connected=False" in detail

    # Exhausted timeout retries raise BridgeTransportError and ping returns False.
    always_timeout = MT5ReadOnlyClient(
        max_retries=2,
        backoff_base_s=0.0,
        transport_factory=lambda: _FlakyTransport(
            dispatcher,
            failures=[BridgeTimeoutError("t1"), BridgeTimeoutError("t2")],
        ),
        sleep_fn=lambda _s: None,
    )
    assert always_timeout.ping() is False


@pytest.mark.integration
def test_tcp_bridge_server_and_client_end_to_end() -> None:
    backend = _FakeMT5Backend(currency="USD", equity=1_000.0)
    dispatcher = ReadOnlyMT5BridgeDispatcher(backend)
    server = MT5BridgeTcpServer(dispatcher, host="127.0.0.1", port=0)
    host, port = server.start()
    try:
        client = MT5ReadOnlyClient(host=host, port=port, timeout_s=5.0, max_retries=2)
        try:
            assert client.ping() is True
            assert client.get_account_equity_usd() == pytest.approx(1_000.0)
            bars = client.get_bars("EURUSD", Timeframe.H1, limit=2)
            assert len(bars) == 2
            with pytest.raises(ReadOnlyViolationError):
                client.order_send({"symbol": "EURUSD"})
        finally:
            client.close()
    finally:
        server.stop()


@pytest.mark.unit
def test_rpyc_transport_with_fake_rpyc_module(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types

    from apex.brokers import RpycBridgeTransport

    class _FakeRoot:
        def ping(self) -> str:
            return BRIDGE_BANNER

        def timeframes(self) -> dict[str, int]:
            return {"H1": 16385}

        def login_status(self) -> dict[str, object]:
            return {"connected": True, "login": 1, "server": "Demo"}

        def call(
            self, name: str, args: list[object], kwargs: dict[str, object]
        ) -> object:
            if name == "order_send":
                raise PermissionError("blocked")
            return {"method": name, "args": args}

    class _FakeConn:
        def __init__(self) -> None:
            self.root = _FakeRoot()
            self.closed = False

        def close(self) -> None:
            self.closed = True

    fake_rpyc = types.ModuleType("rpyc")
    fake_rpyc.connect = lambda host, port, config=None: _FakeConn()  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "rpyc", fake_rpyc)

    transport = RpycBridgeTransport("127.0.0.1", 18812)
    assert (
        transport.send_request(RpcRequest(action="ping"), 2.0).result == BRIDGE_BANNER
    )
    assert transport.send_request(RpcRequest(action="timeframes"), 2.0).ok is True
    assert transport.send_request(RpcRequest(action="login_status"), 2.0).ok is True
    assert (
        transport.send_request(RpcRequest(action="call", method="version"), 2.0).ok
        is True
    )
    blocked = transport.send_request(
        RpcRequest(action="call", method="order_send"), 2.0
    )
    assert blocked.ok is False
    assert blocked.error_code == "READ_ONLY_VIOLATION"
    bad_action = transport.send_request(RpcRequest(action="unknown"), 2.0)
    assert bad_action.ok is False
    transport.close()

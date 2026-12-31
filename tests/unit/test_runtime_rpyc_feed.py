"""RPyC read-only runtime feed. All tests are isolated from the real MT5 bridges."""

from __future__ import annotations

import importlib
import json
import sys
import threading
import time
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_demo_trading_runner import _demo_config, _FakeMt5Module, _make_bridge

from apex.brokers.mt5_bridge import (
    BridgeTransportError,
    MT5ReadOnlyClient,
    ReadOnlyViolationError,
    RpcRequest,
)
from apex.brokers.mt5_bridge.rpyc_client import (
    RPYC_READ_ONLY_METHODS,
    MT5RpycReadOnlyClient,
    StrictRpycReadOnlyTransport,
    materialize_rpyc,
)
from apex.domain import Timeframe
from apex.runtime.config import (
    CalendarRuntimeConfig,
    MonitoringRuntimeConfig,
    MT5FeedRuntimeConfig,
    RuntimeConfig,
    load_runtime_config,
)
from apex.runtime.feeds import build_configured_feeds
from apex.runtime.pipeline import ApexPipeline
from apex.runtime.replay import run_demo_loop, run_shadow_loop

pytestmark = pytest.mark.unit

SECONDS = {"M15": 900, "H1": 3600, "H4": 14400, "D1": 86400}


class _Bridge:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.endpoints: list[tuple[str, int]] = []
        self.opened = 0
        self.closed = 0
        self.failures = 0
        self.banner = "apex-mt5-bridge"
        self.account: dict[str, Any] | None = {
            "login": 436921728,
            "trade_mode": 0,
            "currency": "USD",
            "equity": 504.51,
            "balance": 504.51,
            "server": "Exness-MT5Trial9",
        }
        self.stale_tick = False
        self.bad_book_gap = False

    def connect(
        self, host: str, port: int, config: dict[str, Any] | None = None
    ) -> object:
        self.endpoints.append((host, port))
        if self.failures:
            self.failures -= 1
            raise ConnectionRefusedError("bridge busy")
        self.opened += 1
        bridge = self

        class Conn:
            root = bridge
            done = False

            def close(self) -> None:
                if not self.done:
                    self.done = True
                    bridge.closed += 1

        return Conn()

    def ping(self) -> str:
        return self.banner

    def call(self, name: str, args: list[Any], kwargs: dict[str, Any]) -> object:
        self.calls.append((name, tuple(args)))
        now = datetime.now(UTC)
        if name == "account_info":
            return self.account
        if name == "terminal_info":
            return {"connected": True, "trade_allowed": False}
        if name == "symbol_info":
            return {"point": 0.01, "visible": True}
        if name == "symbol_info_tick":
            tick = now - timedelta(hours=2) if self.stale_tick else now
            return {"time": int(tick.timestamp()), "bid": 50000.0, "ask": 50002.0}
        if name in ("copy_rates_from_pos", "copy_rates_range"):
            tf = str(args[1])
            step = SECONDS[tf]
            count = int(args[3]) if name == "copy_rates_from_pos" else 60
            current = int(now.timestamp()) // step * step
            rows = [
                [
                    current - i * step,
                    50000.0,
                    50010.0,
                    49990.0,
                    50000.0,
                    10,
                    20,
                    0,
                ]
                for i in range(count - 1, -1, -1)
            ]
            if self.bad_book_gap and tf == "H4":
                del rows[-5]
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
                    "real_volume",
                ],
                "rows": rows,
            }
        if name == "copy_ticks_range":
            return {
                "__ndarray__": True,
                "columns": ["time", "bid", "ask"],
                "rows": [[int(now.timestamp()), 50000.0, 50002.0]],
            }
        raise PermissionError(name)


@pytest.fixture
def bridge(monkeypatch: pytest.MonkeyPatch) -> _Bridge:
    b = _Bridge()
    fake = types.ModuleType("rpyc")
    fake.connect = b.connect  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "rpyc", fake)
    return b


def _profile(tmp_path: Path, *, btc_only: bool = False) -> RuntimeConfig:
    path = (
        Path(__file__).resolve().parents[2]
        / "docs/handbook/examples/demo-exness-pro-436921728.yaml"
    )
    cfg = load_runtime_config(path)
    books = tuple(b for b in cfg.books if not btc_only or b.symbol == "BTCUSD")
    return cfg.model_copy(
        update={
            "books": books,
            "broker_mode": "simulated",
            "calendar": CalendarRuntimeConfig(enabled=False),
            "monitoring": MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        }
    )


def _client(b: _Bridge, sleeps: list[float] | None = None) -> MT5RpycReadOnlyClient:
    return MT5RpycReadOnlyClient(
        connect=b.connect,
        sleep_fn=(sleeps.append if sleeps is not None else lambda _: None),
    )


def test_default_feed_reads_each_books_timeframe_ticks_and_account(
    tmp_path: Path, bridge: _Bridge
) -> None:
    cfg = _profile(tmp_path, btc_only=True)
    pipe = ApexPipeline(cfg)
    report = run_shadow_loop(cfg, pipeline=pipe, max_cycles=1, lookback_bars=60)[0]

    requested = {
        (args[0], args[1])
        for name, args in bridge.calls
        if name == "copy_rates_from_pos"
    }
    assert requested == {("BTCUSD", "D1"), ("BTCUSD", "H4"), ("BTCUSD", "H1")}
    assert all(report.dq_passed_by_book.values()), report.dq_reasons_by_book
    assert report.bars_ingested == 180
    assert report.equity_usd == pytest.approx(504.51)
    assert report.market_snapshot["account"]["login"] == 436921728
    assert report.market_snapshot["ticks"]["BTCUSD"]["bid"] == 50000.0
    assert report.reconciliation_ok
    assert not report.halted
    assert set(bridge.endpoints) == {("127.0.0.1", 18812)}
    assert {name for name, _ in bridge.calls} <= RPYC_READ_ONLY_METHODS
    assert bridge.opened == bridge.closed
    heartbeat = json.loads((tmp_path / "state/heartbeat.json").read_text())
    assert heartbeat["readonly_market_snapshot"]["account"]["login"] == 436921728
    assert set(heartbeat["feeds_by_book"]) == {b.book_id for b in cfg.books}


def test_one_bad_timeframe_blocks_only_its_books(
    tmp_path: Path, bridge: _Bridge
) -> None:
    bridge.bad_book_gap = True
    cfg = _profile(tmp_path, btc_only=True)
    report = run_shadow_loop(cfg, max_cycles=1, lookback_bars=60)[0]
    for book in cfg.books:
        if book.timeframe == Timeframe.H4:
            assert not report.dq_passed_by_book[book.book_id]
            assert "DQ_GAP_OPEN_MARKET" in report.dq_reasons_by_book[book.book_id]
        else:
            assert report.dq_passed_by_book[book.book_id]
    assert all(s.timeframe != Timeframe.H4 for s in report.signals_emitted)


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        ("tick", "DQ_STALE_TICK"),
        ("account", "DQ_ACCOUNT_UNAVAILABLE"),
        ("bridge", "DQ_ACCOUNT_UNAVAILABLE"),
    ],
)
def test_missing_or_stale_snapshot_blocks_entries(
    tmp_path: Path,
    bridge: _Bridge,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
    reason: str,
) -> None:
    monkeypatch.setattr(time, "sleep", lambda _: None)
    if failure == "tick":
        bridge.stale_tick = True
    elif failure == "account":
        bridge.account = None
    else:
        bridge.banner = "some-other-service"
    cfg = _profile(tmp_path, btc_only=True)
    report = run_shadow_loop(
        cfg,
        max_cycles=1,
        lookback_bars=60,
        mt5_client_factory=lambda: _client(bridge),
    )[0]
    assert report.dq_passed_by_book
    assert not any(report.dq_passed_by_book.values())
    assert all(reason in r for r in report.dq_reasons_by_book.values())
    assert not report.orders_submitted
    assert bridge.opened == bridge.closed


def test_demo_loop_uses_rpyc_with_in_process_execution_bridge(
    tmp_path: Path, bridge: _Bridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APEX_RISK_SIGNING_KEY", "test-demo-signing-key-32-bytes!!")
    cfg = _demo_config(tmp_path)
    book = cfg.books[0].model_copy(update={"data_source": "mt5"})
    cfg = cfg.model_copy(update={"books": (book,)})
    fake = _FakeMt5Module(equity=504.51)
    writer = _make_bridge(fake)

    report = run_demo_loop(
        cfg,
        max_cycles=1,
        lookback_bars=60,
        demo_bridge=writer,
        demo_env_getter=lambda k: "1" if k == "APEX_DEMO_ORDERS_ENABLED" else None,
    )[0]
    assert report.dq_passed_by_book[book.book_id], report.dq_reasons_by_book
    status = json.loads((tmp_path / "state/status.json").read_text())
    assert status["readonly_market_snapshot"]["account"]["login"] == 436921728

    assert bridge.account is not None
    bridge.account["login"] = 123
    report2 = run_demo_loop(
        cfg,
        max_cycles=1,
        lookback_bars=60,
        demo_bridge=writer,
        demo_env_getter=lambda k: "1" if k == "APEX_DEMO_ORDERS_ENABLED" else None,
    )[0]
    assert "DQ_ACCOUNT_MISMATCH" in report2.dq_reasons_by_book[book.book_id]
    assert set(bridge.endpoints) == {("127.0.0.1", 18812)}


@pytest.mark.parametrize("port", [18813, 18814, 0])
def test_refuses_every_port_except_readonly_bridge(bridge: _Bridge, port: int) -> None:
    with pytest.raises(ReadOnlyViolationError, match="18812"):
        MT5RpycReadOnlyClient(port=port, connect=bridge.connect)
    with pytest.raises(ReadOnlyViolationError):
        StrictRpycReadOnlyTransport(port=port, connect=bridge.connect)
    assert bridge.endpoints == []


def test_refuses_non_loopback_host(bridge: _Bridge) -> None:
    with pytest.raises(ReadOnlyViolationError, match="loopback"):
        MT5RpycReadOnlyClient(host="192.0.2.1", connect=bridge.connect)
    assert bridge.endpoints == []


@pytest.mark.parametrize(
    "method",
    [
        "order_send",
        "order_check",
        "initialize",
        "login",
        "shutdown",
        "symbol_select",
        "market_book_add",
        " account_info",
        "unknown",
    ],
)
def test_whitelist_rejects_before_connecting(bridge: _Bridge, method: str) -> None:
    client = _client(bridge)
    with pytest.raises(ReadOnlyViolationError):
        client.call_readonly(method)
    transport = StrictRpycReadOnlyTransport(connect=bridge.connect)
    with pytest.raises(ReadOnlyViolationError):
        transport.send_request(RpcRequest(action="call", method=method), 1.0)
    with pytest.raises(ReadOnlyViolationError):
        transport.send_request(RpcRequest(action="initialize"), 1.0)
    assert bridge.endpoints == []


def test_busy_bridge_retries_with_backoff_and_closes(bridge: _Bridge) -> None:
    sleeps: list[float] = []
    client = _client(bridge, sleeps)
    bridge.failures = 1
    info = client.account_info()
    assert info is not None and info["login"] == 436921728
    assert sleeps == [1.0]
    bridge.failures = 2
    with pytest.raises(BridgeTransportError):
        client.account_info()
    assert bridge.opened == bridge.closed


def test_reads_ticks_and_history_without_changing_marketwatch(bridge: _Bridge) -> None:
    client = _client(bridge)
    assert client.ping()
    assert client.symbol_select("BTCUSD")
    with pytest.raises(ReadOnlyViolationError):
        client.symbol_select("BTCUSD", False)
    now = datetime.now(UTC)
    assert (
        client.copy_ticks_range("BTCUSD", now - timedelta(minutes=1), now)[0]["ask"]
        == 50002.0
    )
    assert (
        len(client.copy_rates_range("BTCUSD", "H1", now - timedelta(days=1), now)) == 60
    )
    assert "symbol_select" not in {name for name, _ in bridge.calls}
    assert client.server_whitelist() == RPYC_READ_ONLY_METHODS
    with pytest.raises(ReadOnlyViolationError):
        client.order_send()
    assert bridge.opened == bridge.closed


def test_materialize_nested_values() -> None:
    value = {1: (1, {"a": [2.0, None, True]}), "s": "text"}
    assert materialize_rpyc(value) == {
        "1": [1, {"a": [2.0, None, True]}],
        "s": "text",
    }


def test_legacy_json_transport_requires_explicit_selection(
    tmp_path: Path, bridge: _Bridge
) -> None:
    cfg = _profile(tmp_path, btc_only=True)
    default = build_configured_feeds(cfg)["BTCUSD"]
    assert isinstance(default._get_client(), MT5RpycReadOnlyClient)  # type: ignore[attr-defined]
    legacy_cfg = cfg.model_copy(
        update={"mt5_feed": MT5FeedRuntimeConfig(protocol="json")}
    )
    legacy = build_configured_feeds(legacy_cfg)["BTCUSD"]
    client = legacy._get_client()  # type: ignore[attr-defined]
    assert type(client) is MT5ReadOnlyClient
    assert bridge.endpoints == []


def test_actual_rpyc_wire_materializes_without_pickle() -> None:
    rpyc = pytest.importorskip("rpyc")
    ThreadedServer = importlib.import_module("rpyc.utils.server").ThreadedServer

    class Service(rpyc.Service):  # type: ignore[name-defined,misc]
        def exposed_ping(self) -> str:
            return "apex-mt5-bridge"

        def exposed_call(
            self, name: str, args: list[Any], kwargs: dict[str, Any]
        ) -> object:
            return {
                "login": 436921728,
                "nested": [{"bid": 1.0}, (2, 3)],
                "nan": float("nan"),
            }

    import logging

    logger = logging.getLogger("apex-test-rpyc")
    logger.disabled = True

    server = ThreadedServer(
        Service,
        hostname="127.0.0.1",
        port=0,
        protocol_config={"allow_public_attrs": True, "allow_pickle": False},
        logger=logger,
    )
    # Bind before reporting the ephemeral port.
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(5)
    server.listener = sock
    port = sock.getsockname()[1]
    thread = threading.Thread(target=server.start, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.active and time.monotonic() < deadline:
            time.sleep(0.01)

        def redirected(host: str, requested: int, config: dict[str, Any]) -> object:
            assert requested == 18812
            return rpyc.connect("127.0.0.1", port, config=config)

        client = MT5RpycReadOnlyClient(connect=redirected, sleep_fn=lambda _: None)
        info = client.account_info()
        assert info is not None
        assert info["login"] == 436921728
        assert info["nested"] == [{"bid": 1.0}, [2, 3]]
        assert info["nan"] != info["nan"]
    finally:
        server.close()
        thread.join(timeout=5)

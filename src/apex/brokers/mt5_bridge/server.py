"""Version-controlled read-only MT5 bridge server (Wine RPyC + framed TCP).

Migrated from `/workspace/mt5/bridge/win/apex_bridge_server.py`.
Exposes ONLY `READ_ONLY_RPC_METHODS`; rejects `order_send`, `order_check`,
`market_book_*`, and any unknown or dunder method. Reads the investor password
exclusively from `APEX_MT5_INVESTOR_PASSWORD` and never logs it.
"""

from __future__ import annotations

import contextlib
import importlib
import os
import socketserver
import threading
from collections.abc import Mapping
from typing import Any

from apex.brokers.mt5_bridge.protocol import (
    BridgeTransportError,
    RpcRequest,
    RpcResponse,
    read_frame,
    write_frame,
)
from apex.brokers.mt5_bridge.whitelist import (
    READ_ONLY_RPC_METHODS,
    ReadOnlyViolationError,
    assert_method_allowed,
)
from apex.observability import get_logger

__all__ = [
    "BRIDGE_BANNER",
    "DEFAULT_MT5_TIMEFRAMES",
    "MT5BridgeTcpServer",
    "ReadOnlyMT5BridgeDispatcher",
    "create_wine_rpyc_service",
    "to_plain_object",
]

_LOGGER = get_logger("apex.brokers.mt5_bridge.server")

BRIDGE_BANNER = "apex-mt5-bridge"

DEFAULT_MT5_TIMEFRAMES: dict[str, int] = {
    "M1": 1,
    "M5": 5,
    "M15": 15,
    "M30": 30,
    "H1": 16385,
    "H4": 16388,
    "D1": 16408,
    "W1": 32769,
    "MN1": 49153,
}


def to_plain_object(obj: object) -> object:
    """Convert MT5 namedtuples and numpy-like arrays to plain Python objects."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    item_fn = getattr(obj, "item", None)
    if callable(item_fn):
        return item_fn()
    dtype = getattr(obj, "dtype", None)
    tolist_fn = getattr(obj, "tolist", None)
    if dtype is not None and callable(tolist_fn):
        names = getattr(dtype, "names", None)
        if names:
            cols = list(names)
            rows = [[to_plain_object(v) for v in rec] for rec in tolist_fn()]
            return {"__ndarray__": True, "columns": cols, "rows": rows}
        return [to_plain_object(v) for v in tolist_fn()]
    asdict_fn = getattr(obj, "_asdict", None)
    if callable(asdict_fn):
        return {str(k): to_plain_object(v) for k, v in asdict_fn().items()}
    if isinstance(obj, (list, tuple)):
        return [to_plain_object(v) for v in obj]
    if isinstance(obj, Mapping):
        return {str(k): to_plain_object(v) for k, v in obj.items()}
    return str(obj)


class ReadOnlyMT5BridgeDispatcher:
    """Strictly read-only RPC dispatcher for a MetaTrader5 backend module."""

    def __init__(
        self,
        mt5_backend: object,
        *,
        terminal_path: str | None = None,
        timeframes: Mapping[str, int] | None = None,
    ) -> None:
        self._mt5: Any = mt5_backend
        self._terminal_path = terminal_path or os.environ.get(
            "APEX_MT5_TERMINAL",
            r"Z:\workspace\mt5\terminal-data\terminal64.exe",
        )
        self._timeframes = dict(timeframes or DEFAULT_MT5_TIMEFRAMES)

    @property
    def whitelist(self) -> frozenset[str]:
        """Return the immutable read-only RPC whitelist."""
        return READ_ONLY_RPC_METHODS

    def ping(self) -> str:
        """Return the bridge identity banner."""
        return BRIDGE_BANNER

    def timeframes(self) -> dict[str, int]:
        """Return supported MT5 timeframe constants."""
        return dict(self._timeframes)

    def initialize(
        self,
        *,
        login: int | None = None,
        server: str | None = None,
        use_env_password: bool = True,
        timeout: int = 60_000,
    ) -> dict[str, object]:
        """Initialize MT5 terminal and optionally log in via env investor password."""
        ok = bool(
            self._mt5.initialize(
                path=self._terminal_path,
                portable=True,
                timeout=int(timeout),
            )
        )
        if not ok:
            return {
                "ok": False,
                "stage": "initialize",
                "last_error": list(self._mt5.last_error()),
            }
        if login is not None:
            pw = (
                os.environ.get("APEX_MT5_INVESTOR_PASSWORD", "")
                if use_env_password
                else ""
            )
            if not pw:
                return {
                    "ok": False,
                    "stage": "login",
                    "last_error": [-1, "APEX_MT5_INVESTOR_PASSWORD not set"],
                }
            lok = bool(
                self._mt5.login(
                    int(login),
                    password=pw,
                    server=str(server) if server else None,
                    timeout=int(timeout),
                )
            )
            del pw
            if not lok:
                return {
                    "ok": False,
                    "stage": "login",
                    "last_error": list(self._mt5.last_error()),
                }
        return {
            "ok": True,
            "stage": "done",
            "last_error": list(self._mt5.last_error()),
        }

    def login_status(self) -> dict[str, object]:
        """Return terminal connection and account login status."""
        ti = self._mt5.terminal_info()
        ai = self._mt5.account_info()
        return {
            "connected": bool(getattr(ti, "connected", False)) if ti else None,
            "login": getattr(ai, "login", None) if ai else None,
            "server": getattr(ai, "server", None) if ai else None,
        }

    def shutdown(self) -> bool:
        """Shut down the MT5 terminal connection cleanly."""
        self._mt5.shutdown()
        return True

    def call(
        self,
        name: str,
        args: list[object] | tuple[object, ...] | None = None,
        kwargs: Mapping[str, object] | None = None,
    ) -> object:
        """Invoke a whitelisted read-only MT5 function; reject everything else."""
        assert_method_allowed(name)
        call_args = list(args or ())
        call_kwargs = dict(kwargs or {})
        if (
            name.startswith("copy_rates")
            and len(call_args) >= 2
            and isinstance(call_args[1], str)
        ):
            tf_key = call_args[1].upper()
            if tf_key not in self._timeframes:
                msg = f"Unsupported MT5 timeframe {call_args[1]!r}"
                raise ValueError(msg)
            call_args[1] = self._timeframes[tf_key]
        fn = getattr(self._mt5, name)
        return to_plain_object(fn(*call_args, **call_kwargs))

    def handle_request(self, request: RpcRequest) -> RpcResponse:
        """Dispatch a framed `RpcRequest` and return a framed `RpcResponse`."""
        try:
            if request.action == "ping":
                return RpcResponse(
                    ok=True,
                    result=self.ping(),
                    request_id=request.request_id,
                )
            if request.action == "timeframes":
                return RpcResponse(
                    ok=True,
                    result=self.timeframes(),
                    request_id=request.request_id,
                )
            if request.action == "login_status":
                return RpcResponse(
                    ok=True,
                    result=self.login_status(),
                    request_id=request.request_id,
                )
            if request.action == "call":
                result = self.call(request.method, request.args, request.kwargs)
                return RpcResponse(
                    ok=True,
                    result=result,
                    request_id=request.request_id,
                )
            return RpcResponse(
                ok=False,
                error=f"Unsupported bridge action: {request.action!r}",
                error_code="UNSUPPORTED_ACTION",
                request_id=request.request_id,
            )
        except ReadOnlyViolationError as exc:
            _LOGGER.warning(
                "Blocked non-whitelisted MT5 bridge call",
                extra={"extra_fields": {"method": request.method}},
            )
            return RpcResponse(
                ok=False,
                error=str(exc),
                error_code="READ_ONLY_VIOLATION",
                request_id=request.request_id,
            )
        except Exception as exc:
            return RpcResponse(
                ok=False,
                error=str(exc),
                error_code="BACKEND_ERROR",
                request_id=request.request_id,
            )


class _ThreadedTcpServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


class MT5BridgeTcpServer:
    """Threaded framed-JSON TCP server wrapping `ReadOnlyMT5BridgeDispatcher`."""

    def __init__(
        self,
        dispatcher: ReadOnlyMT5BridgeDispatcher,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
    ) -> None:
        self._dispatcher = dispatcher
        self._host = host
        self._port = port
        self._server: _ThreadedTcpServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def server_address(self) -> tuple[str, int]:
        """Return bound `(host, port)` after `start()`."""
        if self._server is None:
            return (self._host, self._port)
        addr = self._server.server_address
        return (str(addr[0]), int(addr[1]))

    def start(self) -> tuple[str, int]:
        """Start serving requests on a background daemon thread."""
        dispatcher = self._dispatcher

        class _Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                while True:
                    try:
                        raw = read_frame(self.request)
                        req = RpcRequest.from_payload(raw)
                    except BridgeTransportError:
                        return
                    resp = dispatcher.handle_request(req)
                    try:
                        write_frame(self.request, resp.to_payload())
                    except BridgeTransportError:
                        return

        self._server = _ThreadedTcpServer((self._host, self._port), _Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="apex-mt5-bridge-tcp",
            daemon=True,
        )
        self._thread.start()
        return self.server_address

    def stop(self) -> None:
        """Stop the TCP server and release its listening socket."""
        if self._server is not None:
            with contextlib.suppress(Exception):
                self._server.shutdown()
                self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


def create_wine_rpyc_service(
    dispatcher: ReadOnlyMT5BridgeDispatcher,
) -> type[Any]:  # pragma: no cover
    """Build the Wine-side `rpyc.Service` class backed by `dispatcher`.

    Imports `rpyc` dynamically so Linux unit tests run without Wine/RPyC.
    """
    rpyc: Any = importlib.import_module("rpyc")

    class ApexMT5RpycService(rpyc.Service):  # type: ignore[misc]
        def exposed_ping(self) -> str:
            return dispatcher.ping()

        def exposed_timeframes(self) -> dict[str, int]:
            return dispatcher.timeframes()

        def exposed_initialize(
            self,
            login: int | None = None,
            server: str | None = None,
            use_env_password: bool = True,
            timeout: int = 60_000,
        ) -> dict[str, object]:
            return dispatcher.initialize(
                login=login,
                server=server,
                use_env_password=use_env_password,
                timeout=timeout,
            )

        def exposed_login_status(self) -> dict[str, object]:
            return dispatcher.login_status()

        def exposed_shutdown(self) -> bool:
            return dispatcher.shutdown()

        def exposed_call(
            self,
            name: str,
            args: list[object] | None = None,
            kwargs: dict[str, object] | None = None,
        ) -> object:
            return dispatcher.call(str(name), args=args, kwargs=kwargs)

    return ApexMT5RpycService

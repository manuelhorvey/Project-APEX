"""Separate write-capable MT5 DEMO bridge (shipped DISABLED, default port 18813).

Safety invariants (defense in depth — ALL four guards are enforced on EVERY write):
1. Environment flag `APEX_DEMO_ORDERS_ENABLED=1` must be set at call time.
2. Live `account_info().trade_mode` must equal `ACCOUNT_TRADE_MODE_DEMO` (0).
   Contest (1) and real/live (2) accounts are unconditionally refused.
3. Live `account_info().login` must be in the explicit `allowed_logins` allow-list.
4. Every write request must carry a valid, unexpired HMAC-SHA256 signed
   `IndependentRiskAuthority` decision (`OrderIntent` + `RiskDecision`) verified
   by `RiskDecisionVerifier` and bound to the exact symbol, side, volume, and
   reduce-only flag of the write operation.

The existing read-only MT5 data bridge on `127.0.0.1:18812` is never modified;
`Mt5WriteBridgeConfig` refuses port 18812 by construction.
"""

from __future__ import annotations

import json
import os
import socket
import socketserver
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from apex.domain import BrokerError, OrderIntent, RiskDecision, RiskVetoError, Side
from apex.execution.verification import RiskDecisionVerifier
from apex.observability import get_logger
from apex.risk import (
    decision_from_dict,
    decision_to_dict,
    intent_from_dict,
    intent_to_dict,
)

__all__ = [
    "ACCOUNT_TRADE_MODE_CONTEST",
    "ACCOUNT_TRADE_MODE_DEMO",
    "ACCOUNT_TRADE_MODE_REAL",
    "DEFAULT_WRITE_BRIDGE_HOST",
    "DEFAULT_WRITE_BRIDGE_PORT",
    "ORDER_FILLING_FOK",
    "ORDER_FILLING_IOC",
    "ORDER_FILLING_RETURN",
    "ORDER_TIME_GTC",
    "ORDER_TYPE_BUY",
    "ORDER_TYPE_BUY_LIMIT",
    "ORDER_TYPE_BUY_STOP",
    "ORDER_TYPE_SELL",
    "ORDER_TYPE_SELL_LIMIT",
    "ORDER_TYPE_SELL_STOP",
    "READ_ONLY_BRIDGE_PORT",
    "TRADE_ACTION_DEAL",
    "TRADE_ACTION_PENDING",
    "TRADE_ACTION_REMOVE",
    "TRADE_ACTION_SLTP",
    "InProcessMt5WriteBridgeClient",
    "Mt5Backend",
    "Mt5DemoWriteBridgeClient",
    "Mt5DemoWriteBridgeServer",
    "Mt5DemoWriteBridgeService",
    "Mt5WriteBridgeClient",
    "Mt5WriteBridgeConfig",
    "Mt5WriteBridgeGuardError",
]

_LOGGER = get_logger("apex.execution.mt5_write_bridge")

READ_ONLY_BRIDGE_PORT = 18812
DEFAULT_WRITE_BRIDGE_HOST = "127.0.0.1"
DEFAULT_WRITE_BRIDGE_PORT = 18813

# MT5 Account trade_mode constants (MetaTrader5 API).
ACCOUNT_TRADE_MODE_DEMO = 0
ACCOUNT_TRADE_MODE_CONTEST = 1
ACCOUNT_TRADE_MODE_REAL = 2

# MT5 Trade action constants (MetaTrader5 API).
TRADE_ACTION_DEAL = 1
TRADE_ACTION_PENDING = 5
TRADE_ACTION_SLTP = 6
TRADE_ACTION_REMOVE = 8

# MT5 Order type constants (MetaTrader5 API).
ORDER_TYPE_BUY = 0
ORDER_TYPE_SELL = 1
ORDER_TYPE_BUY_LIMIT = 2
ORDER_TYPE_SELL_LIMIT = 3
ORDER_TYPE_BUY_STOP = 4
ORDER_TYPE_SELL_STOP = 5

# MT5 Order time & filling constants.
ORDER_TIME_GTC = 0
ORDER_FILLING_FOK = 0
ORDER_FILLING_IOC = 1
ORDER_FILLING_RETURN = 2

_ALLOWED_READ_METHODS: frozenset[str] = frozenset(
    {
        "ping",
        "account_info",
        "terminal_info",
        "symbol_info",
        "symbol_info_tick",
        "positions_get",
        "orders_get",
        "history_deals_get",
        "history_orders_get",
    }
)

_ALLOWED_WRITE_METHODS: frozenset[str] = frozenset(
    {
        "order_send",
        "order_check",
        "modify_position_sl_tp",
        "close_position",
        "cancel_order",
    }
)

_BUY_ORDER_TYPES: frozenset[int] = frozenset(
    {ORDER_TYPE_BUY, ORDER_TYPE_BUY_LIMIT, ORDER_TYPE_BUY_STOP}
)
_SELL_ORDER_TYPES: frozenset[int] = frozenset(
    {ORDER_TYPE_SELL, ORDER_TYPE_SELL_LIMIT, ORDER_TYPE_SELL_STOP}
)


class Mt5WriteBridgeGuardError(BrokerError):
    """Raised when a demo write-bridge safety guard blocks an operation."""


@dataclass(frozen=True, slots=True)
class Mt5WriteBridgeConfig:
    """Configuration for the isolated MT5 demo write bridge."""

    host: str = DEFAULT_WRITE_BRIDGE_HOST
    port: int = DEFAULT_WRITE_BRIDGE_PORT
    allowed_logins: frozenset[int] = frozenset()
    env_flag_name: str = "APEX_DEMO_ORDERS_ENABLED"
    max_decision_age_seconds: float = 300.0
    authority_id: str = "apex-risk-authority-v1"
    socket_timeout_seconds: float = 15.0

    def __post_init__(self) -> None:
        if self.port == READ_ONLY_BRIDGE_PORT:
            msg = (
                f"Write bridge cannot bind to read-only bridge port "
                f"{READ_ONLY_BRIDGE_PORT}; use a dedicated port such as "
                f"{DEFAULT_WRITE_BRIDGE_PORT}."
            )
            raise ValueError(msg)
        if not (1 <= self.port <= 65535):
            msg = f"Invalid bridge port: {self.port}"
            raise ValueError(msg)
        if self.max_decision_age_seconds <= 0:
            msg = "max_decision_age_seconds must be positive"
            raise ValueError(msg)
        if self.socket_timeout_seconds <= 0:
            msg = "socket_timeout_seconds must be positive"
            raise ValueError(msg)


class Mt5Backend(Protocol):
    """Minimal structural protocol for the MetaTrader5 Python module (or fake)."""

    def account_info(self) -> object:
        """Return MT5 account_info object or dict, or None if unavailable."""
        ...

    def terminal_info(self) -> object:
        """Return MT5 terminal_info object or dict, or None if unavailable."""
        ...

    def symbol_info(self, symbol: str) -> object:
        """Return MT5 symbol_info for `symbol`, or None."""
        ...

    def symbol_info_tick(self, symbol: str) -> object:
        """Return latest tick for `symbol`, or None."""
        ...

    def positions_get(
        self,
        *,
        symbol: str | None = None,
        ticket: int | None = None,
    ) -> Sequence[object] | None:
        """Return open positions (filtered by symbol or ticket when provided)."""
        ...

    def orders_get(
        self,
        *,
        symbol: str | None = None,
        ticket: int | None = None,
    ) -> Sequence[object] | None:
        """Return pending orders (filtered by symbol or ticket when provided)."""
        ...

    def history_deals_get(
        self,
        date_from: int,
        date_to: int,
    ) -> Sequence[object] | None:
        """Return historical deals between UTC epoch seconds."""
        ...

    def history_orders_get(
        self,
        date_from: int,
        date_to: int,
    ) -> Sequence[object] | None:
        """Return historical orders between UTC epoch seconds."""
        ...

    def order_check(self, request: Mapping[str, object]) -> object:
        """Run MT5 `order_check` on a trade request."""
        ...

    def order_send(self, request: Mapping[str, object]) -> object:
        """Run MT5 `order_send` on a trade request."""
        ...

    def last_error(self) -> tuple[int, str]:
        """Return MT5 `(code, message)` tuple."""
        ...


class Mt5WriteBridgeClient(Protocol):
    """Client protocol used by `Mt5DemoBrokerAdapter` to talk to the write bridge."""

    def ping(self) -> str:
        """Return bridge identity string."""
        ...

    def account_info(self) -> dict[str, object] | None:
        """Return broker account info dictionary."""
        ...

    def terminal_info(self) -> dict[str, object] | None:
        """Return broker terminal info dictionary."""
        ...

    def symbol_info(self, symbol: str) -> dict[str, object] | None:
        """Return broker symbol metadata dictionary."""
        ...

    def symbol_info_tick(self, symbol: str) -> dict[str, object] | None:
        """Return latest tick dictionary for `symbol`."""
        ...

    def positions_get(
        self,
        *,
        symbol: str | None = None,
        ticket: int | None = None,
    ) -> list[dict[str, object]]:
        """Return open positions as plain dictionaries."""
        ...

    def orders_get(
        self,
        *,
        symbol: str | None = None,
        ticket: int | None = None,
    ) -> list[dict[str, object]]:
        """Return pending orders as plain dictionaries."""
        ...

    def history_deals_get(
        self,
        date_from: int,
        date_to: int,
    ) -> list[dict[str, object]]:
        """Return historical deals as plain dictionaries."""
        ...

    def history_orders_get(
        self,
        date_from: int,
        date_to: int,
    ) -> list[dict[str, object]]:
        """Return historical orders as plain dictionaries."""
        ...

    def order_check(
        self,
        request: Mapping[str, object],
        *,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> dict[str, object]:
        """Check an order through the guarded demo write bridge."""
        ...

    def order_send(
        self,
        request: Mapping[str, object],
        *,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> dict[str, object]:
        """Submit an order through the guarded demo write bridge."""
        ...

    def modify_position_sl_tp(
        self,
        request: Mapping[str, object],
        *,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> dict[str, object]:
        """Modify SL/TP on an open position through the guarded demo write bridge."""
        ...

    def close_position(
        self,
        request: Mapping[str, object],
        *,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> dict[str, object]:
        """Close an open position (reduce-only) through the guarded demo bridge."""
        ...

    def cancel_order(
        self,
        request: Mapping[str, object],
        *,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> dict[str, object]:
        """Cancel a pending order through the guarded demo write bridge."""
        ...


def _to_plain(obj: object) -> object:
    """Convert MT5 namedtuples / dataclasses / sequences into JSON-safe objects."""
    if obj is None or isinstance(obj, bool | int | float | str):
        return obj
    if hasattr(obj, "_asdict"):
        return {str(k): _to_plain(v) for k, v in obj._asdict().items()}
    if isinstance(obj, Mapping):
        return {str(k): _to_plain(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_to_plain(item) for item in obj]
    return str(obj)


def _as_dict(obj: object) -> dict[str, object] | None:
    """Convert an MT5 struct/mapping into a dictionary or None."""
    plain = _to_plain(obj)
    if plain is None:
        return None
    if isinstance(plain, dict):
        return plain
    return None


def _as_dict_list(obj: object) -> list[dict[str, object]]:
    """Convert an MT5 sequence of structs/mappings into a list of dicts."""
    plain = _to_plain(obj)
    if not isinstance(plain, list):
        return []
    return [item for item in plain if isinstance(item, dict)]


def _extract_int(data: Mapping[str, object], key: str) -> int | None:
    raw = data.get(key)
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float | str):
        try:
            return int(raw)
        except ValueError:
            return None
    return None


def _extract_float(data: Mapping[str, object], key: str) -> float | None:
    raw = data.get(key)
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int | float):
        return float(raw)
    if isinstance(raw, str):
        try:
            return float(raw)
        except ValueError:
            return None
    return None


class Mt5DemoWriteBridgeService:
    """Fail-closed write-bridge service enforcing all 4 demo-order guards.

    Exposes ONLY:
    - Write ops: `order_send`, `order_check`, `modify_position_sl_tp`,
      `close_position`, `cancel_order`
    - Read-only verification ops: `ping`, `account_info`, `terminal_info`,
      `symbol_info`, `symbol_info_tick`, `positions_get`, `orders_get`,
      `history_deals_get`, `history_orders_get`
    """

    def __init__(
        self,
        backend: Mt5Backend,
        config: Mt5WriteBridgeConfig,
        verifier: RiskDecisionVerifier,
        *,
        env_getter: Callable[[str], str | None] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._backend = backend
        self._config = config
        self._verifier = verifier
        self._env_getter = env_getter if env_getter is not None else os.environ.get
        self._clock = clock if clock is not None else (lambda: datetime.now(UTC))

    @property
    def config(self) -> Mt5WriteBridgeConfig:
        """Return bridge configuration."""
        return self._config

    def _assert_write_guards(
        self,
        method: str,
        request: Mapping[str, object],
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> None:
        """Enforce all four mandatory demo write guards before touching MT5."""
        # Guard 1: explicit environment flag APEX_DEMO_ORDERS_ENABLED=1.
        flag_val = (self._env_getter(self._config.env_flag_name) or "").strip()
        if flag_val != "1":
            msg = (
                f"Demo write bridge refused {method}: environment flag "
                f"{self._config.env_flag_name} must be '1' (got {flag_val!r})."
            )
            raise Mt5WriteBridgeGuardError(msg)

        # Guard 2 & 3: live account_info must be DEMO and login allow-listed.
        if not self._config.allowed_logins:
            msg = (
                f"Demo write bridge refused {method}: allowed_logins allow-list "
                "is empty."
            )
            raise Mt5WriteBridgeGuardError(msg)

        acct = _as_dict(self._backend.account_info())
        if acct is None:
            msg = (
                f"Demo write bridge refused {method}: MT5 account_info() "
                "unavailable (terminal disconnected or not logged in)."
            )
            raise Mt5WriteBridgeGuardError(msg)

        trade_mode = _extract_int(acct, "trade_mode")
        if trade_mode != ACCOUNT_TRADE_MODE_DEMO:
            msg = (
                f"Demo write bridge refused {method}: account trade_mode="
                f"{trade_mode!r} is NOT DEMO ({ACCOUNT_TRADE_MODE_DEMO}). "
                "Real and contest accounts are strictly forbidden."
            )
            raise Mt5WriteBridgeGuardError(msg)

        login = _extract_int(acct, "login")
        if login is None or login not in self._config.allowed_logins:
            msg = (
                f"Demo write bridge refused {method}: account login={login!r} "
                f"is not in allowed_logins={sorted(self._config.allowed_logins)}."
            )
            raise Mt5WriteBridgeGuardError(msg)

        # Guard 4: valid, unexpired HMAC-signed IndependentRiskAuthority decision.
        now = self._clock().astimezone(UTC)
        self._verifier.verify(intent, decision, now=now)

        # Bind request fields to the signed intent so a valid signature for
        # one symbol/volume/side cannot be replayed on a different MT5 request.
        self._assert_request_matches_intent(method, request, intent, decision)

    def _assert_request_matches_intent(
        self,
        method: str,
        request: Mapping[str, object],
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> None:
        req_symbol = str(request.get("symbol", ""))
        if req_symbol and req_symbol != intent.symbol:
            msg = (
                f"Write bridge refused {method}: request symbol={req_symbol!r} "
                f"does not match signed intent symbol={intent.symbol!r}."
            )
            raise Mt5WriteBridgeGuardError(msg)

        if method in ("order_send", "order_check", "close_position"):
            if not req_symbol:
                msg = f"Write bridge refused {method}: request missing symbol."
                raise Mt5WriteBridgeGuardError(msg)
            req_vol = _extract_float(request, "volume")
            if req_vol is None or req_vol <= 0.0:
                msg = f"Write bridge refused {method}: invalid request volume."
                raise Mt5WriteBridgeGuardError(msg)
            if req_vol > decision.approved_lots + 1e-9:
                msg = (
                    f"Write bridge refused {method}: request volume={req_vol} "
                    f"exceeds risk-approved lots={decision.approved_lots}."
                )
                raise Mt5WriteBridgeGuardError(msg)

            req_type = _extract_int(request, "type")
            if req_type is not None:
                expected_buy = intent.side is Side.LONG
                if expected_buy and req_type not in _BUY_ORDER_TYPES:
                    msg = (
                        f"Write bridge refused {method}: request type={req_type} "
                        "does not match LONG intent."
                    )
                    raise Mt5WriteBridgeGuardError(msg)
                if not expected_buy and req_type not in _SELL_ORDER_TYPES:
                    msg = (
                        f"Write bridge refused {method}: request type={req_type} "
                        "does not match SHORT intent."
                    )
                    raise Mt5WriteBridgeGuardError(msg)

        if method == "close_position":
            if not intent.reduce_only:
                msg = (
                    "Write bridge refused close_position: signed intent must "
                    "explicitly set reduce_only=True."
                )
                raise Mt5WriteBridgeGuardError(msg)
            if _extract_int(request, "position") is None:
                msg = (
                    "Write bridge refused close_position: request must specify "
                    "target hedging position ticket."
                )
                raise Mt5WriteBridgeGuardError(msg)

        if method == "modify_position_sl_tp":
            if _extract_int(request, "action") != TRADE_ACTION_SLTP:
                msg = (
                    "Write bridge refused modify_position_sl_tp: action must be "
                    f"TRADE_ACTION_SLTP ({TRADE_ACTION_SLTP})."
                )
                raise Mt5WriteBridgeGuardError(msg)
            if _extract_int(request, "position") is None:
                msg = (
                    "Write bridge refused modify_position_sl_tp: request must "
                    "specify target hedging position ticket."
                )
                raise Mt5WriteBridgeGuardError(msg)

        if method == "cancel_order" and _extract_int(request, "action") != (
            TRADE_ACTION_REMOVE
        ):
            msg = (
                "Write bridge refused cancel_order: action must be "
                f"TRADE_ACTION_REMOVE ({TRADE_ACTION_REMOVE})."
            )
            raise Mt5WriteBridgeGuardError(msg)

    def dispatch_request(self, payload: Mapping[str, object]) -> dict[str, object]:
        """Dispatch one JSON-RPC request dictionary and return a response dict."""
        method = str(payload.get("method", ""))
        params_raw = payload.get("params", {})
        params: Mapping[str, object] = (
            params_raw if isinstance(params_raw, Mapping) else {}
        )

        try:
            if method in _ALLOWED_READ_METHODS:
                result = self._handle_read(method, params)
                return {"ok": True, "result": result}
            if method in _ALLOWED_WRITE_METHODS:
                result = self._handle_write(method, params)
                return {"ok": True, "result": result}
            msg = f"Method {method!r} is not exposed by the APEX MT5 demo write bridge."
            raise Mt5WriteBridgeGuardError(msg)
        except RiskVetoError as exc:
            _LOGGER.warning(
                "Demo write bridge rejected request (risk veto)",
                extra={"method": method, "error": str(exc)},
            )
            return {"ok": False, "error_type": "RiskVetoError", "error": str(exc)}
        except Mt5WriteBridgeGuardError as exc:
            _LOGGER.error(
                "Demo write bridge blocked request (safety guard)",
                extra={"method": method, "error": str(exc)},
            )
            return {
                "ok": False,
                "error_type": "Mt5WriteBridgeGuardError",
                "error": str(exc),
            }
        except BrokerError as exc:
            _LOGGER.error(
                "Demo write bridge broker error",
                extra={"method": method, "error": str(exc)},
            )
            return {"ok": False, "error_type": "BrokerError", "error": str(exc)}
        except Exception as exc:
            _LOGGER.error(
                "Demo write bridge unexpected error",
                extra={"method": method, "error": str(exc)},
            )
            return {"ok": False, "error_type": type(exc).__name__, "error": str(exc)}

    def _handle_read(
        self,
        method: str,
        params: Mapping[str, object],
    ) -> object:
        if method == "ping":
            return "apex-mt5-demo-write-bridge"
        if method == "account_info":
            return _as_dict(self._backend.account_info())
        if method == "terminal_info":
            return _as_dict(self._backend.terminal_info())
        if method == "symbol_info":
            return _as_dict(self._backend.symbol_info(str(params["symbol"])))
        if method == "symbol_info_tick":
            return _as_dict(self._backend.symbol_info_tick(str(params["symbol"])))
        if method == "positions_get":
            # MetaTrader5 treats an explicit symbol=None / ticket=None as a filter
            # that matches nothing, so only pass filters that were supplied.
            ticket = _extract_int(params, "ticket")
            if params.get("symbol") is not None:
                sym = str(params["symbol"])
                raw_positions = (
                    self._backend.positions_get(symbol=sym, ticket=ticket)
                    if ticket is not None
                    else self._backend.positions_get(symbol=sym)
                )
            elif ticket is not None:
                raw_positions = self._backend.positions_get(ticket=ticket)
            else:
                raw_positions = self._backend.positions_get()
            return _as_dict_list(raw_positions)
        if method == "orders_get":
            oticket = _extract_int(params, "ticket")
            if params.get("symbol") is not None:
                osym = str(params["symbol"])
                raw_orders = (
                    self._backend.orders_get(symbol=osym, ticket=oticket)
                    if oticket is not None
                    else self._backend.orders_get(symbol=osym)
                )
            elif oticket is not None:
                raw_orders = self._backend.orders_get(ticket=oticket)
            else:
                raw_orders = self._backend.orders_get()
            return _as_dict_list(raw_orders)
        if method == "history_deals_get":
            d_from = _extract_int(params, "date_from") or 0
            d_to = _extract_int(params, "date_to") or 0
            return _as_dict_list(self._backend.history_deals_get(d_from, d_to))
        if method == "history_orders_get":
            d_from = _extract_int(params, "date_from") or 0
            d_to = _extract_int(params, "date_to") or 0
            return _as_dict_list(self._backend.history_orders_get(d_from, d_to))
        msg = f"Unsupported read method: {method!r}"
        raise Mt5WriteBridgeGuardError(msg)

    def _handle_write(
        self,
        method: str,
        params: Mapping[str, object],
    ) -> dict[str, object]:
        req_raw = params.get("request")
        intent_raw = params.get("intent")
        decision_raw = params.get("decision")
        if not isinstance(req_raw, Mapping):
            msg = f"Write bridge {method} requires a mapping 'request'."
            raise Mt5WriteBridgeGuardError(msg)
        if not isinstance(intent_raw, Mapping) or not isinstance(decision_raw, Mapping):
            msg = (
                f"Write bridge {method} requires signed 'intent' and 'decision' "
                "from IndependentRiskAuthority."
            )
            raise RiskVetoError(msg)

        try:
            intent = intent_from_dict(intent_raw)
            decision = decision_from_dict(decision_raw)
        except Exception as exc:
            msg = f"Malformed signed intent/decision payload: {exc}"
            raise RiskVetoError(msg) from exc

        self._assert_write_guards(method, req_raw, intent, decision)

        mt5_req = dict(req_raw)
        if method == "order_check":
            res = _as_dict(self._backend.order_check(mt5_req))
        else:
            res = _as_dict(self._backend.order_send(mt5_req))

        if res is None:
            code, desc = self._backend.last_error()
            msg = f"MT5 backend returned None for {method} (last_error={code}: {desc})."
            raise BrokerError(msg)
        return res


class _BridgeTcpRequestHandler(socketserver.StreamRequestHandler):
    """Newline-delimited JSON handler for `Mt5DemoWriteBridgeServer`."""

    server: _Mt5ThreadingTcpServer

    def handle(self) -> None:
        while True:
            raw_line = self.rfile.readline()
            if not raw_line:
                break
            try:
                payload = json.loads(raw_line.decode("utf-8"))
                if not isinstance(payload, Mapping):
                    resp: dict[str, object] = {
                        "ok": False,
                        "error_type": "ValueError",
                        "error": "JSON request must be an object",
                    }
                else:
                    resp = self.server.service.dispatch_request(payload)
            except json.JSONDecodeError as exc:
                resp = {
                    "ok": False,
                    "error_type": "JSONDecodeError",
                    "error": f"Invalid JSON: {exc}",
                }
            encoded = (json.dumps(resp) + "\n").encode("utf-8")
            self.wfile.write(encoded)
            self.wfile.flush()


class _Mt5ThreadingTcpServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        service: Mt5DemoWriteBridgeService,
    ) -> None:
        self.service = service
        super().__init__(server_address, _BridgeTcpRequestHandler)


class Mt5DemoWriteBridgeServer:
    """Loopback TCP JSON-lines server hosting `Mt5DemoWriteBridgeService`."""

    def __init__(self, service: Mt5DemoWriteBridgeService) -> None:
        self._service = service
        self._tcp = _Mt5ThreadingTcpServer(
            (service.config.host, service.config.port),
            service,
        )
        self._thread: threading.Thread | None = None

    @property
    def server_address(self) -> tuple[str, int]:
        """Return bound `(host, port)` tuple."""
        host, port = self._tcp.server_address[:2]
        return (str(host), int(port))

    def start_in_background(self) -> None:
        """Start serving requests on a daemon thread."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._tcp.serve_forever,
            name="apex-mt5-demo-write-bridge",
            daemon=True,
        )
        self._thread.start()

    def serve_forever(self) -> None:
        """Run the server loop in the calling thread."""
        self._tcp.serve_forever()

    def shutdown(self) -> None:
        """Stop serving and close the listening socket."""
        self._tcp.shutdown()
        self._tcp.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None


def _raise_rpc_error(response: Mapping[str, object]) -> None:
    err_type = str(response.get("error_type", "BrokerError"))
    err_msg = str(response.get("error", "Unknown bridge error"))
    if err_type == "RiskVetoError":
        raise RiskVetoError(err_msg)
    if err_type == "Mt5WriteBridgeGuardError":
        raise Mt5WriteBridgeGuardError(err_msg)
    raise BrokerError(err_msg)


class _BaseWriteBridgeClient:
    """Shared typed RPC client logic over a transport callable."""

    def _call(
        self,
        method: str,
        params: Mapping[str, object] | None = None,
    ) -> object:
        raise NotImplementedError

    def ping(self) -> str:
        return str(self._call("ping"))

    def account_info(self) -> dict[str, object] | None:
        res = self._call("account_info")
        return res if isinstance(res, dict) else None

    def terminal_info(self) -> dict[str, object] | None:
        res = self._call("terminal_info")
        return res if isinstance(res, dict) else None

    def symbol_info(self, symbol: str) -> dict[str, object] | None:
        res = self._call("symbol_info", {"symbol": symbol})
        return res if isinstance(res, dict) else None

    def symbol_info_tick(self, symbol: str) -> dict[str, object] | None:
        res = self._call("symbol_info_tick", {"symbol": symbol})
        return res if isinstance(res, dict) else None

    def positions_get(
        self,
        *,
        symbol: str | None = None,
        ticket: int | None = None,
    ) -> list[dict[str, object]]:
        res = self._call("positions_get", {"symbol": symbol, "ticket": ticket})
        return res if isinstance(res, list) else []

    def orders_get(
        self,
        *,
        symbol: str | None = None,
        ticket: int | None = None,
    ) -> list[dict[str, object]]:
        res = self._call("orders_get", {"symbol": symbol, "ticket": ticket})
        return res if isinstance(res, list) else []

    def history_deals_get(
        self,
        date_from: int,
        date_to: int,
    ) -> list[dict[str, object]]:
        res = self._call(
            "history_deals_get",
            {"date_from": date_from, "date_to": date_to},
        )
        return res if isinstance(res, list) else []

    def history_orders_get(
        self,
        date_from: int,
        date_to: int,
    ) -> list[dict[str, object]]:
        res = self._call(
            "history_orders_get",
            {"date_from": date_from, "date_to": date_to},
        )
        return res if isinstance(res, list) else []

    def _write_call(
        self,
        method: str,
        request: Mapping[str, object],
        *,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> dict[str, object]:
        res = self._call(
            method,
            {
                "request": dict(request),
                "intent": intent_to_dict(intent),
                "decision": decision_to_dict(decision),
            },
        )
        if not isinstance(res, dict):
            msg = f"Unexpected non-dict response from write bridge {method}"
            raise BrokerError(msg)
        return res

    def order_check(
        self,
        request: Mapping[str, object],
        *,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> dict[str, object]:
        return self._write_call(
            "order_check", request, intent=intent, decision=decision
        )

    def order_send(
        self,
        request: Mapping[str, object],
        *,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> dict[str, object]:
        return self._write_call("order_send", request, intent=intent, decision=decision)

    def modify_position_sl_tp(
        self,
        request: Mapping[str, object],
        *,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> dict[str, object]:
        return self._write_call(
            "modify_position_sl_tp", request, intent=intent, decision=decision
        )

    def close_position(
        self,
        request: Mapping[str, object],
        *,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> dict[str, object]:
        return self._write_call(
            "close_position", request, intent=intent, decision=decision
        )

    def cancel_order(
        self,
        request: Mapping[str, object],
        *,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> dict[str, object]:
        return self._write_call(
            "cancel_order", request, intent=intent, decision=decision
        )


class InProcessMt5WriteBridgeClient(_BaseWriteBridgeClient):
    """In-process client wrapping `Mt5DemoWriteBridgeService` for tests."""

    def __init__(self, service: Mt5DemoWriteBridgeService) -> None:
        self._service = service

    def _call(
        self,
        method: str,
        params: Mapping[str, object] | None = None,
    ) -> object:
        payload: dict[str, object] = {
            "method": method,
            "params": dict(params) if params is not None else {},
        }
        resp = self._service.dispatch_request(payload)
        if resp.get("ok") is not True:
            _raise_rpc_error(resp)
        return resp.get("result")


class Mt5DemoWriteBridgeClient(_BaseWriteBridgeClient):
    """TCP JSON-lines client for the isolated MT5 demo write bridge."""

    def __init__(
        self,
        host: str = DEFAULT_WRITE_BRIDGE_HOST,
        port: int = DEFAULT_WRITE_BRIDGE_PORT,
        *,
        timeout_seconds: float = 15.0,
    ) -> None:
        if port == READ_ONLY_BRIDGE_PORT:
            msg = (
                f"Mt5DemoWriteBridgeClient cannot connect to read-only bridge "
                f"port {READ_ONLY_BRIDGE_PORT}."
            )
            raise ValueError(msg)
        self._host = host
        self._port = port
        self._timeout = timeout_seconds

    def _call(
        self,
        method: str,
        params: Mapping[str, object] | None = None,
    ) -> object:
        payload = {
            "method": method,
            "params": dict(params) if params is not None else {},
        }
        encoded = (json.dumps(payload) + "\n").encode("utf-8")
        try:
            with socket.create_connection(
                (self._host, self._port), timeout=self._timeout
            ) as sock:
                sock.settimeout(self._timeout)
                sock.sendall(encoded)
                reader = sock.makefile("rb")
                line = reader.readline()
        except OSError as exc:
            msg = (
                f"MT5 demo write bridge connection failed "
                f"({self._host}:{self._port}): {exc}"
            )
            raise BrokerError(msg) from exc

        if not line:
            msg = "MT5 demo write bridge closed connection before responding"
            raise BrokerError(msg)
        resp = json.loads(line.decode("utf-8"))
        if not isinstance(resp, Mapping):
            msg = "Malformed non-object response from MT5 demo write bridge"
            raise BrokerError(msg)
        if resp.get("ok") is not True:
            _raise_rpc_error(resp)
        return resp.get("result")

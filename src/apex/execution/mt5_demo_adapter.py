"""Writable MT5 DEMO broker adapter (shipped DISABLED behind ExecutionInterlock).

Implements `LiveBrokerAdapter` for MT5 DEMO accounts only, routing all writes
through `Mt5WriteBridgeClient` (port 18813 by default; never the read-only
bridge on 18812).

Safety & execution invariants:
- Hard-disabled by default: every mutating call invokes
  `self._interlock.assert_live_allowed()`.
- Demo-only guard: refuses any account whose `trade_mode != DEMO` or whose
  `login` is not in `config.allowed_logins`.
- Signed risk decision required on every write (passed directly or staged via
  `stage_authorization` before `DefaultOrderManagementSystem.submit_intent`).
- Mandatory stop-loss on entry orders (`reduce_only=False`): rejects missing,
  non-positive, or non-finite `stop_price` before touching the bridge.
- Deterministic idempotency key embedded in MT5 `comment` (<= 31 chars) to
  prevent duplicate submissions across retries or disconnects.
- Post-submit verification: never assumes a fill from `order_send` alone;
  always confirms via `positions_get`, `orders_get`, and `history_deals_get`.
- Hedging account mode: preserves one `Position` per broker ticket (never nets
  distinct tickets on the same symbol) and targets exact tickets for SL/TP
  modifications and explicit reduce-only closes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from apex.execution.order_audit import OrderAuditLog, OriginRecord

import hashlib
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from apex.config import ExecutionSafetyConfig
from apex.domain import (
    BrokerError,
    Fill,
    Order,
    OrderIntent,
    OrderStatus,
    OrderType,
    Position,
    RiskDecision,
    RiskVetoError,
    Side,
)
from apex.execution.interfaces import ExecutionInterlock
from apex.execution.mt5_write_bridge import (
    ACCOUNT_TRADE_MODE_DEMO,
    ORDER_FILLING_IOC,
    ORDER_TIME_GTC,
    ORDER_TYPE_BUY,
    ORDER_TYPE_BUY_LIMIT,
    ORDER_TYPE_BUY_STOP,
    ORDER_TYPE_SELL,
    ORDER_TYPE_SELL_LIMIT,
    ORDER_TYPE_SELL_STOP,
    TRADE_ACTION_DEAL,
    TRADE_ACTION_PENDING,
    TRADE_ACTION_REMOVE,
    TRADE_ACTION_SLTP,
    Mt5WriteBridgeClient,
    Mt5WriteBridgeGuardError,
)
from apex.observability import get_logger

__all__ = [
    "TRADE_RETCODE_AUTOTRADING_DISABLED_BY_CLIENT",
    "TRADE_RETCODE_AUTOTRADING_DISABLED_BY_SERVER",
    "TRADE_RETCODE_CANCEL",
    "TRADE_RETCODE_CONNECTION",
    "TRADE_RETCODE_DONE",
    "TRADE_RETCODE_DONE_PARTIAL",
    "TRADE_RETCODE_ERROR",
    "TRADE_RETCODE_INVALID",
    "TRADE_RETCODE_INVALID_FILL",
    "TRADE_RETCODE_INVALID_PRICE",
    "TRADE_RETCODE_INVALID_STOPS",
    "TRADE_RETCODE_INVALID_VOLUME",
    "TRADE_RETCODE_LIMIT_ORDERS",
    "TRADE_RETCODE_MARKET_CLOSED",
    "TRADE_RETCODE_NO_MONEY",
    "TRADE_RETCODE_ONLY_REAL",
    "TRADE_RETCODE_PLACED",
    "TRADE_RETCODE_POSITION_CLOSED",
    "TRADE_RETCODE_PRICE_CHANGED",
    "TRADE_RETCODE_PRICE_OFF",
    "TRADE_RETCODE_REJECT",
    "TRADE_RETCODE_REQUOTE",
    "TRADE_RETCODE_TIMEOUT",
    "TRADE_RETCODE_TOO_MANY_REQUESTS",
    "Mt5DemoAdapterConfig",
    "Mt5DemoBrokerAdapter",
    "Mt5RetcodeCategory",
    "RetcodeClassification",
    "classify_retcode",
    "make_mt5_comment",
]

_LOGGER = get_logger("apex.execution.mt5_demo_adapter")

# Standard MetaTrader 5 trade server return codes.
TRADE_RETCODE_REQUOTE = 10004
TRADE_RETCODE_REJECT = 10006
TRADE_RETCODE_CANCEL = 10007
TRADE_RETCODE_PLACED = 10008
TRADE_RETCODE_DONE = 10009
TRADE_RETCODE_DONE_PARTIAL = 10010
TRADE_RETCODE_ERROR = 10011
TRADE_RETCODE_TIMEOUT = 10012
TRADE_RETCODE_INVALID = 10013
TRADE_RETCODE_INVALID_VOLUME = 10014
TRADE_RETCODE_INVALID_PRICE = 10015
TRADE_RETCODE_INVALID_STOPS = 10016
TRADE_RETCODE_TRADE_DISABLED = 10017
TRADE_RETCODE_MARKET_CLOSED = 10018
TRADE_RETCODE_NO_MONEY = 10019
TRADE_RETCODE_PRICE_CHANGED = 10020
TRADE_RETCODE_PRICE_OFF = 10021
TRADE_RETCODE_TOO_MANY_REQUESTS = 10024
TRADE_RETCODE_AUTOTRADING_DISABLED_BY_SERVER = 10026
TRADE_RETCODE_AUTOTRADING_DISABLED_BY_CLIENT = 10027
TRADE_RETCODE_INVALID_FILL = 10030
TRADE_RETCODE_CONNECTION = 10031
TRADE_RETCODE_ONLY_REAL = 10032
TRADE_RETCODE_LIMIT_ORDERS = 10033
TRADE_RETCODE_POSITION_CLOSED = 10036

# MT5 position type constants.
_POSITION_TYPE_BUY = 0
_POSITION_TYPE_SELL = 1

# MT5 comment field hard limit is 31 ASCII characters.
_MT5_COMMENT_MAX_LEN = 31


class Mt5RetcodeCategory(StrEnum):
    """Normalized execution category for an MT5 trade server return code."""

    FILLED = "FILLED"
    PARTIAL = "PARTIAL"
    PLACED = "PLACED"
    REQUOTE = "REQUOTE"
    TIMEOUT = "TIMEOUT"
    DISCONNECTED = "DISCONNECTED"
    REJECTED = "REJECTED"
    DISABLED = "DISABLED"
    INVALID = "INVALID"


@dataclass(frozen=True, slots=True)
class RetcodeClassification:
    """Mapped outcome for a MetaTrader 5 trade return code."""

    retcode: int
    category: Mt5RetcodeCategory
    order_status: OrderStatus
    description: str
    ambiguous: bool = False


_RETCODE_MAP: dict[int, RetcodeClassification] = {
    TRADE_RETCODE_DONE: RetcodeClassification(
        TRADE_RETCODE_DONE,
        Mt5RetcodeCategory.FILLED,
        OrderStatus.FILLED,
        "Request completed",
    ),
    TRADE_RETCODE_DONE_PARTIAL: RetcodeClassification(
        TRADE_RETCODE_DONE_PARTIAL,
        Mt5RetcodeCategory.PARTIAL,
        OrderStatus.PARTIALLY_FILLED,
        "Request completed partially",
    ),
    TRADE_RETCODE_PLACED: RetcodeClassification(
        TRADE_RETCODE_PLACED,
        Mt5RetcodeCategory.PLACED,
        OrderStatus.SUBMITTED,
        "Pending order placed",
    ),
    TRADE_RETCODE_REQUOTE: RetcodeClassification(
        TRADE_RETCODE_REQUOTE,
        Mt5RetcodeCategory.REQUOTE,
        OrderStatus.REJECTED,
        "Requote",
    ),
    TRADE_RETCODE_PRICE_CHANGED: RetcodeClassification(
        TRADE_RETCODE_PRICE_CHANGED,
        Mt5RetcodeCategory.REQUOTE,
        OrderStatus.REJECTED,
        "Price changed",
    ),
    TRADE_RETCODE_PRICE_OFF: RetcodeClassification(
        TRADE_RETCODE_PRICE_OFF,
        Mt5RetcodeCategory.REQUOTE,
        OrderStatus.REJECTED,
        "Off quotes",
    ),
    TRADE_RETCODE_TIMEOUT: RetcodeClassification(
        TRADE_RETCODE_TIMEOUT,
        Mt5RetcodeCategory.TIMEOUT,
        OrderStatus.REJECTED,
        "Request timed out",
        ambiguous=True,
    ),
    TRADE_RETCODE_CONNECTION: RetcodeClassification(
        TRADE_RETCODE_CONNECTION,
        Mt5RetcodeCategory.DISCONNECTED,
        OrderStatus.REJECTED,
        "No connection with trade server",
        ambiguous=True,
    ),
    TRADE_RETCODE_REJECT: RetcodeClassification(
        TRADE_RETCODE_REJECT,
        Mt5RetcodeCategory.REJECTED,
        OrderStatus.REJECTED,
        "Request rejected",
    ),
    TRADE_RETCODE_CANCEL: RetcodeClassification(
        TRADE_RETCODE_CANCEL,
        Mt5RetcodeCategory.REJECTED,
        OrderStatus.CANCELLED,
        "Request cancelled by trader",
    ),
    TRADE_RETCODE_ERROR: RetcodeClassification(
        TRADE_RETCODE_ERROR,
        Mt5RetcodeCategory.REJECTED,
        OrderStatus.REJECTED,
        "Request processing error",
    ),
    TRADE_RETCODE_INVALID: RetcodeClassification(
        TRADE_RETCODE_INVALID,
        Mt5RetcodeCategory.INVALID,
        OrderStatus.REJECTED,
        "Invalid request",
    ),
    TRADE_RETCODE_INVALID_VOLUME: RetcodeClassification(
        TRADE_RETCODE_INVALID_VOLUME,
        Mt5RetcodeCategory.INVALID,
        OrderStatus.REJECTED,
        "Invalid volume",
    ),
    TRADE_RETCODE_INVALID_PRICE: RetcodeClassification(
        TRADE_RETCODE_INVALID_PRICE,
        Mt5RetcodeCategory.INVALID,
        OrderStatus.REJECTED,
        "Invalid price",
    ),
    TRADE_RETCODE_INVALID_STOPS: RetcodeClassification(
        TRADE_RETCODE_INVALID_STOPS,
        Mt5RetcodeCategory.INVALID,
        OrderStatus.REJECTED,
        "Invalid stops",
    ),
    TRADE_RETCODE_INVALID_FILL: RetcodeClassification(
        TRADE_RETCODE_INVALID_FILL,
        Mt5RetcodeCategory.INVALID,
        OrderStatus.REJECTED,
        "Invalid order filling type",
    ),
    TRADE_RETCODE_TRADE_DISABLED: RetcodeClassification(
        TRADE_RETCODE_TRADE_DISABLED,
        Mt5RetcodeCategory.DISABLED,
        OrderStatus.REJECTED,
        "Trading disabled for symbol",
    ),
    TRADE_RETCODE_MARKET_CLOSED: RetcodeClassification(
        TRADE_RETCODE_MARKET_CLOSED,
        Mt5RetcodeCategory.REJECTED,
        OrderStatus.REJECTED,
        "Market is closed",
    ),
    TRADE_RETCODE_NO_MONEY: RetcodeClassification(
        TRADE_RETCODE_NO_MONEY,
        Mt5RetcodeCategory.REJECTED,
        OrderStatus.REJECTED,
        "Insufficient funds",
    ),
    TRADE_RETCODE_TOO_MANY_REQUESTS: RetcodeClassification(
        TRADE_RETCODE_TOO_MANY_REQUESTS,
        Mt5RetcodeCategory.REJECTED,
        OrderStatus.REJECTED,
        "Too many requests",
    ),
    TRADE_RETCODE_AUTOTRADING_DISABLED_BY_SERVER: RetcodeClassification(
        TRADE_RETCODE_AUTOTRADING_DISABLED_BY_SERVER,
        Mt5RetcodeCategory.DISABLED,
        OrderStatus.REJECTED,
        "Autotrading disabled by server",
    ),
    TRADE_RETCODE_AUTOTRADING_DISABLED_BY_CLIENT: RetcodeClassification(
        TRADE_RETCODE_AUTOTRADING_DISABLED_BY_CLIENT,
        Mt5RetcodeCategory.DISABLED,
        OrderStatus.REJECTED,
        "Autotrading disabled by client terminal (AlgoTrading OFF)",
    ),
    TRADE_RETCODE_ONLY_REAL: RetcodeClassification(
        TRADE_RETCODE_ONLY_REAL,
        Mt5RetcodeCategory.DISABLED,
        OrderStatus.REJECTED,
        "Operation allowed only for real accounts",
    ),
    TRADE_RETCODE_LIMIT_ORDERS: RetcodeClassification(
        TRADE_RETCODE_LIMIT_ORDERS,
        Mt5RetcodeCategory.REJECTED,
        OrderStatus.REJECTED,
        "Number of pending orders reached broker limit",
    ),
    TRADE_RETCODE_POSITION_CLOSED: RetcodeClassification(
        TRADE_RETCODE_POSITION_CLOSED,
        Mt5RetcodeCategory.REJECTED,
        OrderStatus.REJECTED,
        "Position already closed",
    ),
}


def classify_retcode(retcode: int) -> RetcodeClassification:
    """Classify an MT5 trade return code into a normalized execution outcome."""
    found = _RETCODE_MAP.get(retcode)
    if found is not None:
        return found
    return RetcodeClassification(
        retcode=retcode,
        category=Mt5RetcodeCategory.REJECTED,
        order_status=OrderStatus.REJECTED,
        description=f"Unknown MT5 retcode {retcode}",
    )


def make_mt5_comment(client_order_id: str, *, prefix: str = "apex:") -> str:
    """Build a deterministic <=31-char MT5 comment serving as idempotency key."""
    clean = client_order_id.strip()
    candidate = f"{prefix}{clean}" if not clean.startswith(prefix) else clean
    if len(candidate) <= _MT5_COMMENT_MAX_LEN:
        return candidate
    digest = hashlib.sha256(clean.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}{digest}"[:_MT5_COMMENT_MAX_LEN]


@dataclass(frozen=True, slots=True)
class Mt5DemoAdapterConfig:
    """Configuration for `Mt5DemoBrokerAdapter`."""

    allowed_logins: frozenset[int] = frozenset()
    magic_number: int = 20261231
    deviation_points: int = 20
    filling_type: int = ORDER_FILLING_IOC
    comment_prefix: str = "apex:"
    history_lookback_seconds: int = 3600
    sl_confirm_tolerance_abs: float = 1e-4


@dataclass(frozen=True, slots=True)
class _StagedAuth:
    intent: OrderIntent
    decision: RiskDecision
    position_ticket: int | None = None


def _as_int(mapping: Mapping[str, object], key: str, default: int = 0) -> int:
    raw = mapping.get(key)
    if isinstance(raw, bool) or raw is None:
        return default
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float | str):
        try:
            return int(raw)
        except ValueError:
            return default
    return default


def _as_float(mapping: Mapping[str, object], key: str, default: float = 0.0) -> float:
    raw = mapping.get(key)
    if isinstance(raw, bool) or raw is None:
        return default
    if isinstance(raw, int | float):
        return float(raw)
    if isinstance(raw, str):
        try:
            return float(raw)
        except ValueError:
            return default
    return default


def _mt5_order_type(side: Side, order_type: OrderType) -> int:
    if order_type is OrderType.MARKET:
        return ORDER_TYPE_BUY if side is Side.LONG else ORDER_TYPE_SELL
    if order_type is OrderType.LIMIT:
        return ORDER_TYPE_BUY_LIMIT if side is Side.LONG else ORDER_TYPE_SELL_LIMIT
    return ORDER_TYPE_BUY_STOP if side is Side.LONG else ORDER_TYPE_SELL_STOP


class Mt5DemoBrokerAdapter:
    """Writable MT5 DEMO broker adapter gated by `ExecutionInterlock`.

    Shipped DISABLED by default. Never connects to the read-only bridge on
    127.0.0.1:18812 and refuses any non-DEMO or non-allow-listed login.
    """

    def __init__(
        self,
        interlock: ExecutionInterlock | None = None,
        *,
        bridge: Mt5WriteBridgeClient | None = None,
        config: Mt5DemoAdapterConfig | None = None,
        clock: Callable[[], datetime] | None = None,
        audit_log: OrderAuditLog | None = None,
    ) -> None:
        self._audit_log = audit_log
        self._interlock = (
            interlock
            if interlock is not None
            else ExecutionInterlock(ExecutionSafetyConfig())
        )
        self._bridge = bridge
        self._config = config if config is not None else Mt5DemoAdapterConfig()
        self._clock = clock if clock is not None else (lambda: datetime.now(UTC))

        self._staged_auth: dict[str, _StagedAuth] = {}
        self._submitted_by_idempotency: dict[str, Order] = {}
        self._ambiguous_keys: set[str] = set()
        self._fills_by_order: dict[str, list[Fill]] = {}
        self._order_broker_tickets: dict[str, int] = {}
        self._order_symbols: dict[str, str] = {}
        # MT5 comment (idempotency key) -> (client order id, intent id, strategy id)
        self._origin_by_comment: dict[str, tuple[str, str, str]] = {}
        # Broker hedging ticket -> (client order id, intent id, strategy id)
        self._origin_by_ticket: dict[int, tuple[str, str, str]] = {}
        self._audit_origin_cache: (
            tuple[tuple[int, int], dict[str, OriginRecord]] | None
        ) = None

    @property
    def interlock(self) -> ExecutionInterlock:
        """Return the safety interlock guarding all mutating methods."""
        return self._interlock

    def stage_authorization(
        self,
        intent: OrderIntent,
        decision: RiskDecision,
        *,
        position_ticket: int | None = None,
    ) -> None:
        """Stage a signed `(intent, decision)` pair for the next OMS `submit_order`."""
        self._staged_auth[intent.intent_id] = _StagedAuth(
            intent=intent,
            decision=decision,
            position_ticket=position_ticket,
        )

    def _require_bridge(self) -> Mt5WriteBridgeClient:
        if self._bridge is None:
            msg = "Mt5DemoBrokerAdapter has no write bridge configured."
            raise BrokerError(msg)
        return self._bridge

    def _assert_demo_account(self, bridge: Mt5WriteBridgeClient) -> dict[str, object]:
        """Verify live broker account is DEMO and login is allow-listed."""
        if not self._config.allowed_logins:
            msg = "Mt5DemoBrokerAdapter refused write: allowed_logins is empty."
            raise Mt5WriteBridgeGuardError(msg)
        acct = bridge.account_info()
        if acct is None:
            msg = (
                "Mt5DemoBrokerAdapter refused write: account_info() unavailable "
                "(terminal disconnected)."
            )
            raise BrokerError(msg)
        trade_mode = _as_int(acct, "trade_mode", default=-1)
        if trade_mode != ACCOUNT_TRADE_MODE_DEMO:
            msg = (
                f"Mt5DemoBrokerAdapter refused write: account trade_mode="
                f"{trade_mode} is not DEMO ({ACCOUNT_TRADE_MODE_DEMO})."
            )
            raise Mt5WriteBridgeGuardError(msg)
        login = _as_int(acct, "login", default=-1)
        if login not in self._config.allowed_logins:
            msg = (
                f"Mt5DemoBrokerAdapter refused write: login={login} not in "
                f"allowed_logins={sorted(self._config.allowed_logins)}."
            )
            raise Mt5WriteBridgeGuardError(msg)
        return acct

    def _resolve_auth(
        self,
        intent_id: str,
        intent: OrderIntent | None,
        decision: RiskDecision | None,
        position_ticket: int | None,
    ) -> tuple[OrderIntent, RiskDecision, int | None]:
        if intent is not None and decision is not None:
            return intent, decision, position_ticket
        staged = self._staged_auth.pop(intent_id, None)
        if staged is None:
            msg = (
                f"Mt5DemoBrokerAdapter requires a signed (OrderIntent, RiskDecision) "
                f"for intent_id={intent_id!r}."
            )
            raise RiskVetoError(msg)
        ticket = (
            position_ticket if position_ticket is not None else staged.position_ticket
        )
        return staged.intent, staged.decision, ticket

    def check_order(
        self,
        order: Order,
        *,
        intent: OrderIntent,
        decision: RiskDecision,
        reduce_only: bool = False,
        position_ticket: int | None = None,
    ) -> dict[str, object]:
        """Run MT5 `order_check` through the guarded demo write bridge."""
        self._interlock.assert_live_allowed()
        bridge = self._require_bridge()
        self._assert_demo_account(bridge)
        comment = make_mt5_comment(order.order_id, prefix=self._config.comment_prefix)
        request = self._build_order_request(
            bridge=bridge,
            order=order,
            intent=intent,
            comment=comment,
            reduce_only=reduce_only,
            position_ticket=position_ticket,
        )
        self._audit(
            "BROKER_CALL_BEFORE",
            {"method": "order_check", "order_id": order.order_id, "request": request},
        )
        result = bridge.order_check(request, intent=intent, decision=decision)
        self._audit(
            "BROKER_CALL_AFTER",
            {"method": "order_check", "order_id": order.order_id, "response": result},
        )
        return result

    def submit_order(
        self,
        order: Order,
        *,
        intent: OrderIntent | None = None,
        decision: RiskDecision | None = None,
        reduce_only: bool = False,
        position_ticket: int | None = None,
    ) -> Order:
        """Submit a market, pending, or explicit reduce-only order to MT5 DEMO.

        Enforces:
        1. `ExecutionInterlock.assert_live_allowed()`
        2. Live DEMO trade_mode + login allow-list
        3. Signed `(intent, decision)` from `IndependentRiskAuthority`
        4. Idempotency via MT5 comment (prevents duplicate submissions)
        5. Mandatory protective stop-loss on entry orders (`reduce_only=False`)
        6. Post-submit verification via `positions_get`/`orders_get`/`history_deals_get`
        """
        self._interlock.assert_live_allowed()
        bridge = self._require_bridge()
        self._assert_demo_account(bridge)

        resolved_intent, resolved_decision, resolved_ticket = self._resolve_auth(
            order.intent_id, intent, decision, position_ticket
        )
        effective_reduce_only = reduce_only or resolved_intent.reduce_only

        comment = make_mt5_comment(order.order_id, prefix=self._config.comment_prefix)

        # Idempotency check: never duplicate an already-submitted order.
        prior = self._submitted_by_idempotency.get(comment)
        if prior is not None:
            _LOGGER.info(
                "Duplicate submit_order suppressed by idempotency key",
                extra={"order_id": order.order_id, "comment": comment},
            )
            return prior

        if comment in self._ambiguous_keys:
            reconciled = self._reconcile_by_comment(bridge, order, comment)
            if reconciled is not None:
                self._ambiguous_keys.discard(comment)
                self._submitted_by_idempotency[comment] = reconciled
                return reconciled
            msg = (
                f"Order {order.order_id!r} (comment={comment!r}) has an unresolved "
                "ambiguous prior submission; refusing blind duplicate submit."
            )
            raise BrokerError(msg)

        # Mandatory stop-loss on all entry orders.
        if not effective_reduce_only and (
            order.stop_price is None
            or not math.isfinite(order.stop_price)
            or order.stop_price <= 0.0
        ):
            msg = (
                f"Mandatory stop_price required on entry order {order.order_id!r} "
                f"(got stop_price={order.stop_price!r})."
            )
            raise BrokerError(msg)

        if not effective_reduce_only:
            self._origin_by_comment[comment] = (
                order.order_id,
                resolved_intent.intent_id,
                order.strategy_id or resolved_intent.strategy_id,
            )
        request = self._build_order_request(
            bridge=bridge,
            order=order,
            intent=resolved_intent,
            comment=comment,
            reduce_only=effective_reduce_only,
            position_ticket=resolved_ticket,
        )

        # Submit to write bridge; handle disconnect/timeout mid-order safely.
        method = "close_position" if effective_reduce_only else "order_send"
        self._audit(
            "BROKER_CALL_BEFORE",
            {
                "method": method,
                "order_id": order.order_id,
                "intent_id": resolved_intent.intent_id,
                "decision_id": resolved_decision.decision_id,
                "reduce_only": effective_reduce_only,
                "strategy_id": order.strategy_id or resolved_intent.strategy_id,
                "comment": comment,
                "request": request,
            },
        )
        try:
            if effective_reduce_only:
                raw_res = bridge.close_position(
                    request, intent=resolved_intent, decision=resolved_decision
                )
            else:
                raw_res = bridge.order_send(
                    request, intent=resolved_intent, decision=resolved_decision
                )
        except (RiskVetoError, Mt5WriteBridgeGuardError) as exc:
            self._audit(
                "BROKER_CALL_REFUSED",
                {"method": method, "order_id": order.order_id, "error": str(exc)},
            )
            raise
        except BrokerError as exc:
            self._audit(
                "BROKER_CALL_ERROR",
                {"method": method, "order_id": order.order_id, "error": str(exc)},
            )
            # Disconnect or transport failure mid-order: never assume failure
            # and never blindly resubmit; try reconciling by idempotency comment.
            _LOGGER.error(
                "Bridge transport error during order_send; probing broker state",
                extra={
                    "order_id": order.order_id,
                    "comment": comment,
                    "error": str(exc),
                },
            )
            reconciled = self._try_reconcile_after_error(bridge, order, comment)
            if reconciled is not None:
                self._submitted_by_idempotency[comment] = reconciled
                return reconciled
            self._ambiguous_keys.add(comment)
            msg = (
                f"Order {order.order_id!r} interrupted mid-order ({exc}); "
                "broker state could not be confirmed (marked ambiguous to block "
                "duplicate submission)."
            )
            raise BrokerError(msg) from exc

        self._audit(
            "BROKER_CALL_AFTER",
            {"method": method, "order_id": order.order_id, "response": raw_res},
        )
        retcode = _as_int(raw_res, "retcode", default=-1)
        classified = classify_retcode(retcode)
        broker_ticket = _as_int(raw_res, "order", default=0)

        if classified.ambiguous:
            reconciled = self._try_reconcile_after_error(bridge, order, comment)
            if reconciled is not None:
                self._submitted_by_idempotency[comment] = reconciled
                return reconciled
            self._ambiguous_keys.add(comment)
            msg = (
                f"Order {order.order_id!r} returned ambiguous MT5 retcode "
                f"{retcode} ({classified.description}) and could not be confirmed "
                "via broker state."
            )
            raise BrokerError(msg)

        if classified.category in (
            Mt5RetcodeCategory.REJECTED,
            Mt5RetcodeCategory.REQUOTE,
            Mt5RetcodeCategory.DISABLED,
            Mt5RetcodeCategory.INVALID,
        ):
            rejected = replace(
                order,
                status=classified.order_status,
                broker_order_id=str(broker_ticket) if broker_ticket > 0 else None,
            )
            _LOGGER.warning(
                "MT5 order rejected",
                extra={
                    "order_id": order.order_id,
                    "retcode": retcode,
                    "category": classified.category.value,
                    "description": classified.description,
                },
            )
            self._submitted_by_idempotency[comment] = rejected
            return rejected

        # Post-submit verification: NEVER assume a fill from order_send alone.
        verified = self._verify_post_submit(
            bridge=bridge,
            order=order,
            comment=comment,
            broker_ticket=broker_ticket,
            classified=classified,
            reduce_only=effective_reduce_only,
        )
        self._submitted_by_idempotency[comment] = verified
        self._audit(
            "ORDER_POST_SUBMIT_VERIFIED",
            {
                "order_id": order.order_id,
                "status": verified.status,
                "broker_order_id": verified.broker_order_id,
                "reduce_only": effective_reduce_only,
                "fills": list(self._fills_by_order.get(order.order_id, [])),
            },
        )
        if verified.broker_order_id is not None and verified.broker_order_id.isdigit():
            self._order_broker_tickets[order.order_id] = int(verified.broker_order_id)
            origin = self._origin_by_comment.get(comment)
            if origin is not None and not effective_reduce_only:
                self._origin_by_ticket[int(verified.broker_order_id)] = origin
        self._order_symbols[order.order_id] = order.symbol
        return verified

    def modify_position_sl_tp(
        self,
        position_id: str,
        *,
        stop_price: float,
        target_price: float | None = None,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> Position:
        """Modify SL/TP on a hedging position ticket and verify via snapshot."""
        self._interlock.assert_live_allowed()
        bridge = self._require_bridge()
        self._assert_demo_account(bridge)

        if not math.isfinite(stop_price) or stop_price <= 0.0:
            msg = (
                f"modify_position_sl_tp requires a finite positive stop_price "
                f"(got {stop_price!r})."
            )
            raise BrokerError(msg)

        ticket = self._parse_ticket(position_id)
        existing = bridge.positions_get(ticket=ticket)
        if not existing:
            msg = f"Cannot modify SL/TP: hedging position ticket {ticket} not found."
            raise BrokerError(msg)

        pos_raw = existing[0]
        symbol = str(pos_raw.get("symbol", intent.symbol))
        tp_val = (
            target_price
            if target_price is not None
            else _as_float(pos_raw, "tp", default=0.0)
        )
        request: dict[str, object] = {
            "action": TRADE_ACTION_SLTP,
            "position": ticket,
            "symbol": symbol,
            "sl": float(stop_price),
            "tp": float(tp_val),
        }
        self._audit(
            "BROKER_CALL_BEFORE",
            {
                "method": "modify_position_sl_tp",
                "position_id": position_id,
                "intent_id": intent.intent_id,
                "decision_id": decision.decision_id,
                "position_before": pos_raw,
                "request": request,
            },
        )
        try:
            raw_res = bridge.modify_position_sl_tp(
                request, intent=intent, decision=decision
            )
        except BrokerError as exc:
            self._audit(
                "BROKER_CALL_ERROR",
                {
                    "method": "modify_position_sl_tp",
                    "position_id": position_id,
                    "error": str(exc),
                },
            )
            raise
        self._audit(
            "BROKER_CALL_AFTER",
            {
                "method": "modify_position_sl_tp",
                "position_id": position_id,
                "response": raw_res,
            },
        )
        retcode = _as_int(raw_res, "retcode", default=-1)
        classified = classify_retcode(retcode)
        if classified.category is not Mt5RetcodeCategory.FILLED:
            msg = (
                f"MT5 SL/TP modification rejected for ticket {ticket}: "
                f"retcode={retcode} ({classified.description})."
            )
            raise BrokerError(msg)

        # Post-modify verification via broker snapshot.
        after = bridge.positions_get(ticket=ticket)
        if not after:
            msg = (
                f"Post-modify verification failed: position ticket {ticket} "
                "disappeared after SL/TP update."
            )
            raise BrokerError(msg)
        confirmed = self._position_from_mt5(after[0])
        self._audit(
            "POSITION_MODIFY_CONFIRMED",
            {
                "position_id": position_id,
                "requested_stop": stop_price,
                "broker_stop_before": _as_float(pos_raw, "sl", default=0.0),
                "broker_stop_after": confirmed.stop_price,
                "broker_snapshot": after[0],
            },
        )
        if (
            abs(confirmed.stop_price - stop_price)
            > self._config.sl_confirm_tolerance_abs
        ):
            msg = (
                f"Post-modify verification failed for ticket {ticket}: "
                f"expected stop_price={stop_price}, broker reports "
                f"{confirmed.stop_price}."
            )
            raise BrokerError(msg)
        return confirmed

    def close_position(
        self,
        position_id: str,
        *,
        intent: OrderIntent,
        decision: RiskDecision,
        lots: float | None = None,
    ) -> Order:
        """Explicit reduce-only close (full or partial) of a hedging position ticket."""
        self._interlock.assert_live_allowed()
        bridge = self._require_bridge()
        self._assert_demo_account(bridge)

        if not intent.reduce_only:
            msg = (
                "close_position requires intent.reduce_only=True "
                "(explicit close-only invariant)."
            )
            raise BrokerError(msg)

        ticket = self._parse_ticket(position_id)
        existing = bridge.positions_get(ticket=ticket)
        if not existing:
            msg = f"Cannot close position: hedging ticket {ticket} not found."
            raise BrokerError(msg)

        pos = self._position_from_mt5(existing[0])
        expected_close_side = Side.SHORT if pos.side is Side.LONG else Side.LONG
        if intent.side is not expected_close_side:
            msg = (
                f"close_position side mismatch for ticket {ticket}: open position "
                f"is {pos.side.value}, close intent must be "
                f"{expected_close_side.value} (got {intent.side.value})."
            )
            raise BrokerError(msg)

        close_lots = pos.lots if lots is None else lots
        if close_lots <= 0.0 or close_lots > pos.lots + 1e-9:
            msg = (
                f"close_position lots={close_lots} out of bounds for ticket "
                f"{ticket} open lots={pos.lots}."
            )
            raise BrokerError(msg)

        now = self._clock().astimezone(UTC)
        close_order = Order(
            order_id=f"close-{intent.intent_id}",
            intent_id=intent.intent_id,
            risk_decision_id=decision.decision_id,
            symbol=pos.symbol,
            side=expected_close_side,
            order_type=OrderType.MARKET,
            lots=close_lots,
            status=OrderStatus.PENDING,
            created_at=now,
            stop_price=None,
            target_price=None,
            signal_id=intent.signal_id,
            portfolio_weight=intent.portfolio_weight,
            strategy_id=intent.strategy_id,
        )
        return self.submit_order(
            close_order,
            intent=intent,
            decision=decision,
            reduce_only=True,
            position_ticket=ticket,
        )

    def cancel_order(
        self,
        order_id: str,
        *,
        intent: OrderIntent | None = None,
        decision: RiskDecision | None = None,
    ) -> Order:
        """Cancel a pending MT5 order via `TRADE_ACTION_REMOVE` and verify removal."""
        self._interlock.assert_live_allowed()
        bridge = self._require_bridge()
        self._assert_demo_account(bridge)

        ticket = self._order_broker_tickets.get(order_id)
        if ticket is None:
            if order_id.isdigit():
                ticket = int(order_id)
            else:
                msg = f"Unknown broker ticket for order_id={order_id!r}."
                raise BrokerError(msg)

        comment = make_mt5_comment(order_id, prefix=self._config.comment_prefix)
        prior = self._submitted_by_idempotency.get(comment)
        symbol = (
            prior.symbol if prior is not None else self._order_symbols.get(order_id, "")
        )

        if intent is None or decision is None:
            staged = self._staged_auth.pop(
                prior.intent_id if prior is not None else order_id, None
            )
            if staged is None:
                msg = (
                    f"cancel_order requires a signed (intent, decision) for "
                    f"order_id={order_id!r}."
                )
                raise RiskVetoError(msg)
            intent, decision = staged.intent, staged.decision

        request: dict[str, object] = {
            "action": TRADE_ACTION_REMOVE,
            "order": ticket,
            "symbol": symbol or intent.symbol,
        }
        self._audit(
            "BROKER_CALL_BEFORE",
            {"method": "cancel_order", "order_id": order_id, "request": request},
        )
        raw_res = bridge.cancel_order(request, intent=intent, decision=decision)
        self._audit(
            "BROKER_CALL_AFTER",
            {"method": "cancel_order", "order_id": order_id, "response": raw_res},
        )
        retcode = _as_int(raw_res, "retcode", default=-1)
        classified = classify_retcode(retcode)
        if (
            classified.category
            not in (
                Mt5RetcodeCategory.FILLED,
                Mt5RetcodeCategory.PLACED,
            )
            and retcode != TRADE_RETCODE_CANCEL
        ):
            msg = (
                f"MT5 cancel_order failed for ticket {ticket}: "
                f"retcode={retcode} ({classified.description})."
            )
            raise BrokerError(msg)

        # Post-cancel verification: pending order must no longer be active.
        still_open = bridge.orders_get(ticket=ticket)
        if still_open:
            msg = (
                f"Post-cancel verification failed: pending order ticket {ticket} "
                "is still open on broker."
            )
            raise BrokerError(msg)

        now = self._clock().astimezone(UTC)
        if prior is not None:
            cancelled = replace(prior, status=OrderStatus.CANCELLED)
        else:
            cancelled = Order(
                order_id=order_id,
                intent_id=intent.intent_id,
                risk_decision_id=decision.decision_id,
                symbol=symbol or intent.symbol,
                side=intent.side,
                order_type=intent.order_type,
                lots=intent.lots,
                status=OrderStatus.CANCELLED,
                created_at=now,
                broker_order_id=str(ticket),
                strategy_id=intent.strategy_id,
            )
        self._submitted_by_idempotency[comment] = cancelled
        return cancelled

    def fetch_fills(self, order_id: str) -> Sequence[Fill]:
        """Return broker-verified fills recorded for `order_id`."""
        return tuple(self._fills_by_order.get(order_id, ()))

    def fetch_open_positions(self) -> Sequence[Position]:
        """Return all open hedging positions reported by the bridge (one per ticket)."""
        if self._bridge is None:
            return ()
        raw_positions = self._bridge.positions_get()
        return tuple(self._position_from_mt5(p) for p in raw_positions)

    def fetch_open_orders(self) -> Sequence[Order]:
        """Return all open pending orders reported by the bridge."""
        if self._bridge is None:
            return ()
        raw_orders = self._bridge.orders_get()
        return tuple(self._order_from_mt5(o) for o in raw_orders)

    def fetch_account_equity(self) -> float:
        """Return live broker equity from `account_info()`, or 0.0 if unavailable."""
        if self._bridge is None:
            return 0.0
        acct = self._bridge.account_info()
        if acct is None:
            return 0.0
        return _as_float(acct, "equity", default=0.0)

    def _build_order_request(
        self,
        *,
        bridge: Mt5WriteBridgeClient,
        order: Order,
        intent: OrderIntent,
        comment: str,
        reduce_only: bool,
        position_ticket: int | None,
    ) -> dict[str, object]:
        tick = bridge.symbol_info_tick(order.symbol)
        if order.order_type is OrderType.MARKET:
            if tick is None:
                msg = (
                    f"Cannot build market order for {order.symbol}: "
                    "symbol_info_tick() returned None."
                )
                raise BrokerError(msg)
            price = (
                _as_float(tick, "ask")
                if order.side is Side.LONG
                else _as_float(tick, "bid")
            )
            if price <= 0.0:
                msg = f"Invalid live quote price={price} for {order.symbol}."
                raise BrokerError(msg)
            action = TRADE_ACTION_DEAL
        else:
            price = intent.entry_price
            if price <= 0.0 or not math.isfinite(price):
                msg = (
                    f"Pending order {order.order_id!r} requires positive "
                    f"entry_price (got {price!r})."
                )
                raise BrokerError(msg)
            action = TRADE_ACTION_PENDING

        req: dict[str, object] = {
            "action": action,
            "symbol": order.symbol,
            "volume": float(order.lots),
            "type": _mt5_order_type(order.side, order.order_type),
            "price": float(price),
            "deviation": int(self._config.deviation_points),
            "magic": int(self._config.magic_number),
            "comment": comment,
            "type_time": ORDER_TIME_GTC,
            "type_filling": int(self._config.filling_type),
        }
        if not reduce_only:
            req["sl"] = float(order.stop_price or 0.0)
            if order.target_price is not None and order.target_price > 0.0:
                req["tp"] = float(order.target_price)
        elif position_ticket is not None:
            req["position"] = int(position_ticket)
        return req

    def _verify_post_submit(
        self,
        *,
        bridge: Mt5WriteBridgeClient,
        order: Order,
        comment: str,
        broker_ticket: int,
        classified: RetcodeClassification,
        reduce_only: bool,
    ) -> Order:
        now = self._clock().astimezone(UTC)
        date_from = int(
            (now - timedelta(seconds=self._config.history_lookback_seconds)).timestamp()
        )
        date_to = int((now + timedelta(seconds=60)).timestamp())

        # Pending order verification: must appear in orders_get.
        if order.order_type is not OrderType.MARKET:
            open_orders = bridge.orders_get(symbol=order.symbol)
            matched_order = next(
                (
                    o
                    for o in open_orders
                    if (broker_ticket > 0 and _as_int(o, "ticket") == broker_ticket)
                    or str(o.get("comment", "")) == comment
                ),
                None,
            )
            if matched_order is None:
                msg = (
                    f"Post-submit verification failed: pending order "
                    f"{order.order_id!r} (ticket={broker_ticket}) not found in "
                    "broker orders_get()."
                )
                raise BrokerError(msg)
            found_ticket = _as_int(matched_order, "ticket", default=broker_ticket)
            return replace(
                order,
                status=OrderStatus.SUBMITTED,
                broker_order_id=str(found_ticket),
            )

        # Market order verification: confirm via history_deals_get and positions_get.
        deals = bridge.history_deals_get(date_from, date_to)
        matched_deals = [
            d
            for d in deals
            if (broker_ticket > 0 and _as_int(d, "order") == broker_ticket)
            or str(d.get("comment", "")) == comment
        ]
        positions = bridge.positions_get(symbol=order.symbol)
        matched_pos = next(
            (
                p
                for p in positions
                if (broker_ticket > 0 and _as_int(p, "ticket") == broker_ticket)
                or str(p.get("comment", "")) == comment
            ),
            None,
        )

        if not matched_deals and matched_pos is None:
            msg = (
                f"Post-submit verification failed: market order {order.order_id!r} "
                f"(ticket={broker_ticket}) returned retcode={classified.retcode} "
                "but no deal or position was confirmed on broker."
            )
            raise BrokerError(msg)

        recorded_fills: list[Fill] = []
        filled_lots = 0.0
        for deal in matched_deals:
            vol = _as_float(deal, "volume")
            if vol <= 0.0:
                continue
            filled_lots += vol
            deal_ticket = _as_int(deal, "ticket")
            deal_time = _as_int(deal, "time", default=int(now.timestamp()))
            fill_ts = datetime.fromtimestamp(deal_time, tz=UTC)
            recorded_fills.append(
                Fill(
                    fill_id=f"mt5-deal-{deal_ticket}"
                    if deal_ticket
                    else f"mt5-fill-{order.order_id}",
                    order_id=order.order_id,
                    symbol=order.symbol,
                    side=order.side,
                    lots=vol,
                    fill_price=_as_float(deal, "price"),
                    commission_usd=abs(_as_float(deal, "commission")),
                    slippage_usd=0.0,
                    filled_at=fill_ts,
                    signal_id=order.signal_id,
                    intent_id=order.intent_id,
                    risk_decision_id=order.risk_decision_id,
                    portfolio_weight=order.portfolio_weight,
                )
            )

        # Fallback if position is confirmed open before deal history refreshes.
        if not recorded_fills and matched_pos is not None:
            vol = _as_float(matched_pos, "volume")
            filled_lots = vol
            pos_ticket = _as_int(matched_pos, "ticket", default=broker_ticket)
            recorded_fills.append(
                Fill(
                    fill_id=f"mt5-pos-{pos_ticket}",
                    order_id=order.order_id,
                    symbol=order.symbol,
                    side=order.side,
                    lots=vol,
                    fill_price=_as_float(matched_pos, "price_open"),
                    commission_usd=0.0,
                    slippage_usd=0.0,
                    filled_at=now,
                    signal_id=order.signal_id,
                    intent_id=order.intent_id,
                    risk_decision_id=order.risk_decision_id,
                    portfolio_weight=order.portfolio_weight,
                )
            )

        self._fills_by_order[order.order_id] = recorded_fills

        # Detect sl=0 after fill on an entry position (log loudly; never mask).
        if not reduce_only and matched_pos is not None:
            broker_sl = _as_float(matched_pos, "sl", default=0.0)
            if broker_sl <= 0.0:
                _LOGGER.critical(
                    "UNPROTECTED FILL DETECTED: broker position has sl=0 after fill",
                    extra={
                        "order_id": order.order_id,
                        "position_ticket": _as_int(matched_pos, "ticket"),
                        "symbol": order.symbol,
                        "expected_sl": order.stop_price,
                    },
                )

        if (
            classified.category is Mt5RetcodeCategory.PARTIAL
            or filled_lots + 1e-9 < order.lots
        ):
            final_status = OrderStatus.PARTIALLY_FILLED
        else:
            final_status = OrderStatus.FILLED

        confirmed_ticket = (
            _as_int(matched_pos, "ticket", default=broker_ticket)
            if matched_pos is not None
            else broker_ticket
        )
        return replace(
            order,
            status=final_status,
            broker_order_id=str(confirmed_ticket) if confirmed_ticket > 0 else None,
        )

    def _try_reconcile_after_error(
        self,
        bridge: Mt5WriteBridgeClient,
        order: Order,
        comment: str,
    ) -> Order | None:
        try:
            return self._reconcile_by_comment(bridge, order, comment)
        except BrokerError:
            return None

    def _reconcile_by_comment(
        self,
        bridge: Mt5WriteBridgeClient,
        order: Order,
        comment: str,
    ) -> Order | None:
        now = self._clock().astimezone(UTC)
        date_from = int(
            (now - timedelta(seconds=self._config.history_lookback_seconds)).timestamp()
        )
        date_to = int((now + timedelta(seconds=60)).timestamp())

        open_orders = bridge.orders_get(symbol=order.symbol)
        for o in open_orders:
            if str(o.get("comment", "")) == comment:
                ticket = _as_int(o, "ticket")
                return replace(
                    order,
                    status=OrderStatus.SUBMITTED,
                    broker_order_id=str(ticket) if ticket > 0 else None,
                )

        positions = bridge.positions_get(symbol=order.symbol)
        deals = bridge.history_deals_get(date_from, date_to)
        matched_pos = next(
            (p for p in positions if str(p.get("comment", "")) == comment), None
        )
        matched_deals = [d for d in deals if str(d.get("comment", "")) == comment]
        if matched_pos is None and not matched_deals:
            return None

        ticket = (
            _as_int(matched_pos, "ticket")
            if matched_pos is not None
            else _as_int(matched_deals[0], "order")
        )
        return self._verify_post_submit(
            bridge=bridge,
            order=order,
            comment=comment,
            broker_ticket=ticket,
            classified=classify_retcode(TRADE_RETCODE_DONE),
            reduce_only=False,
        )

    def _position_from_mt5(self, raw: Mapping[str, object]) -> Position:
        """Convert one MT5 hedging position record into `apex.domain.Position`."""
        ticket = _as_int(raw, "ticket")
        pos_type = _as_int(raw, "type", default=_POSITION_TYPE_BUY)
        side = Side.LONG if pos_type == _POSITION_TYPE_BUY else Side.SHORT
        opened_ts = _as_int(raw, "time", default=int(self._clock().timestamp()))
        tp_raw = _as_float(raw, "tp", default=0.0)
        return Position(
            position_id=str(ticket),
            strategy_id=self._origin_strategy(
                ticket, str(raw.get("comment", "")), _as_int(raw, "magic")
            ),
            symbol=str(raw.get("symbol", "")),
            side=side,
            lots=_as_float(raw, "volume"),
            entry_price=_as_float(raw, "price_open"),
            opened_at=datetime.fromtimestamp(opened_ts, tz=UTC),
            stop_price=_as_float(raw, "sl", default=0.0),
            target_price=tp_raw if tp_raw > 0.0 else None,
            unrealized_pnl_usd=_as_float(raw, "profit", default=0.0),
            accumulated_swap_usd=_as_float(raw, "swap", default=0.0),
        )

    def _audit(self, event_type: str, payload: Mapping[str, object]) -> None:
        """Append a broker-call event to the durable audit log, if configured."""
        if self._audit_log is not None:
            self._audit_log.append(event_type, payload, source="mt5_demo_adapter")

    def _persisted_origins(self) -> dict[str, OriginRecord]:
        """Return entry origins from the durable order audit log, cached by file."""
        if self._audit_log is None:
            return {}
        from apex.execution.order_audit import reconstruct_origins

        path = self._audit_log.path
        try:
            st = path.stat()
            key = (st.st_mtime_ns, st.st_size)
            cached = self._audit_origin_cache
            if cached is not None and cached[0] == key:
                return cached[1]
            origins = reconstruct_origins(self._audit_log.read())
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            msg = f"Cannot read order audit log to resolve position ownership: {exc}"
            raise BrokerError(msg) from exc
        self._audit_origin_cache = (key, origins)
        return origins

    def _origin_strategy(self, ticket: int, comment: str, magic: int = 0) -> str:
        """Map a broker position back to the strategy that opened it.

        MT5 stores the idempotency comment (apex:<client order id>) on the
        position, not the strategy id. Resolve it through the in-memory registry
        recorded at submission, then through the durable order audit log so a
        fresh process recovers the same strategy. Manual positions have no APEX
        comment and remain foreign.
        """
        origin = self._origin_by_ticket.get(ticket) or self._origin_by_comment.get(
            comment
        )
        if origin is not None and origin[2]:
            return origin[2]
        prefix = self._config.comment_prefix
        found = None
        if prefix and comment.startswith(prefix):
            persisted = self._persisted_origins()
            found = persisted.get(comment) or persisted.get(f"ticket:{ticket}")
        elif not comment and magic == self._config.magic_number:
            found = self._persisted_origins().get(f"ticket:{ticket}")
        if found is not None and found.strategy_id:
            return found.strategy_id
        return comment

    def origin_for_position(self, ticket: int) -> tuple[str, str, str] | None:
        """Return ``(client_order_id, intent_id, strategy_id)`` for a ticket."""
        return self._origin_by_ticket.get(ticket)

    def _order_from_mt5(self, raw: Mapping[str, object]) -> Order:
        """Convert a pending MT5 order record into an `apex.domain.Order`."""
        ticket = _as_int(raw, "ticket")
        mt5_type = _as_int(raw, "type", default=ORDER_TYPE_BUY_LIMIT)
        side = (
            Side.LONG
            if mt5_type in (ORDER_TYPE_BUY, ORDER_TYPE_BUY_LIMIT, ORDER_TYPE_BUY_STOP)
            else Side.SHORT
        )
        if mt5_type in (ORDER_TYPE_BUY_LIMIT, ORDER_TYPE_SELL_LIMIT):
            order_type = OrderType.LIMIT
        elif mt5_type in (ORDER_TYPE_BUY_STOP, ORDER_TYPE_SELL_STOP):
            order_type = OrderType.STOP
        else:
            order_type = OrderType.MARKET
        setup_ts = _as_int(raw, "time_setup", default=int(self._clock().timestamp()))
        sl_raw = _as_float(raw, "sl", default=0.0)
        tp_raw = _as_float(raw, "tp", default=0.0)
        return Order(
            order_id=str(raw.get("comment", "")) or str(ticket),
            intent_id="",
            risk_decision_id="",
            symbol=str(raw.get("symbol", "")),
            side=side,
            order_type=order_type,
            lots=_as_float(
                raw, "volume_current", default=_as_float(raw, "volume_initial")
            ),
            status=OrderStatus.SUBMITTED,
            created_at=datetime.fromtimestamp(setup_ts, tz=UTC),
            broker_order_id=str(ticket),
            stop_price=sl_raw if sl_raw > 0.0 else None,
            target_price=tp_raw if tp_raw > 0.0 else None,
        )

    @staticmethod
    def _parse_ticket(position_id: str) -> int:
        try:
            ticket = int(position_id)
        except ValueError as exc:
            msg = f"Invalid MT5 hedging ticket position_id={position_id!r}."
            raise BrokerError(msg) from exc
        if ticket <= 0:
            msg = f"MT5 hedging ticket must be positive (got {ticket})."
            raise BrokerError(msg)
        return ticket

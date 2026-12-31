"""Unit, integration, and failure-mode tests for the MT5 DEMO order path.

All tests run strictly against a local fake MT5 backend and never touch the
real MT5 terminal or the read-only data bridge on 127.0.0.1:18812.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.config import ExecutionSafetyConfig
from apex.domain import (
    BrokerError,
    ExecutionInterlockError,
    Order,
    OrderIntent,
    OrderStatus,
    OrderType,
    RiskDecision,
    RiskVerdict,
    RiskVetoError,
    Side,
)
from apex.execution import (
    ACCOUNT_TRADE_MODE_CONTEST,
    ACCOUNT_TRADE_MODE_DEMO,
    ACCOUNT_TRADE_MODE_REAL,
    READ_ONLY_BRIDGE_PORT,
    DefaultOrderManagementSystem,
    ExecutionInterlock,
    InProcessMt5WriteBridgeClient,
    Mt5DemoAdapterConfig,
    Mt5DemoBrokerAdapter,
    Mt5DemoWriteBridgeClient,
    Mt5DemoWriteBridgeServer,
    Mt5DemoWriteBridgeService,
    Mt5RetcodeCategory,
    Mt5WriteBridgeConfig,
    Mt5WriteBridgeGuardError,
    RiskDecisionVerifier,
    classify_retcode,
    make_mt5_comment,
    sign_risk_decision,
)
from apex.execution.mt5_demo_adapter import (
    TRADE_RETCODE_AUTOTRADING_DISABLED_BY_CLIENT,
    TRADE_RETCODE_DONE,
    TRADE_RETCODE_DONE_PARTIAL,
    TRADE_RETCODE_INVALID_STOPS,
    TRADE_RETCODE_NO_MONEY,
    TRADE_RETCODE_PLACED,
    TRADE_RETCODE_REJECT,
    TRADE_RETCODE_REQUOTE,
    TRADE_RETCODE_TIMEOUT,
)
from apex.execution.mt5_write_bridge import (
    ORDER_TYPE_BUY,
    ORDER_TYPE_BUY_LIMIT,
    ORDER_TYPE_BUY_STOP,
    TRADE_ACTION_DEAL,
    TRADE_ACTION_PENDING,
    TRADE_ACTION_REMOVE,
    TRADE_ACTION_SLTP,
)
from apex.reconciliation import DefaultReconciler
from apex.risk import FileKillSwitch
from apex.runtime import DemoExecutionCoordinator
from apex.trade_management import (
    BrokerSpecView,
    EmergencyAction,
    EmergencyConfig,
    EmergencyProtectionController,
    ManagedPosition,
    PositionMgmtState,
    ProtectionStatus,
    ProtectionVerifierAdapter,
)

DEMO_LOGIN = 436921728
SIGNING_KEY = b"test-demo-signing-key-32bytes-ok"
NOW = datetime(2026, 12, 31, 9, 0, tzinfo=UTC)


class _FakeMt5Backend:
    """In-memory fake MetaTrader5 module supporting hedging mode and fault injection."""

    def __init__(
        self,
        *,
        login: int = DEMO_LOGIN,
        trade_mode: int = ACCOUNT_TRADE_MODE_DEMO,
        equity: float = 54.31,
        connected: bool = True,
    ) -> None:
        self.login = login
        self.trade_mode = trade_mode
        self.equity = equity
        self.connected = connected
        self.positions: dict[int, dict[str, object]] = {}
        self.orders: dict[int, dict[str, object]] = {}
        self.deals: list[dict[str, object]] = []
        self.history_orders: list[dict[str, object]] = []
        self.ticks: dict[str, dict[str, float]] = {
            "BTCUSD": {"bid": 90000.0, "ask": 90004.5},
            "AUDUSD": {"bid": 0.65150, "ask": 0.65159},
            "USDJPY": {"bid": 157.100, "ask": 157.137},
        }
        self._next_ticket = 10001
        self._next_deal = 50001
        self.send_calls: list[dict[str, object]] = []
        self.check_calls: list[dict[str, object]] = []

        # Fault-injection hooks
        self.force_retcode: int | None = None
        self.partial_fill_ratio: float | None = None
        self.drop_sl_on_fill: bool = False
        self.ignore_sltp_update: bool = False
        self.raise_on_send: Exception | None = None
        self.fill_before_raise: bool = False
        self.return_none_on_send: bool = False
        self.skip_broker_record: bool = False
        self._last_error: tuple[int, str] = (1, "Success")

    def account_info(self) -> dict[str, object] | None:
        if not self.connected:
            return None
        return {
            "login": self.login,
            "trade_mode": self.trade_mode,
            "equity": self.equity,
            "balance": self.equity,
            "server": "Exness-MT5Trial9",
        }

    def terminal_info(self) -> dict[str, object] | None:
        if not self.connected:
            return None
        return {"connected": True, "trade_allowed": True}

    def symbol_info(self, symbol: str) -> dict[str, object] | None:
        if symbol not in self.ticks:
            return None
        return {"name": symbol, "volume_min": 0.01, "volume_step": 0.01}

    def symbol_info_tick(self, symbol: str) -> dict[str, float] | None:
        if not self.connected:
            return None
        return self.ticks.get(symbol)

    def positions_get(
        self,
        *,
        symbol: str | None = None,
        ticket: int | None = None,
    ) -> Sequence[dict[str, object]]:
        if not self.connected:
            return []
        res = list(self.positions.values())
        if symbol is not None:
            res = [p for p in res if p["symbol"] == symbol]
        if ticket is not None:
            res = [p for p in res if int(str(p["ticket"])) == ticket]
        return res

    def orders_get(
        self,
        *,
        symbol: str | None = None,
        ticket: int | None = None,
    ) -> Sequence[dict[str, object]]:
        if not self.connected:
            return []
        res = list(self.orders.values())
        if symbol is not None:
            res = [o for o in res if o["symbol"] == symbol]
        if ticket is not None:
            res = [o for o in res if int(str(o["ticket"])) == ticket]
        return res

    def history_deals_get(
        self,
        date_from: int,
        date_to: int,
    ) -> Sequence[dict[str, object]]:
        _ = (date_from, date_to)
        if not self.connected:
            return []
        return list(self.deals)

    def history_orders_get(
        self,
        date_from: int,
        date_to: int,
    ) -> Sequence[dict[str, object]]:
        _ = (date_from, date_to)
        if not self.connected:
            return []
        return list(self.history_orders)

    def last_error(self) -> tuple[int, str]:
        return self._last_error

    def order_check(self, request: Mapping[str, object]) -> dict[str, object]:
        self.check_calls.append(dict(request))
        return {"retcode": 0, "balance": self.equity, "margin_free": self.equity}

    def order_send(self, request: Mapping[str, object]) -> dict[str, object] | None:
        req = dict(request)
        self.send_calls.append(req)

        if self.return_none_on_send:
            self._last_error = (-10004, "No connection")
            return None

        if self.raise_on_send is not None:
            if self.fill_before_raise:
                self._apply_market_deal(req)
            err = self.raise_on_send
            self.raise_on_send = None
            raise err

        if self.force_retcode is not None:
            rc = self.force_retcode
            return {"retcode": rc, "order": 0, "comment": "forced"}

        action = int(str(req.get("action", 0)))
        if action == TRADE_ACTION_DEAL:
            return self._apply_market_deal(req)
        if action == TRADE_ACTION_PENDING:
            return self._apply_pending_order(req)
        if action == TRADE_ACTION_SLTP:
            return self._apply_sltp(req)
        if action == TRADE_ACTION_REMOVE:
            return self._apply_remove(req)
        return {"retcode": TRADE_RETCODE_REJECT, "order": 0}

    def _apply_market_deal(self, req: dict[str, object]) -> dict[str, object]:
        ticket = self._next_ticket
        self._next_ticket += 1
        deal_id = self._next_deal
        self._next_deal += 1

        req_vol = float(str(req["volume"]))
        filled_vol = (
            round(req_vol * self.partial_fill_ratio, 4)
            if self.partial_fill_ratio is not None
            else req_vol
        )
        retcode = (
            TRADE_RETCODE_DONE_PARTIAL
            if self.partial_fill_ratio is not None and filled_vol < req_vol
            else TRADE_RETCODE_DONE
        )

        if self.skip_broker_record:
            return {"retcode": retcode, "order": ticket, "volume": filled_vol}

        target_pos = req.get("position")
        symbol = str(req["symbol"])
        price = float(str(req["price"]))
        comment = str(req.get("comment", ""))

        if target_pos is not None:
            pos_ticket = int(str(target_pos))
            existing = self.positions.get(pos_ticket)
            if existing is None:
                return {"retcode": TRADE_RETCODE_REJECT, "order": 0}
            rem = round(float(str(existing["volume"])) - filled_vol, 8)
            if rem <= 1e-8:
                del self.positions[pos_ticket]
            else:
                existing["volume"] = rem
            self.deals.append(
                {
                    "ticket": deal_id,
                    "order": ticket,
                    "position_id": pos_ticket,
                    "symbol": symbol,
                    "volume": filled_vol,
                    "price": price,
                    "commission": -0.01,
                    "time": int(NOW.timestamp()),
                    "comment": comment,
                }
            )
            return {"retcode": retcode, "order": ticket, "volume": filled_vol}

        mt5_type = int(str(req["type"]))
        pos_type = 0 if mt5_type == ORDER_TYPE_BUY else 1
        sl_val = 0.0 if self.drop_sl_on_fill else float(str(req.get("sl", 0.0)))
        tp_val = float(str(req.get("tp", 0.0)))
        self.positions[ticket] = {
            "ticket": ticket,
            "symbol": symbol,
            "type": pos_type,
            "volume": filled_vol,
            "price_open": price,
            "sl": sl_val,
            "tp": tp_val,
            "profit": 0.0,
            "swap": 0.0,
            "time": int(NOW.timestamp()),
            "comment": comment,
        }
        self.deals.append(
            {
                "ticket": deal_id,
                "order": ticket,
                "position_id": ticket,
                "symbol": symbol,
                "volume": filled_vol,
                "price": price,
                "commission": -0.01,
                "time": int(NOW.timestamp()),
                "comment": comment,
            }
        )
        return {"retcode": retcode, "order": ticket, "volume": filled_vol}

    def _apply_pending_order(self, req: dict[str, object]) -> dict[str, object]:
        ticket = self._next_ticket
        self._next_ticket += 1
        self.orders[ticket] = {
            "ticket": ticket,
            "symbol": str(req["symbol"]),
            "type": int(str(req["type"])),
            "volume_initial": float(str(req["volume"])),
            "volume_current": float(str(req["volume"])),
            "price_open": float(str(req["price"])),
            "sl": float(str(req.get("sl", 0.0))),
            "tp": float(str(req.get("tp", 0.0))),
            "time_setup": int(NOW.timestamp()),
            "comment": str(req.get("comment", "")),
        }
        return {"retcode": TRADE_RETCODE_PLACED, "order": ticket}

    def _apply_sltp(self, req: dict[str, object]) -> dict[str, object]:
        ticket = int(str(req["position"]))
        pos = self.positions.get(ticket)
        if pos is None:
            return {"retcode": TRADE_RETCODE_REJECT, "order": 0}
        if not self.ignore_sltp_update:
            pos["sl"] = float(str(req["sl"]))
            pos["tp"] = float(str(req.get("tp", 0.0)))
        return {"retcode": TRADE_RETCODE_DONE, "order": ticket}

    def _apply_remove(self, req: dict[str, object]) -> dict[str, object]:
        ticket = int(str(req["order"]))
        if ticket not in self.orders:
            return {"retcode": TRADE_RETCODE_REJECT, "order": 0}
        removed = self.orders.pop(ticket)
        self.history_orders.append(removed)
        return {"retcode": TRADE_RETCODE_DONE, "order": ticket}


def _make_intent(
    *,
    intent_id: str = "int-1",
    symbol: str = "BTCUSD",
    side: Side = Side.LONG,
    order_type: OrderType = OrderType.MARKET,
    lots: float = 0.01,
    entry_price: float = 90004.5,
    stop_price: float = 89964.5,
    target_price: float | None = 90104.5,
    reduce_only: bool = False,
) -> OrderIntent:
    return OrderIntent(
        intent_id=intent_id,
        strategy_id="demo-micro-test",
        symbol=symbol,
        side=side,
        order_type=order_type,
        lots=lots,
        entry_price=entry_price,
        stop_price=stop_price,
        target_price=target_price,
        risk_usd=0.40,
        created_at=NOW,
        reduce_only=reduce_only,
    )


def _sign(
    intent: OrderIntent,
    *,
    decided_at: datetime = NOW,
    key: bytes = SIGNING_KEY,
    verdict: RiskVerdict = RiskVerdict.APPROVED,
    approved_lots: float | None = None,
) -> RiskDecision:
    raw = RiskDecision(
        decision_id=f"dec-{intent.intent_id}",
        intent_id=intent.intent_id,
        verdict=verdict,
        decided_at=decided_at,
        approved_lots=intent.lots if approved_lots is None else approved_lots,
    )
    return sign_risk_decision(intent, raw, key)


def _make_order(
    intent: OrderIntent,
    decision: RiskDecision,
    *,
    order_id: str = "ord-1",
    stop_price: float | None = 89964.5,
) -> Order:
    return Order(
        order_id=order_id,
        intent_id=intent.intent_id,
        risk_decision_id=decision.decision_id,
        symbol=intent.symbol,
        side=intent.side,
        order_type=intent.order_type,
        lots=decision.approved_lots,
        status=OrderStatus.PENDING,
        created_at=NOW,
        stop_price=stop_price,
        target_price=intent.target_price,
        strategy_id=intent.strategy_id,
    )


def _build_stack(
    backend: _FakeMt5Backend,
    *,
    env_enabled: str = "1",
    live_interlock_enabled: bool = True,
    allowed_logins: frozenset[int] = frozenset({DEMO_LOGIN}),
    now_fn: datetime = NOW,
) -> tuple[Mt5DemoBrokerAdapter, Mt5DemoWriteBridgeService, RiskDecisionVerifier]:
    verifier = RiskDecisionVerifier(SIGNING_KEY, max_decision_age_seconds=300.0)
    bridge_cfg = Mt5WriteBridgeConfig(allowed_logins=allowed_logins)
    env = {"APEX_DEMO_ORDERS_ENABLED": env_enabled}
    service = Mt5DemoWriteBridgeService(
        backend,
        bridge_cfg,
        verifier,
        env_getter=env.get,
        clock=lambda: now_fn,
    )
    client = InProcessMt5WriteBridgeClient(service)
    interlock = ExecutionInterlock(
        ExecutionSafetyConfig(
            live_broker_enabled=live_interlock_enabled,
            owner_authorization_ref="OWNER-TEST-DEMO" if live_interlock_enabled else "",
        ),
        has_non_readonly_credentials=live_interlock_enabled,
    )
    adapter = Mt5DemoBrokerAdapter(
        interlock,
        bridge=client,
        config=Mt5DemoAdapterConfig(allowed_logins=allowed_logins),
        clock=lambda: now_fn,
    )
    return adapter, service, verifier


@pytest.mark.failure
def test_demo_adapter_is_hard_disabled_by_default() -> None:
    adapter = Mt5DemoBrokerAdapter()
    intent = _make_intent()
    decision = _sign(intent)
    order = _make_order(intent, decision)

    with pytest.raises(ExecutionInterlockError, match="hard-disabled"):
        adapter.submit_order(order, intent=intent, decision=decision)
    with pytest.raises(ExecutionInterlockError, match="hard-disabled"):
        adapter.check_order(order, intent=intent, decision=decision)
    with pytest.raises(ExecutionInterlockError, match="hard-disabled"):
        adapter.modify_position_sl_tp(
            "10001", stop_price=89970.0, intent=intent, decision=decision
        )
    with pytest.raises(ExecutionInterlockError, match="hard-disabled"):
        adapter.close_position("10001", intent=intent, decision=decision)
    with pytest.raises(ExecutionInterlockError, match="hard-disabled"):
        adapter.cancel_order("ord-1", intent=intent, decision=decision)


@pytest.mark.failure
def test_write_bridge_refuses_read_only_port_and_unknown_methods() -> None:
    with pytest.raises(ValueError, match="18812"):
        Mt5WriteBridgeConfig(port=READ_ONLY_BRIDGE_PORT)
    with pytest.raises(ValueError, match="18812"):
        Mt5DemoWriteBridgeClient(port=READ_ONLY_BRIDGE_PORT)

    backend = _FakeMt5Backend()
    _, service, _ = _build_stack(backend)
    resp = service.dispatch_request({"method": "eval_arbitrary", "params": {}})
    assert resp["ok"] is False
    assert resp["error_type"] == "Mt5WriteBridgeGuardError"


@pytest.mark.failure
def test_write_bridge_enforces_all_four_guards() -> None:
    intent = _make_intent()
    decision = _sign(intent)
    order = _make_order(intent, decision)

    # 1. Missing env flag APEX_DEMO_ORDERS_ENABLED=1
    backend1 = _FakeMt5Backend()
    adapter1, _, _ = _build_stack(backend1, env_enabled="0")
    with pytest.raises(Mt5WriteBridgeGuardError, match="APEX_DEMO_ORDERS_ENABLED"):
        adapter1.submit_order(order, intent=intent, decision=decision)
    assert backend1.send_calls == []

    # 2. Live / REAL trade_mode refused
    backend2 = _FakeMt5Backend(trade_mode=ACCOUNT_TRADE_MODE_REAL)
    adapter2, _, _ = _build_stack(backend2)
    with pytest.raises(Mt5WriteBridgeGuardError, match="DEMO"):
        adapter2.submit_order(order, intent=intent, decision=decision)
    assert backend2.send_calls == []

    # 2b. CONTEST trade_mode refused
    backend2b = _FakeMt5Backend(trade_mode=ACCOUNT_TRADE_MODE_CONTEST)
    adapter2b, _, _ = _build_stack(backend2b)
    with pytest.raises(Mt5WriteBridgeGuardError, match="DEMO"):
        adapter2b.submit_order(order, intent=intent, decision=decision)
    assert backend2b.send_calls == []

    # 3. Wrong login not in allow-list refused
    backend3 = _FakeMt5Backend(login=999999999)
    adapter3, _, _ = _build_stack(backend3, allowed_logins=frozenset({DEMO_LOGIN}))
    with pytest.raises(Mt5WriteBridgeGuardError, match="allowed_logins"):
        adapter3.submit_order(order, intent=intent, decision=decision)
    assert backend3.send_calls == []

    # 4a. Tampered / wrong-key HMAC signature refused
    backend4 = _FakeMt5Backend()
    adapter4, _, _ = _build_stack(backend4)
    bad_decision = _sign(intent, key=b"wrong-key")
    with pytest.raises(RiskVetoError, match="HMAC"):
        adapter4.submit_order(order, intent=intent, decision=bad_decision)
    assert backend4.send_calls == []

    # 4b. Expired risk decision refused
    expired_decision = _sign(intent, decided_at=NOW - timedelta(seconds=600))
    with pytest.raises(RiskVetoError, match="stale"):
        adapter4.submit_order(order, intent=intent, decision=expired_decision)
    assert backend4.send_calls == []


@pytest.mark.integration
def test_tcp_write_bridge_server_and_client_roundtrip() -> None:
    backend = _FakeMt5Backend()
    verifier = RiskDecisionVerifier(SIGNING_KEY, max_decision_age_seconds=300.0)
    cfg = Mt5WriteBridgeConfig(port=18899, allowed_logins=frozenset({DEMO_LOGIN}))
    env = {"APEX_DEMO_ORDERS_ENABLED": "1"}
    service = Mt5DemoWriteBridgeService(
        backend, cfg, verifier, env_getter=env.get, clock=lambda: NOW
    )
    server = Mt5DemoWriteBridgeServer(service)
    server.start_in_background()
    try:
        host, port = server.server_address
        client = Mt5DemoWriteBridgeClient(host=host, port=port, timeout_seconds=5.0)
        assert client.ping() == "apex-mt5-demo-write-bridge"

        interlock = ExecutionInterlock(
            ExecutionSafetyConfig(
                live_broker_enabled=True, owner_authorization_ref="OWNER-TCP-TEST"
            ),
            has_non_readonly_credentials=True,
        )
        adapter = Mt5DemoBrokerAdapter(
            interlock,
            bridge=client,
            config=Mt5DemoAdapterConfig(allowed_logins=frozenset({DEMO_LOGIN})),
            clock=lambda: NOW,
        )
        intent = _make_intent(intent_id="tcp-1")
        decision = _sign(intent)
        order = _make_order(intent, decision, order_id="ord-tcp-1")

        chk = adapter.check_order(order, intent=intent, decision=decision)
        assert chk["retcode"] == 0

        res = adapter.submit_order(order, intent=intent, decision=decision)
        assert res.status is OrderStatus.FILLED
        assert res.broker_order_id == "10001"
        assert len(adapter.fetch_fills("ord-tcp-1")) == 1
        assert len(adapter.fetch_open_positions()) == 1
    finally:
        server.shutdown()


@pytest.mark.unit
def test_market_pending_modify_cancel_and_hedging_mode() -> None:
    backend = _FakeMt5Backend()
    adapter, _, _ = _build_stack(backend)

    # Hedging mode: open TWO separate LONG positions on BTCUSD simultaneously.
    i1 = _make_intent(intent_id="hedge-1", stop_price=89960.0)
    d1 = _sign(i1)
    o1 = adapter.submit_order(
        _make_order(i1, d1, order_id="ord-h1", stop_price=89960.0),
        intent=i1,
        decision=d1,
    )
    i2 = _make_intent(intent_id="hedge-2", stop_price=89950.0)
    d2 = _sign(i2)
    o2 = adapter.submit_order(
        _make_order(i2, d2, order_id="ord-h2", stop_price=89950.0),
        intent=i2,
        decision=d2,
    )

    positions = adapter.fetch_open_positions()
    assert len(positions) == 2
    assert {p.position_id for p in positions} == {
        o1.broker_order_id,
        o2.broker_order_id,
    }

    # Modify SL/TP on ticket 1 only; ticket 2 remains unchanged.
    assert o1.broker_order_id is not None
    assert o2.broker_order_id is not None
    mod_intent = _make_intent(intent_id="mod-h1", stop_price=89980.0)
    mod_dec = _sign(mod_intent)
    modified = adapter.modify_position_sl_tp(
        o1.broker_order_id,
        stop_price=89980.0,
        target_price=90150.0,
        intent=mod_intent,
        decision=mod_dec,
    )
    assert modified.stop_price == pytest.approx(89980.0)
    pos_map = {p.position_id: p for p in adapter.fetch_open_positions()}
    assert pos_map[o2.broker_order_id].stop_price == pytest.approx(89950.0)

    # Explicit reduce-only close of ticket 1 leaves ticket 2 open.
    close_bad = _make_intent(intent_id="close-bad", side=Side.SHORT, reduce_only=False)
    with pytest.raises(BrokerError, match="reduce_only=True"):
        adapter.close_position(
            o1.broker_order_id, intent=close_bad, decision=_sign(close_bad)
        )

    close_i1 = _make_intent(intent_id="close-h1", side=Side.SHORT, reduce_only=True)
    closed = adapter.close_position(
        o1.broker_order_id, intent=close_i1, decision=_sign(close_i1)
    )
    assert closed.status is OrderStatus.FILLED
    remaining = adapter.fetch_open_positions()
    assert len(remaining) == 1
    assert remaining[0].position_id == o2.broker_order_id

    # Pending LIMIT order + cancel + post-cancel verification.
    pend_i = _make_intent(
        intent_id="pend-1",
        order_type=OrderType.LIMIT,
        entry_price=89500.0,
        stop_price=89450.0,
    )
    pend_d = _sign(pend_i)
    pend_o = adapter.submit_order(
        _make_order(pend_i, pend_d, order_id="ord-p1", stop_price=89450.0),
        intent=pend_i,
        decision=pend_d,
    )
    assert pend_o.status is OrderStatus.SUBMITTED
    assert len(adapter.fetch_open_orders()) == 1

    cancelled = adapter.cancel_order("ord-p1", intent=pend_i, decision=pend_d)
    assert cancelled.status is OrderStatus.CANCELLED
    assert adapter.fetch_open_orders() == ()

    # Pending STOP order verification.
    stop_i = _make_intent(
        intent_id="stop-1",
        order_type=OrderType.STOP,
        entry_price=90500.0,
        stop_price=90450.0,
    )
    stop_d = _sign(stop_i)
    stop_o = adapter.submit_order(
        _make_order(stop_i, stop_d, order_id="ord-s1", stop_price=90450.0),
        intent=stop_i,
        decision=stop_d,
    )
    assert stop_o.status is OrderStatus.SUBMITTED
    assert backend.send_calls[-1]["action"] == TRADE_ACTION_PENDING
    assert backend.send_calls[-1]["type"] in (ORDER_TYPE_BUY_LIMIT, ORDER_TYPE_BUY_STOP)


@pytest.mark.failure
def test_failure_modes_reject_requote_timeout_dup_sl_partial_disconnect() -> None:
    # 1. Missing SL rejected before touching bridge.
    backend = _FakeMt5Backend()
    adapter, _, _ = _build_stack(backend)
    i_nosl = _make_intent(intent_id="nosl-1")
    d_nosl = _sign(i_nosl)
    with pytest.raises(BrokerError, match="Mandatory stop_price"):
        adapter.submit_order(
            _make_order(i_nosl, d_nosl, order_id="ord-nosl", stop_price=None),
            intent=i_nosl,
            decision=d_nosl,
        )
    with pytest.raises(BrokerError, match="Mandatory stop_price"):
        adapter.submit_order(
            _make_order(i_nosl, d_nosl, order_id="ord-nosl0", stop_price=0.0),
            intent=i_nosl,
            decision=d_nosl,
        )
    assert backend.send_calls == []

    # 2. Rejections & requotes mapped cleanly.
    for code, expected_cat in (
        (TRADE_RETCODE_REJECT, Mt5RetcodeCategory.REJECTED),
        (TRADE_RETCODE_REQUOTE, Mt5RetcodeCategory.REQUOTE),
        (TRADE_RETCODE_NO_MONEY, Mt5RetcodeCategory.REJECTED),
        (TRADE_RETCODE_INVALID_STOPS, Mt5RetcodeCategory.INVALID),
        (
            TRADE_RETCODE_AUTOTRADING_DISABLED_BY_CLIENT,
            Mt5RetcodeCategory.DISABLED,
        ),
    ):
        assert classify_retcode(code).category is expected_cat
        backend.force_retcode = code
        ii = _make_intent(intent_id=f"rej-{code}")
        dd = _sign(ii)
        res = adapter.submit_order(
            _make_order(ii, dd, order_id=f"ord-rej-{code}"), intent=ii, decision=dd
        )
        assert res.status is OrderStatus.REJECTED
    backend.force_retcode = None

    # 3. Duplicate submit prevented by idempotency key.
    i_dup = _make_intent(intent_id="dup-1")
    d_dup = _sign(i_dup)
    ord_dup = _make_order(i_dup, d_dup, order_id="ord-dup-1")
    first = adapter.submit_order(ord_dup, intent=i_dup, decision=d_dup)
    calls_after_first = len(backend.send_calls)
    second = adapter.submit_order(ord_dup, intent=i_dup, decision=d_dup)
    assert second == first
    assert len(backend.send_calls) == calls_after_first
    assert len(make_mt5_comment("a" * 80)) <= 31

    # 4. Partial fill handled accurately.
    backend.partial_fill_ratio = 0.5
    i_part = _make_intent(intent_id="part-1", lots=0.02)
    d_part = _sign(i_part)
    res_part = adapter.submit_order(
        _make_order(i_part, d_part, order_id="ord-part-1"),
        intent=i_part,
        decision=d_part,
    )
    assert res_part.status is OrderStatus.PARTIALLY_FILLED
    fills_part = adapter.fetch_fills("ord-part-1")
    assert len(fills_part) == 1
    assert fills_part[0].lots == pytest.approx(0.01)
    backend.partial_fill_ratio = None

    # 5. Timeout with no broker fill raises BrokerError and blocks blind duplicate.
    backend.force_retcode = TRADE_RETCODE_TIMEOUT
    i_to = _make_intent(intent_id="to-1")
    d_to = _sign(i_to)
    ord_to = _make_order(i_to, d_to, order_id="ord-to-1")
    with pytest.raises(BrokerError, match="ambiguous"):
        adapter.submit_order(ord_to, intent=i_to, decision=d_to)
    backend.force_retcode = None
    with pytest.raises(BrokerError, match="unresolved ambiguous"):
        adapter.submit_order(ord_to, intent=i_to, decision=d_to)

    # 6. Disconnect mid-order when broker DID fill -> reconciled by comment.
    backend.raise_on_send = BrokerError("socket reset mid-order")
    backend.fill_before_raise = True
    i_disc = _make_intent(intent_id="disc-fill-1")
    d_disc = _sign(i_disc)
    res_disc = adapter.submit_order(
        _make_order(i_disc, d_disc, order_id="ord-disc-1"),
        intent=i_disc,
        decision=d_disc,
    )
    assert res_disc.status is OrderStatus.FILLED
    backend.fill_before_raise = False

    # 7. Never assume a fill if broker cannot confirm via positions/history.
    backend.skip_broker_record = True
    i_ghost = _make_intent(intent_id="ghost-1")
    d_ghost = _sign(i_ghost)
    with pytest.raises(BrokerError, match="Post-submit verification failed"):
        adapter.submit_order(
            _make_order(i_ghost, d_ghost, order_id="ord-ghost-1"),
            intent=i_ghost,
            decision=d_ghost,
        )
    backend.skip_broker_record = False


@pytest.mark.integration
def test_coordinator_oms_reconciler_sl0_replace_and_emergency_flatten(
    tmp_path: Path,
) -> None:
    # Scenario A: sl=0 after fill -> ProtectionVerifier catches UNPROTECTED ->
    # EmergencyProtectionController re-places SL and confirms via broker snapshot.
    backend = _FakeMt5Backend()
    backend.drop_sl_on_fill = True
    adapter, _, verifier = _build_stack(backend)
    oms = DefaultOrderManagementSystem(adapter, verifier, clock=lambda: NOW)
    ks = FileKillSwitch(tmp_path / "ks1.json")
    reconciler = DefaultReconciler(kill_switch=ks, clock=lambda: NOW)
    coord = DemoExecutionCoordinator(
        oms=oms,
        adapter=adapter,
        reconciler=reconciler,
        kill_switch=ks,
        protection_verifier=ProtectionVerifierAdapter(),
        emergency_controller=EmergencyProtectionController(
            config=EmergencyConfig(
                max_replace_attempts=1,
                replace_timeout_seconds=1.0,
            )
        ),
        clock=lambda: NOW,
    )

    entry_i = _make_intent(intent_id="coord-1", stop_price=89960.0)
    entry_d = _sign(entry_i)
    placed = coord.submit_entry(entry_i, entry_d)
    assert placed.status is OrderStatus.FILLED
    assert placed.broker_order_id is not None

    # Broker position truly has sl=0 after fill.
    broker_pos = adapter.fetch_open_positions()[0]
    assert broker_pos.stop_price == 0.0

    managed = ManagedPosition(
        position_id=placed.broker_order_id,
        strategy_id="demo-micro-test",
        symbol="BTCUSD",
        side=Side.LONG,
        initial_lots=0.01,
        confirmed_lots=0.01,
        entry_price=90004.5,
        initial_stop=89960.0,
        initial_target=90104.5,
        confirmed_stop=None,
        confirmed_target=None,
        best_extreme=90004.5,
        best_close=90004.5,
        mfe_r=0.0,
        mae_r=0.0,
        bars_held=0,
        partials_done=0,
        accrued_cost_price=0.0,
        state=PositionMgmtState.PENDING_PROTECTION,
        protection=ProtectionStatus.UNVERIFIED,
        opened_at=NOW,
    )
    spec = BrokerSpecView(
        tick_size=0.01,
        digits=2,
        stops_level_price=0.0,
        freeze_level_price=0.0,
        min_lot=0.01,
        lot_step=0.01,
    )

    def auth_factory(
        mpos: ManagedPosition, action: EmergencyAction, target_sl: float
    ) -> tuple[OrderIntent, RiskDecision]:
        is_flatten = action is EmergencyAction.FLATTEN_AND_HALT
        side = (
            (Side.SHORT if mpos.side is Side.LONG else Side.LONG)
            if is_flatten
            else mpos.side
        )
        ei = _make_intent(
            intent_id=f"emg-{action.value}-{mpos.position_id}",
            symbol=mpos.symbol,
            side=side,
            lots=mpos.confirmed_lots,
            stop_price=target_sl if target_sl > 0 else mpos.initial_stop,
            reduce_only=is_flatten,
        )
        return ei, _sign(ei)

    res1 = coord.reconcile_and_verify_protection(
        managed_positions={managed.position_id: managed},
        specs_by_symbol={"BTCUSD": spec},
        default_spec=spec,
        local_equity_usd=54.31,
        emergency_auth_factory=auth_factory,
        now=NOW,
    )
    assert res1.protection_statuses[managed.position_id] is ProtectionStatus.UNPROTECTED
    assert len(res1.emergency_actions) == 1
    assert res1.emergency_actions[0].action is EmergencyAction.REPLACE_STOP
    assert res1.emergency_actions[0].succeeded is True
    assert adapter.fetch_open_positions()[0].stop_price == pytest.approx(89960.0)

    # Scenario B: sl=0 AND broker refuses SL re-placement -> escalates to
    # FLATTEN_AND_HALT (explicit reduce-only close + kill switch halted).
    backend2 = _FakeMt5Backend()
    backend2.drop_sl_on_fill = True
    backend2.ignore_sltp_update = True
    adapter2, _, verifier2 = _build_stack(backend2)
    oms2 = DefaultOrderManagementSystem(adapter2, verifier2, clock=lambda: NOW)
    ks2 = FileKillSwitch(tmp_path / "ks2.json")
    reconciler2 = DefaultReconciler(kill_switch=ks2, clock=lambda: NOW)
    coord2 = DemoExecutionCoordinator(
        oms=oms2,
        adapter=adapter2,
        reconciler=reconciler2,
        kill_switch=ks2,
        protection_verifier=ProtectionVerifierAdapter(),
        emergency_controller=EmergencyProtectionController(
            config=EmergencyConfig(
                max_replace_attempts=1,
                replace_timeout_seconds=1.0,
            )
        ),
        clock=lambda: NOW,
    )
    entry2 = _make_intent(intent_id="coord-2", stop_price=89960.0)
    placed2 = coord2.submit_entry(entry2, _sign(entry2))
    assert placed2.broker_order_id is not None
    managed2 = ManagedPosition(
        position_id=placed2.broker_order_id,
        strategy_id="demo-micro-test",
        symbol="BTCUSD",
        side=Side.LONG,
        initial_lots=0.01,
        confirmed_lots=0.01,
        entry_price=90004.5,
        initial_stop=89960.0,
        initial_target=90104.5,
        confirmed_stop=None,
        confirmed_target=None,
        best_extreme=90004.5,
        best_close=90004.5,
        mfe_r=0.0,
        mae_r=0.0,
        bars_held=0,
        partials_done=0,
        accrued_cost_price=0.0,
        state=PositionMgmtState.PENDING_PROTECTION,
        protection=ProtectionStatus.UNVERIFIED,
        opened_at=NOW,
    )

    # Cycle 1: REPLACE_STOP fails post-modify verification.
    c1 = coord2.reconcile_and_verify_protection(
        managed_positions={managed2.position_id: managed2},
        specs_by_symbol={"BTCUSD": spec},
        default_spec=spec,
        local_equity_usd=54.31,
        emergency_auth_factory=auth_factory,
        now=NOW,
    )
    assert c1.emergency_actions[0].action is EmergencyAction.REPLACE_STOP
    assert c1.emergency_actions[0].succeeded is False

    # Cycle 2 (after timeout / attempt budget exhausted): FLATTEN_AND_HALT!
    c2 = coord2.reconcile_and_verify_protection(
        managed_positions=c1.updated_positions,
        specs_by_symbol={"BTCUSD": spec},
        default_spec=spec,
        local_equity_usd=54.31,
        emergency_auth_factory=auth_factory,
        now=NOW + timedelta(seconds=5),
    )
    assert c2.emergency_actions[0].action is EmergencyAction.FLATTEN_AND_HALT
    assert c2.emergency_actions[0].succeeded is True
    assert c2.halted_new_entries is True
    assert ks2.status().global_halted is True
    assert adapter2.fetch_open_positions() == ()

    # Subsequent entry is blocked by halted kill switch.
    blocked_i = _make_intent(intent_id="coord-blocked")
    with pytest.raises(RiskVetoError, match="HALTED"):
        coord2.submit_entry(blocked_i, _sign(blocked_i))


class _NoneFilterMt5Backend(_FakeMt5Backend):
    """Mimic MetaTrader5: an explicit symbol=None / ticket=None matches nothing."""

    def positions_get(self, **kwargs: object) -> Sequence[dict[str, object]]:
        if any(v is None for v in kwargs.values()):
            return []
        return super().positions_get(**kwargs)  # type: ignore[arg-type]

    def orders_get(self, **kwargs: object) -> Sequence[dict[str, object]]:
        if any(v is None for v in kwargs.values()):
            return []
        return super().orders_get(**kwargs)  # type: ignore[arg-type]


def test_write_bridge_unfiltered_positions_get_does_not_pass_none() -> None:
    """Regression: live run 2026-12-31 saw positions_get() return []."""
    backend = _NoneFilterMt5Backend()
    backend.positions[3600061697] = {
        "ticket": 3600061697,
        "symbol": "BTCUSD",
        "type": 0,
        "volume": 0.01,
        "price_open": 50752.61,
        "sl": 50712.61,
        "tp": 50852.61,
    }
    verifier = RiskDecisionVerifier(SIGNING_KEY, max_decision_age_seconds=300.0)
    service = Mt5DemoWriteBridgeService(
        backend,
        Mt5WriteBridgeConfig(allowed_logins=frozenset({DEMO_LOGIN})),
        verifier,
        env_getter={"APEX_DEMO_ORDERS_ENABLED": "1"}.get,
        clock=lambda: NOW,
    )
    client = InProcessMt5WriteBridgeClient(service)
    assert [p["ticket"] for p in client.positions_get()] == [3600061697]
    assert [p["ticket"] for p in client.positions_get(symbol="BTCUSD")] == [3600061697]
    by_ticket = [p["ticket"] for p in client.positions_get(ticket=3600061697)]
    assert by_ticket == [3600061697]
    assert client.orders_get() == []


def test_adapter_maps_mt5_comment_back_to_originating_strategy() -> None:
    backend = _FakeMt5Backend()
    adapter, _, _ = _build_stack(backend)
    intent = _make_intent(intent_id="map-1", stop_price=89960.0)
    decision = _sign(intent)
    placed = adapter.submit_order(
        _make_order(intent, decision, order_id="ord-map-1", stop_price=89960.0),
        intent=intent,
        decision=decision,
    )
    assert placed.broker_order_id is not None
    raw = next(iter(backend.positions.values()))
    assert str(raw["comment"]).startswith("apex:")
    pos = adapter.fetch_open_positions()[0]
    assert pos.strategy_id == "demo-micro-test"
    origin = adapter.origin_for_position(int(placed.broker_order_id))
    assert origin == ("ord-map-1", "map-1", "demo-micro-test")


def test_adapter_keeps_comment_for_positions_it_did_not_open() -> None:
    backend = _FakeMt5Backend()
    adapter, _, _ = _build_stack(backend)
    backend.positions[777] = {
        "ticket": 777,
        "symbol": "BTCUSD",
        "type": 0,
        "volume": 0.01,
        "price_open": 90000.0,
        "sl": 89900.0,
        "tp": 0.0,
        "comment": "manual",
        "time": int(NOW.timestamp()),
    }
    pos = adapter.fetch_open_positions()[0]
    assert pos.strategy_id == "manual"
    assert adapter.origin_for_position(777) is None

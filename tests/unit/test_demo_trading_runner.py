"""End-to-end tests for APEX broker_mode='demo' runner against a Fake MT5 bridge.

Strictly in-process fake MT5 backend — never touches real MT5 or ports 18812/18813.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from apex.brokers import BrokerProfile, JsonBrokerProfileLoader, default_profiles_dir
from apex.cli.main import EXIT_USAGE_OR_CONFIG
from apex.cli.main import main as cli_main
from apex.config import Environment, ExecutionSafetyConfig
from apex.domain import (
    Bar,
    ExecutionInterlockError,
    Signal,
    Timeframe,
)
from apex.execution import (
    ACCOUNT_TRADE_MODE_DEMO,
    ACCOUNT_TRADE_MODE_REAL,
    InProcessMt5WriteBridgeClient,
    Mt5DemoWriteBridgeService,
    Mt5WriteBridgeConfig,
    Mt5WriteBridgeGuardError,
    RiskDecisionVerifier,
)
from apex.execution.mt5_demo_adapter import TRADE_RETCODE_DONE
from apex.execution.mt5_write_bridge import (
    ORDER_TYPE_BUY,
    TRADE_ACTION_DEAL,
    TRADE_ACTION_SLTP,
)
from apex.governance import LifecycleStatus
from apex.runtime.config import (
    BookRuntimeConfig,
    CalendarRuntimeConfig,
    DemoExecutionRuntimeConfig,
    MonitoringRuntimeConfig,
    RuntimeConfig,
)
from apex.runtime.pipeline import ApexPipeline
from apex.runtime.replay import run_demo_loop
from apex.strategies import InMemoryStrategyRegistry, StrategyContext, StrategyMetadata

DEMO_LOGIN = 436921728
SIGNING_KEY = b"demo-runner-test-signing-key-32b"


class _FakeMt5Module:
    """Minimal in-memory MetaTrader5 module for end-to-end demo runner tests."""

    def __init__(
        self,
        *,
        login: int = DEMO_LOGIN,
        trade_mode: int = ACCOUNT_TRADE_MODE_DEMO,
        equity: float = 504.55,
    ) -> None:
        self.login = login
        self.trade_mode = trade_mode
        self.equity = equity
        self.positions: dict[int, dict[str, Any]] = {}
        self.deals: list[dict[str, Any]] = []
        self.history_orders: list[dict[str, Any]] = []
        self._next_ticket = 700001
        self.ticks: dict[str, dict[str, float]] = {
            "BTCUSD": {"bid": 50000.0, "ask": 50004.0},
            "XAUUSD": {"bid": 2650.0, "ask": 2650.3},
            "USDJPY": {"bid": 157.0, "ask": 157.02},
        }

    def initialize(self) -> bool:
        return True

    def last_error(self) -> tuple[int, str]:
        return (0, "ok")

    def terminal_info(self) -> dict[str, Any]:
        return {"connected": True, "trade_allowed": True}

    def account_info(self) -> dict[str, Any]:
        return {
            "login": self.login,
            "trade_mode": self.trade_mode,
            "equity": self.equity,
            "balance": self.equity,
            "currency": "USD",
            "server": "Exness-MT5Trial9",
        }

    def symbol_info(self, symbol: str) -> dict[str, Any]:
        return {
            "name": symbol,
            "point": 0.01,
            "digits": 2,
            "volume_min": 0.01,
            "volume_max": 100.0,
            "volume_step": 0.01,
            "trade_stops_level": 0,
            "trade_contract_size": 1.0 if symbol == "BTCUSD" else 100.0,
        }

    def symbol_info_tick(self, symbol: str) -> dict[str, float]:
        return dict(self.ticks.get(symbol, {"bid": 100.0, "ask": 100.1}))

    def positions_get(
        self,
        *,
        symbol: str | None = None,
        ticket: int | None = None,
    ) -> list[dict[str, Any]]:
        out = list(self.positions.values())
        if symbol is not None:
            out = [p for p in out if p["symbol"] == symbol]
        if ticket is not None:
            out = [p for p in out if p["ticket"] == ticket]
        return [dict(p) for p in out]

    def orders_get(
        self,
        *,
        symbol: str | None = None,
        ticket: int | None = None,
    ) -> list[dict[str, Any]]:
        _ = (symbol, ticket)
        return []

    def history_deals_get(
        self,
        date_from: object = None,
        date_to: object = None,
        *,
        position: int | None = None,
        ticket: int | None = None,
    ) -> list[dict[str, Any]]:
        _ = (date_from, date_to, ticket)
        out = list(self.deals)
        if position is not None:
            out = [d for d in out if d.get("position_id") == position]
        return [dict(d) for d in out]

    def history_orders_get(
        self,
        date_from: object = None,
        date_to: object = None,
        *,
        position: int | None = None,
        ticket: int | None = None,
    ) -> list[dict[str, Any]]:
        _ = (date_from, date_to, position, ticket)
        return [dict(o) for o in self.history_orders]

    def order_check(self, request: Mapping[str, Any]) -> dict[str, Any]:
        _ = request
        return {"retcode": 0, "comment": "Done"}

    def order_send(self, request: Mapping[str, Any]) -> dict[str, Any]:
        action = int(request["action"])
        now_ts = int(datetime.now(UTC).timestamp())
        if action == TRADE_ACTION_SLTP:
            pos_ticket = int(request["position"])
            if pos_ticket not in self.positions:
                return {"retcode": 10036, "comment": "Position closed"}
            self.positions[pos_ticket]["sl"] = float(request.get("sl", 0.0))
            self.positions[pos_ticket]["tp"] = float(request.get("tp", 0.0))
            return {
                "retcode": TRADE_RETCODE_DONE,
                "order": pos_ticket,
                "deal": 0,
                "volume": self.positions[pos_ticket]["volume"],
                "price": self.positions[pos_ticket]["price_open"],
                "comment": "SLTP modified",
            }
        if action == TRADE_ACTION_DEAL:
            symbol = str(request["symbol"])
            vol = float(request["volume"])
            otype = int(request["type"])
            tick = self.symbol_info_tick(symbol)
            px = tick["ask"] if otype == ORDER_TYPE_BUY else tick["bid"]
            pos_ref = request.get("position")
            ticket = self._next_ticket
            self._next_ticket += 1
            deal_id = ticket + 100000
            if pos_ref is not None and int(pos_ref) in self.positions:
                target = int(pos_ref)
                self.positions.pop(target, None)
                self.deals.append(
                    {
                        "ticket": deal_id,
                        "order": ticket,
                        "position_id": target,
                        "symbol": symbol,
                        "type": otype,
                        "volume": vol,
                        "price": px,
                        "commission": 0.0,
                        "fee": 0.0,
                        "swap": 0.0,
                        "profit": 0.0,
                        "time": now_ts,
                        "comment": str(request.get("comment", "")),
                    }
                )
            else:
                self.positions[ticket] = {
                    "ticket": ticket,
                    "symbol": symbol,
                    "type": 0 if otype == ORDER_TYPE_BUY else 1,
                    "volume": vol,
                    "price_open": px,
                    "sl": float(request.get("sl", 0.0)),
                    "tp": float(request.get("tp", 0.0)),
                    "profit": 0.0,
                    "swap": 0.0,
                    "time": now_ts,
                    "comment": str(request.get("comment", "")),
                }
                self.deals.append(
                    {
                        "ticket": deal_id,
                        "order": ticket,
                        "position_id": ticket,
                        "symbol": symbol,
                        "type": otype,
                        "volume": vol,
                        "price": px,
                        "commission": 0.0,
                        "fee": 0.0,
                        "swap": 0.0,
                        "profit": 0.0,
                        "time": now_ts,
                        "comment": str(request.get("comment", "")),
                    }
                )
            self.history_orders.append(
                {
                    "ticket": ticket,
                    "symbol": symbol,
                    "type": otype,
                    "volume_initial": vol,
                    "volume_current": 0.0,
                    "price_open": px,
                    "sl": float(request.get("sl", 0.0)),
                    "tp": float(request.get("tp", 0.0)),
                    "state": 4,
                    "time_setup": now_ts,
                    "comment": str(request.get("comment", "")),
                }
            )
            return {
                "retcode": TRADE_RETCODE_DONE,
                "order": ticket,
                "deal": deal_id,
                "volume": vol,
                "price": px,
                "comment": "Done",
            }
        return {"retcode": 10013, "comment": "Unsupported action"}


def _make_bridge(
    fake: _FakeMt5Module, *, allowed_logins: frozenset[int] = frozenset({DEMO_LOGIN})
) -> InProcessMt5WriteBridgeClient:
    verifier = RiskDecisionVerifier(SIGNING_KEY, max_decision_age_seconds=3600.0)
    svc = Mt5DemoWriteBridgeService(
        fake,
        Mt5WriteBridgeConfig(allowed_logins=allowed_logins),
        verifier,
        env_getter=lambda k: "1" if k == "APEX_DEMO_ORDERS_ENABLED" else None,
        clock=lambda: datetime.now(UTC),
    )
    return InProcessMt5WriteBridgeClient(svc)


class _OneShotStrategy:
    """Deterministic strategy that emits one LONG signal on BTCUSD."""

    def __init__(self, strategy_id: str, direction: int = 1) -> None:
        self._id = strategy_id
        self._direction = direction
        self.fired = False

    @property
    def metadata(self) -> StrategyMetadata:
        return StrategyMetadata(
            strategy_id=self._id,
            name=self._id,
            version="1.0.0",
            symbols=("BTCUSD",),
            timeframe=Timeframe.H4,
            status=LifecycleStatus.SHADOW,
            code_hash="a" * 64,
        )

    @property
    def strategy_id(self) -> str:
        return self._id

    @property
    def timeframe(self) -> Timeframe:
        return Timeframe.H4

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        if self.fired or not context.bars:
            return None
        self.fired = True
        return Signal(
            timestamp=context.bars[-1].timestamp,
            symbol="BTCUSD",
            timeframe=Timeframe.H4,
            strategy_id=self._id,
            direction=self._direction,
            strength=1.0,
            stop_distance=400.0,
            target_distance=1200.0,
        )


def _make_bars(symbol: str, n: int = 12, base_px: float = 50000.0) -> list[Bar]:
    start = datetime(2026, 12, 30, 0, 0, tzinfo=UTC)
    bars: list[Bar] = []
    for i in range(n):
        ts = start + timedelta(hours=4 * i)
        px = base_px + i * 10.0
        bars.append(
            Bar(
                symbol=symbol,
                timeframe=Timeframe.H4,
                timestamp=ts,
                open=px,
                high=px + 50.0,
                low=px - 50.0,
                close=px,
                volume=100.0,
            )
        )
    return bars


def _demo_config(
    tmp_path: Path,
    *,
    environment: Environment = Environment.DEMO,
    broker_mode: str = "demo",
    live_broker_enabled: bool = True,
    owner_auth_ref: str = "owner-approval-2026-12-31-demo-test",
    allowed_logins: tuple[int, ...] = (DEMO_LOGIN,),
    max_replace_attempts: int = 2,
) -> RuntimeConfig:
    return RuntimeConfig(
        environment=environment,
        broker_mode=broker_mode,  # type: ignore[arg-type]
        initial_equity_usd=504.55,
        broker_profile="exness-pro",
        allow_opposite_symbol_positions=False,
        max_positions_per_symbol=2,
        trade_management_enabled=False,
        calendar=CalendarRuntimeConfig(enabled=False),
        execution_safety=ExecutionSafetyConfig(
            live_broker_enabled=live_broker_enabled,
            owner_authorization_ref=owner_auth_ref,
        ),
        demo_execution=DemoExecutionRuntimeConfig(
            allowed_logins=allowed_logins,
            max_replace_attempts=max_replace_attempts,
        ),
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=(
            BookRuntimeConfig(
                book_id="T09_BTC_H4_CENT",
                strategy_id="T09_BTC_H4_CENT",
                symbol="BTCUSD",
                timeframe=Timeframe.H4,
                horizon="SWING",
                broker_profile="exness-pro",
                priority=2,
                slot_risk_pct=0.01,
                data_source="historical",
            ),
        ),
    )


def _pro_profile() -> BrokerProfile:
    return JsonBrokerProfileLoader(profiles_dir=default_profiles_dir()).load(
        "exness-pro"
    )


def test_demo_mode_refuses_when_any_guard_missing(tmp_path: Path) -> None:
    fake = _FakeMt5Module()
    bridge = _make_bridge(fake)
    env_on = lambda k: "1" if k == "APEX_DEMO_ORDERS_ENABLED" else None  # noqa: E731
    env_off = lambda _k: None  # noqa: E731

    # 1. Wrong environment
    with pytest.raises(ExecutionInterlockError, match="environment='demo'"):
        ApexPipeline(
            _demo_config(tmp_path / "e1", environment=Environment.SHADOW),
            broker_profile=_pro_profile(),
            signing_key=SIGNING_KEY,
            demo_bridge=bridge,
            demo_env_getter=env_on,
        )

    # 2. ExecutionInterlock disabled
    with pytest.raises(ExecutionInterlockError):
        ApexPipeline(
            _demo_config(tmp_path / "e2", live_broker_enabled=False),
            broker_profile=_pro_profile(),
            signing_key=SIGNING_KEY,
            demo_bridge=bridge,
            demo_env_getter=env_on,
        )

    # 3. Missing owner_authorization_ref
    with pytest.raises(ExecutionInterlockError):
        ApexPipeline(
            _demo_config(tmp_path / "e3", owner_auth_ref=""),
            broker_profile=_pro_profile(),
            signing_key=SIGNING_KEY,
            demo_bridge=bridge,
            demo_env_getter=env_on,
        )

    # 4. Missing APEX_DEMO_ORDERS_ENABLED=1
    with pytest.raises(ExecutionInterlockError, match="APEX_DEMO_ORDERS_ENABLED"):
        ApexPipeline(
            _demo_config(tmp_path / "e4"),
            broker_profile=_pro_profile(),
            signing_key=SIGNING_KEY,
            demo_bridge=bridge,
            demo_env_getter=env_off,
        )

    # 5. Non-DEMO account (REAL) refused on pre-flight
    real_fake = _FakeMt5Module(trade_mode=ACCOUNT_TRADE_MODE_REAL)
    real_bridge = _make_bridge(real_fake)
    with pytest.raises(Mt5WriteBridgeGuardError):
        ApexPipeline(
            _demo_config(tmp_path / "e5"),
            broker_profile=_pro_profile(),
            signing_key=SIGNING_KEY,
            demo_bridge=real_bridge,
            demo_env_getter=env_on,
        )

    # 6. Non-allow-listed login refused
    wrong_login_fake = _FakeMt5Module(login=999999999)
    wrong_bridge = _make_bridge(wrong_login_fake)
    with pytest.raises(Mt5WriteBridgeGuardError):
        ApexPipeline(
            _demo_config(tmp_path / "e6"),
            broker_profile=_pro_profile(),
            signing_key=SIGNING_KEY,
            demo_bridge=wrong_bridge,
            demo_env_getter=env_on,
        )

    # 7. Port 18812 refused by config schema
    with pytest.raises(ValueError, match="18812"):
        DemoExecutionRuntimeConfig(bridge_port=18812)


def test_demo_runner_end_to_end_entry_audit_reconcile_and_status(
    tmp_path: Path,
) -> None:
    fake = _FakeMt5Module(equity=504.55)
    bridge = _make_bridge(fake)
    reg = InMemoryStrategyRegistry()
    reg.register(_OneShotStrategy("T09_BTC_H4_CENT", direction=1))

    cfg = _demo_config(tmp_path)
    pipe = ApexPipeline(
        cfg,
        broker_profile=_pro_profile(),
        strategy_registry=reg,
        signing_key=SIGNING_KEY,
        demo_bridge=bridge,
        demo_env_getter=lambda k: "1" if k == "APEX_DEMO_ORDERS_ENABLED" else None,
    )

    bars = _make_bars("BTCUSD")
    report = pipe.step(
        {"BTCUSD": bars}, as_of=bars[-1].timestamp, skip_staleness_check=True
    )
    assert len(report.orders_submitted) == 1
    assert len(report.fills) == 1
    assert report.reconciliation_ok is True
    assert report.halted is False
    assert len(fake.positions) == 1

    # Durable hash-chained order audit log verified
    assert pipe.order_audit_log is not None
    ver = pipe.order_audit_log.verify()
    assert ver.ok is True
    assert ver.records >= 4

    # Status file records live equity, protection status, and scalping veto
    status_path = tmp_path / "state" / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    assert status["broker_mode"] == "demo"
    assert status["account_login"] == DEMO_LOGIN
    assert status["equity_usd"] == pytest.approx(504.55)
    assert status["open_positions_count"] == 1
    assert status["scalping_horizon_gate"]["allowed"] is False


def test_demo_runner_emergency_flatten_on_unprotected_position(tmp_path: Path) -> None:
    fake = _FakeMt5Module(equity=504.55)
    bridge = _make_bridge(fake)
    reg = InMemoryStrategyRegistry()
    reg.register(_OneShotStrategy("T09_BTC_H4_CENT", direction=1))

    cfg = _demo_config(tmp_path, max_replace_attempts=0)
    pipe = ApexPipeline(
        cfg,
        broker_profile=_pro_profile(),
        strategy_registry=reg,
        signing_key=SIGNING_KEY,
        demo_bridge=bridge,
        demo_env_getter=lambda k: "1" if k == "APEX_DEMO_ORDERS_ENABLED" else None,
    )

    bars = _make_bars("BTCUSD")
    r1 = pipe.step(
        {"BTCUSD": bars}, as_of=bars[-1].timestamp, skip_staleness_check=True
    )
    assert len(r1.orders_submitted) == 1
    assert len(fake.positions) == 1

    # Simulate broker dropping SL (sl=0.0) -> ADR-0007 emergency FLATTEN_AND_HALT
    ticket = next(iter(fake.positions))
    fake.positions[ticket]["sl"] = 0.0

    next_ts = bars[-1].timestamp + timedelta(hours=4)
    bars2 = [
        *bars,
        Bar(
            symbol="BTCUSD",
            timeframe=Timeframe.H4,
            timestamp=next_ts,
            open=50120.0,
            high=50150.0,
            low=50090.0,
            close=50120.0,
            volume=100.0,
        ),
    ]
    r2 = pipe.step({"BTCUSD": bars2}, as_of=next_ts, skip_staleness_check=True)
    assert r2.halted is True
    assert pipe.kill_switch.status().global_halted is True
    # Position flattened on broker via reduce-only close!
    assert len(fake.positions) == 0

    alerts_path = tmp_path / "state" / "alerts.jsonl"
    alerts = [
        json.loads(line)
        for line in alerts_path.read_text().splitlines()
        if line.strip()
    ]
    categories = {a["category"] for a in alerts}
    assert "unprotected_position" in categories
    assert "emergency_protection" in categories


def test_demo_runner_kill_switch_reduce_only_flatten(tmp_path: Path) -> None:
    fake = _FakeMt5Module(equity=504.55)
    bridge = _make_bridge(fake)
    reg = InMemoryStrategyRegistry()
    reg.register(_OneShotStrategy("T09_BTC_H4_CENT", direction=1))

    cfg = _demo_config(tmp_path)
    pipe = ApexPipeline(
        cfg,
        broker_profile=_pro_profile(),
        strategy_registry=reg,
        signing_key=SIGNING_KEY,
        demo_bridge=bridge,
        demo_env_getter=lambda k: "1" if k == "APEX_DEMO_ORDERS_ENABLED" else None,
    )
    bars = _make_bars("BTCUSD")
    pipe.step({"BTCUSD": bars}, as_of=bars[-1].timestamp, skip_staleness_check=True)
    assert len(fake.positions) == 1

    # Halt kill switch, then flatten via reduce-only broker closes (PR #64/#65)
    pipe.kill_switch.halt_all("operator emergency stop")
    closed = pipe.flatten_open_positions(reason="operator_kill_switch")
    assert closed == 1
    assert len(fake.positions) == 0


def test_run_demo_loop_and_cli_shadow_refuses_demo_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APEX_RISK_SIGNING_KEY", SIGNING_KEY.decode("utf-8"))
    fake = _FakeMt5Module(equity=504.55)
    bridge = _make_bridge(fake)
    cfg = _demo_config(tmp_path)
    reports = run_demo_loop(
        cfg,
        feeds={},
        max_cycles=1,
        demo_bridge=bridge,
        demo_env_getter=lambda k: "1" if k == "APEX_DEMO_ORDERS_ENABLED" else None,
    )
    assert len(reports) == 1

    # CLI: apex run-shadow must refuse a broker_mode='demo' config
    cfg_file = tmp_path / "demo_cfg.yaml"
    cfg_file.write_text(
        f"""
schema_version: "1.0"
environment: demo
broker_mode: demo
shadow_profile: exness_pro_demo_8book
execution_safety:
  live_broker_enabled: true
  owner_authorization_ref: "test-ref"
demo_execution:
  allowed_logins: [436921728]
monitoring:
  state_dir: {tmp_path / "cli_state"}
""",
        encoding="utf-8",
    )
    rc = cli_main(["run-shadow", "--config", str(cfg_file), "--once"])
    assert rc == EXIT_USAGE_OR_CONFIG


def test_demo_mode_requires_shared_signing_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("APEX_RISK_SIGNING_KEY", raising=False)
    fake = _FakeMt5Module(equity=504.55)
    bridge = _make_bridge(fake)
    cfg = _demo_config(tmp_path)
    with pytest.raises(ExecutionInterlockError, match="APEX_RISK_SIGNING_KEY"):
        ApexPipeline(
            cfg,
            demo_bridge=bridge,
            demo_env_getter=lambda k: "1" if k == "APEX_DEMO_ORDERS_ENABLED" else None,
        )


def test_demo_mode_uses_env_signing_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APEX_RISK_SIGNING_KEY", SIGNING_KEY.decode("utf-8"))
    fake = _FakeMt5Module(equity=504.55)
    bridge = _make_bridge(fake)
    cfg = _demo_config(tmp_path)
    pipe = ApexPipeline(
        cfg,
        demo_bridge=bridge,
        demo_env_getter=lambda k: "1" if k == "APEX_DEMO_ORDERS_ENABLED" else None,
    )
    assert pipe._signing_key == SIGNING_KEY

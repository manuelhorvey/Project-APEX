"""End-to-end integration and failure-mode tests for `apex.runtime` (PR B).

Deterministic, offline (no network, no live broker) tests covering:
- Happy path (Data -> DQ -> Strategy -> Regime -> Selection -> Portfolio ->
  IndependentRiskAuthority -> OMS -> SimulatedBroker -> Reconciler -> Ledger -> Anchor)
- Fail-closed DQ block
- Risk reject and risk resize
- Kill switch (global halt + per-strategy suspend)
- Drawdown breaker trip (daily 2.5% hard halt / rolling 5D 4% / 20D 6% hard halts)
- Reconciliation mismatch -> immediate kill-switch halt
- Restart recovery from persisted state
- IPC RiskAuthorityServer + RiskAuthorityClient mode
- XAUUSD H4 weekend-boundary session schedule fix (WP-10)
- CLI `apex run-shadow` and `apex replay`
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import MappingProxyType

import pytest
import yaml

from apex.brokers import BrokerProfile, SymbolSpec
from apex.cli.main import main as cli_main
from apex.config import Environment, ExecutionSafetyConfig, RiskLimitsConfig
from apex.data import EXNESS_METALS_SCHEDULE, is_bar_in_session
from apex.domain import (
    AssetClass,
    Bar,
    ExecutionInterlockError,
    Instrument,
    Order,
    OrderStatus,
    OrderType,
    Position,
    RiskDecision,
    RiskVerdict,
    Side,
    Signal,
    Timeframe,
)
from apex.governance import LifecycleStatus
from apex.monitoring.ledger import verify_ledger_file
from apex.observability import AlertDispatcher, AlertEvent
from apex.reconciliation import BrokerStateSnapshot, StaticBrokerSnapshotProvider
from apex.risk import (
    FileKillSwitch,
    IndependentRiskAuthority,
    RiskAuthorityServer,
)
from apex.runtime import (
    ApexPipeline,
    BookRuntimeConfig,
    MonitoringRuntimeConfig,
    RiskRuntimeConfig,
    RuntimeConfig,
    SimulationRuntimeConfig,
    load_runtime_config,
)
from apex.runtime.config import CalendarRuntimeConfig
from apex.simulation import (
    InstrumentSimSpec,
    RealisticExecutionSimulator,
    SimulationConfig,
)
from apex.strategies import (
    InMemoryStrategyRegistry,
    StrategyContext,
    StrategyMetadata,
)


class _RecordingAlertHook:
    def __init__(self) -> None:
        self.events: list[AlertEvent] = []

    def send(self, event: AlertEvent) -> None:
        self.events.append(event)


class _DeterministicSignalStrategy:
    """Test strategy emitting a configurable causal Signal on the latest bar."""

    def __init__(
        self,
        strategy_id: str,
        symbol: str,
        *,
        direction: int = 1,
        stop_distance: float = 0.0050,
        target_distance: float | None = 0.0150,
    ) -> None:
        self._meta = StrategyMetadata(
            strategy_id=strategy_id,
            name=strategy_id,
            version="1.0.0",
            symbols=(symbol,),
            timeframe=Timeframe.H4,
            status=LifecycleStatus.SHADOW,
            code_hash="test-hash",
        )
        self._direction = direction
        self._stop_distance = stop_distance
        self._target_distance = target_distance

    @property
    def metadata(self) -> StrategyMetadata:
        return self._meta

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        if not context.bars or self._direction == 0:
            return None
        last = context.bars[-1]
        return Signal(
            strategy_id=self._meta.strategy_id,
            symbol=context.symbol,
            timeframe=self._meta.timeframe,
            timestamp=last.timestamp,
            direction=self._direction,
            strength=1.0,
            stop_distance=self._stop_distance,
            target_distance=self._target_distance,
            tag="fixture",
        )


def _test_profile(*, max_lot: float = 10.0) -> BrokerProfile:
    eur = SymbolSpec(
        canonical_symbol="EURUSD",
        broker_symbol="EURUSD",
        instrument=Instrument(
            symbol="EURUSD",
            asset_class=AssetClass.FX,
            base_currency="EUR",
            quote_currency="USD",
            pip_size=0.0001,
            contract_size=100_000.0,
            min_lot=0.01,
            lot_step=0.01,
        ),
        typical_spread_pips=0.8,
        stops_level_points=10,
        point_size=0.00001,
        max_lot=max_lot,
    )
    xau = SymbolSpec(
        canonical_symbol="XAUUSD",
        broker_symbol="XAUUSDc",
        instrument=Instrument(
            symbol="XAUUSD",
            asset_class=AssetClass.METAL,
            base_currency="XAU",
            quote_currency="USD",
            pip_size=0.01,
            contract_size=1.0,
            min_lot=0.01,
            lot_step=0.01,
        ),
        typical_spread_pips=20.0,
        stops_level_points=10,
        point_size=0.01,
        max_lot=100.0,
    )
    return BrokerProfile(
        profile_id="test-exness",
        broker_name="Exness",
        account_type="standard",
        account_currency="USD",
        leverage=100,
        symbols=MappingProxyType({"EURUSD": eur, "XAUUSD": xau}),
    )


def _make_bars(
    symbol: str = "EURUSD",
    n: int = 30,
    *,
    start: datetime | None = None,
    base_price: float = 1.1000,
) -> list[Bar]:
    t0 = start or datetime(2026, 6, 1, 0, 0, tzinfo=UTC)  # Monday
    bars: list[Bar] = []
    px = base_price
    for i in range(n):
        ts = t0 + timedelta(hours=4 * i)
        # Skip weekend hours to keep bars strictly inside market hours
        while ts.weekday() == 5 or (ts.weekday() == 6 and ts.hour < 21):
            ts += timedelta(hours=4)
        o = px
        c = px + 0.0005 * (1 if i % 2 == 0 else -1)
        bars.append(
            Bar(
                symbol=symbol,
                timeframe=Timeframe.H4,
                timestamp=ts,
                open=o,
                high=max(o, c) + 0.0010,
                low=min(o, c) - 0.0010,
                close=c,
                volume=100.0,
            )
        )
        px = c
    return bars


def _make_config(
    tmp_path: Path,
    *,
    equity: float = 10_000.0,
    risk_mode: str = "in_process",
    ipc_socket: Path | None = None,
    limits: RiskLimitsConfig | None = None,
    anchor: bool = False,
) -> RuntimeConfig:
    return RuntimeConfig(
        # These historical scenarios test other behaviour without a calendar.
        calendar=CalendarRuntimeConfig(enabled=False),
        environment=Environment.SHADOW,
        initial_equity_usd=equity,
        broker_profile="test-exness",
        risk=RiskRuntimeConfig(
            mode="ipc" if risk_mode == "ipc" else "in_process",
            ipc_socket_path=str(ipc_socket) if ipc_socket is not None else None,
            limits=limits if limits is not None else RiskLimitsConfig(),
        ),
        simulation=SimulationRuntimeConfig(seed=42, enforce_market_hours=True),
        monitoring=MonitoringRuntimeConfig(
            state_dir=str(tmp_path / "state"),
            anchor_dir=str(tmp_path / "anchors") if anchor else None,
        ),
        books=(
            BookRuntimeConfig(
                book_id="BOOK_EURUSD_H4",
                strategy_id="STRAT_EURUSD_H4",
                symbol="EURUSD",
                timeframe=Timeframe.H4,
                broker_profile="test-exness",
                priority=1,
                slot_risk_pct=0.01,
            ),
        ),
    )


def _registry_with(strategy: _DeterministicSignalStrategy) -> InMemoryStrategyRegistry:
    reg = InMemoryStrategyRegistry()
    reg.register(strategy)
    return reg


@pytest.mark.integration
def test_e2e_happy_path_full_pipeline(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, anchor=True)
    reg = _registry_with(_DeterministicSignalStrategy("STRAT_EURUSD_H4", "EURUSD"))
    hook = _RecordingAlertHook()
    alerts = AlertDispatcher([hook])
    pipe = ApexPipeline(
        cfg,
        broker_profile=_test_profile(),
        strategy_registry=reg,
        alert_dispatcher=alerts,
    )
    bars = _make_bars("EURUSD", 25)
    report = pipe.step({"EURUSD": bars[:24]}, skip_staleness_check=True)

    assert report.dq_passed_by_symbol["EURUSD"] is True
    assert len(report.signals_emitted) == 1
    assert len(report.intents_proposed) == 1
    assert len(report.risk_decisions) == 1
    assert report.risk_decisions[0].is_approved is True
    assert len(report.orders_submitted) == 1
    assert len(report.fills) == 0
    assert report.reconciliation_ok is True
    assert report.halted is False

    report_next = pipe.step({"EURUSD": bars}, skip_staleness_check=True)
    assert len(report_next.fills) == 1
    assert report_next.reconciliation_ok is True
    assert report_next.halted is False

    # Verify hash-chained ledgers + challenger log + heartbeat + anchors
    state_dir = tmp_path / "state"
    assert verify_ledger_file(state_dir / "ledgers" / "PORTFOLIO.jsonl").valid is True
    assert (
        verify_ledger_file(state_dir / "ledgers" / "BOOK_EURUSD_H4.jsonl").valid is True
    )
    assert (state_dir / "challengers" / "CHALLENGERS_M3_M4.jsonl").exists()
    assert (state_dir / "heartbeat.json").exists()
    assert any((tmp_path / "anchors").iterdir())


@pytest.mark.failure
def test_e2e_dq_block_prevents_trading(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    reg = _registry_with(_DeterministicSignalStrategy("STRAT_EURUSD_H4", "EURUSD"))
    hook = _RecordingAlertHook()
    alerts = AlertDispatcher([hook])
    pipe = ApexPipeline(
        cfg,
        broker_profile=_test_profile(),
        strategy_registry=reg,
        alert_dispatcher=alerts,
    )
    # Empty bars fail DQ gate closed
    report = pipe.step({"EURUSD": ()})
    assert report.dq_passed_by_symbol["EURUSD"] is False
    assert len(report.signals_emitted) == 0
    assert len(report.orders_submitted) == 0
    assert any(a.code == "DQ_GATE_BLOCKED" for a in hook.events)

    # Corrupt NaN close also fails DQ closed
    bad_bar = Bar(
        symbol="EURUSD",
        timeframe=Timeframe.H4,
        timestamp=datetime(2026, 6, 1, 12, 0, tzinfo=UTC),
        open=1.1,
        high=1.2,
        low=1.0,
        close=math.nan,
    )
    report2 = pipe.step({"EURUSD": [bad_bar]}, skip_staleness_check=True)
    assert report2.dq_passed_by_symbol["EURUSD"] is False
    assert len(report2.orders_submitted) == 0


@pytest.mark.failure
def test_e2e_risk_reject_and_resize(tmp_path: Path) -> None:
    # 1. R:R violation -> REJECTED by IndependentRiskAuthority
    cfg = _make_config(tmp_path / "rej")
    bad_rr = _DeterministicSignalStrategy(
        "STRAT_EURUSD_H4", "EURUSD", stop_distance=0.0100, target_distance=0.0100
    )
    pipe_rej = ApexPipeline(
        cfg, broker_profile=_test_profile(), strategy_registry=_registry_with(bad_rr)
    )
    rep_rej = pipe_rej.step(
        {"EURUSD": _make_bars("EURUSD", 20)}, skip_staleness_check=True
    )
    assert len(rep_rej.risk_decisions) == 1
    assert rep_rej.risk_decisions[0].verdict is RiskVerdict.REJECTED
    assert len(rep_rej.orders_submitted) == 0

    # 2. Risk resize: max_lot=0.05 caps larger proposed intent
    cfg_rsz = _make_config(tmp_path / "rsz", equity=50_000.0)
    good_strat = _DeterministicSignalStrategy("STRAT_EURUSD_H4", "EURUSD")
    pipe_rsz = ApexPipeline(
        cfg_rsz,
        broker_profile=_test_profile(max_lot=0.05),
        strategy_registry=_registry_with(good_strat),
    )
    rep_rsz = pipe_rsz.step(
        {"EURUSD": _make_bars("EURUSD", 20)}, skip_staleness_check=True
    )
    assert len(rep_rsz.risk_decisions) == 1
    assert rep_rsz.risk_decisions[0].is_approved is True
    assert rep_rsz.risk_decisions[0].approved_lots == pytest.approx(0.05)
    assert rep_rsz.orders_submitted[0].lots == pytest.approx(0.05)


@pytest.mark.failure
def test_e2e_kill_switch_and_breaker_trip(tmp_path: Path) -> None:
    # 1. Kill switch global halt blocks entries
    cfg = _make_config(tmp_path / "ks")
    pipe = ApexPipeline(
        cfg,
        broker_profile=_test_profile(),
        strategy_registry=_registry_with(
            _DeterministicSignalStrategy("STRAT_EURUSD_H4", "EURUSD")
        ),
    )
    pipe.kill_switch.halt_all("operator emergency")
    rep = pipe.step({"EURUSD": _make_bars("EURUSD", 20)}, skip_staleness_check=True)
    assert rep.halted is True
    assert len(rep.orders_submitted) == 0
    assert rep.risk_decisions[0].verdict is RiskVerdict.HALTED

    # 2. Drawdown breaker trip (2.5% daily DD halt)
    cfg_dd = _make_config(tmp_path / "dd", equity=10_000.0)
    pipe_dd = ApexPipeline(
        cfg_dd,
        broker_profile=_test_profile(),
        strategy_registry=_registry_with(
            _DeterministicSignalStrategy("STRAT_EURUSD_H4", "EURUSD")
        ),
    )
    bars = _make_bars("EURUSD", 20)
    # First cycle establishes daily start equity = 10,000; next fills pending order
    pipe_dd.step({"EURUSD": bars[:15]}, skip_staleness_check=True)
    pipe_dd.step({"EURUSD": bars[:16]}, skip_staleness_check=True)
    # Drop equity by 5% (> 2.5% daily DD limit) on the same trading day and
    # clear the open position so the next cycle proposes a new entry.
    pipe_dd._oms._positions.clear()
    pipe_dd._broker._positions.clear()
    pipe_dd._equity_usd = 9_500.0
    pipe_dd._broker._equity_usd = 9_500.0
    # bars[:18] stays inside the same 22:00 UTC trading day as bars[:15].
    rep_dd = pipe_dd.step({"EURUSD": bars[:18]}, skip_staleness_check=True)
    assert rep_dd.halted is True
    assert len(rep_dd.orders_submitted) == 0
    assert rep_dd.risk_decisions[0].verdict is RiskVerdict.HALTED

    throttle = RiskDecision(
        decision_id="d-throttle",
        intent_id="i-throttle",
        verdict=RiskVerdict.APPROVED,
        decided_at=datetime(2026, 6, 3, 12, 0, tzinfo=UTC),
        reasons=("APPROVED_RESIZED", "ROLLING_5D_DD_THROTTLE"),
        approved_lots=1.17,
    )
    halt = RiskDecision(
        decision_id="d-halt",
        intent_id="i-halt",
        verdict=RiskVerdict.HALTED,
        decided_at=datetime(2026, 6, 3, 12, 0, tzinfo=UTC),
        reasons=("ROLLING_5D_DD_HALT",),
        approved_lots=0.0,
    )
    plain = RiskDecision(
        decision_id="d-plain",
        intent_id="i-plain",
        verdict=RiskVerdict.APPROVED,
        decided_at=datetime(2026, 6, 3, 12, 0, tzinfo=UTC),
        reasons=("APPROVED",),
        approved_lots=1.0,
    )
    assert pipe_dd._rolling_risk_multiplier_for_decision(throttle) == pytest.approx(0.5)
    assert pipe_dd._rolling_risk_multiplier_for_decision(halt) == 0.0
    assert pipe_dd._rolling_risk_multiplier_for_decision(plain) == 1.0


@pytest.mark.failure
def test_e2e_reconciliation_mismatch_triggers_halt(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    alerts = AlertDispatcher([_RecordingAlertHook()])
    # Broker reports phantom position + equity mismatch
    bad_snap = StaticBrokerSnapshotProvider(
        BrokerStateSnapshot(
            captured_at=datetime(2026, 6, 1, 12, 0, tzinfo=UTC),
            positions=(
                Position(
                    position_id="phantom-1",
                    strategy_id="UNKNOWN",
                    symbol="EURUSD",
                    side=Side.LONG,
                    lots=1.0,
                    entry_price=1.10,
                    stop_price=1.09,
                    opened_at=datetime(2026, 6, 1, 8, 0, tzinfo=UTC),
                ),
            ),
            open_orders=(),
            equity_usd=9_000.0,
        )
    )
    pipe = ApexPipeline(
        cfg,
        broker_profile=_test_profile(),
        strategy_registry=_registry_with(
            _DeterministicSignalStrategy("STRAT_EURUSD_H4", "EURUSD", direction=0)
        ),
        broker_snapshot_provider=bad_snap,
        alert_dispatcher=alerts,
    )
    rep = pipe.step({"EURUSD": _make_bars("EURUSD", 20)}, skip_staleness_check=True)
    assert rep.reconciliation_ok is False
    assert rep.halted is True
    assert pipe.kill_switch.status().global_halted is True
    assert len(rep.reconciliation_discrepancies) >= 1


@pytest.mark.integration
def test_e2e_restart_recovery_from_persisted_state(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    strat = _DeterministicSignalStrategy("STRAT_EURUSD_H4", "EURUSD")
    pipe1 = ApexPipeline(
        cfg, broker_profile=_test_profile(), strategy_registry=_registry_with(strat)
    )
    bars = _make_bars("EURUSD", 20)
    rep0 = pipe1.step({"EURUSD": bars[:17]}, skip_staleness_check=True)
    assert len(rep0.orders_submitted) == 1
    assert len(rep0.fills) == 0
    rep1 = pipe1.step({"EURUSD": bars[:18]}, skip_staleness_check=True)
    assert len(rep1.fills) == 1
    open_before = pipe1.oms.list_positions()
    assert len(open_before) == 1

    # Construct brand-new pipeline pointing at the same state_dir (simulating restart)
    pipe2 = ApexPipeline(
        cfg, broker_profile=_test_profile(), strategy_registry=_registry_with(strat)
    )
    assert len(pipe2.oms.list_positions()) == 1
    assert pipe2.oms.list_positions()[0].position_id == open_before[0].position_id
    rep2 = pipe2.step({"EURUSD": bars}, skip_staleness_check=True)
    assert rep2.reconciliation_ok is True
    assert verify_ledger_file(tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").valid


@pytest.mark.integration
def test_e2e_ipc_risk_authority_mode(tmp_path: Path) -> None:
    sock = tmp_path / "risk.sock"
    profile = _test_profile()
    signing_key = b"ipc-e2e-shared-signing-key-32b!!"
    server_auth = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=profile,
        kill_switch=FileKillSwitch(tmp_path / "server_ks.json"),
        authority_id="apex-risk-authority-v1",
        signing_key=signing_key,
    )
    server = RiskAuthorityServer(server_auth, sock)
    server.start_background()
    try:
        cfg = _make_config(tmp_path, risk_mode="ipc", ipc_socket=sock)
        pipe = ApexPipeline(
            cfg,
            broker_profile=profile,
            strategy_registry=_registry_with(
                _DeterministicSignalStrategy("STRAT_EURUSD_H4", "EURUSD")
            ),
            signing_key=signing_key,
        )
        ipc_bars = _make_bars("EURUSD", 20)
        rep = pipe.step({"EURUSD": ipc_bars[:19]}, skip_staleness_check=True)
        assert len(rep.risk_decisions) == 1
        assert rep.risk_decisions[0].is_approved is True
        assert len(rep.orders_submitted) == 1
        assert len(rep.fills) == 0
        rep_fill = pipe.step({"EURUSD": ipc_bars}, skip_staleness_check=True)
        assert len(rep_fill.fills) == 1
    finally:
        server.stop()


@pytest.mark.unit
def test_xauusd_h4_weekend_boundary_session_schedule_fix() -> None:
    # Friday 22:00 UTC and Sunday 20:00 UTC H4 bars are valid on Exness XAUUSD
    fri_22 = datetime(2026, 6, 5, 22, 0, tzinfo=UTC)
    sun_20 = datetime(2026, 6, 7, 20, 0, tzinfo=UTC)
    sat_12 = datetime(2026, 6, 6, 12, 0, tzinfo=UTC)
    sun_08 = datetime(2026, 6, 7, 8, 0, tzinfo=UTC)

    assert is_bar_in_session(
        "XAUUSD", fri_22, bar_duration_hours=4.0, schedule=EXNESS_METALS_SCHEDULE
    )
    assert is_bar_in_session(
        "XAUUSD", sun_20, bar_duration_hours=4.0, schedule=EXNESS_METALS_SCHEDULE
    )
    assert not is_bar_in_session(
        "XAUUSD", sat_12, bar_duration_hours=4.0, schedule=EXNESS_METALS_SCHEDULE
    )
    assert not is_bar_in_session(
        "XAUUSD", sun_08, bar_duration_hours=4.0, schedule=EXNESS_METALS_SCHEDULE
    )

    # Verify RealisticExecutionSimulator fills XAUUSD H4 on Fri 22:00 and Sun 20:00
    profile = _test_profile()
    xau_sim = InstrumentSimSpec.from_symbol_spec(
        profile.symbols["XAUUSD"], broker_name="Exness"
    )
    sim = RealisticExecutionSimulator(
        SimulationConfig(seed=7), specs={"XAUUSD": xau_sim}
    )
    for ts in (fri_22, sun_20):
        bar = Bar(
            symbol="XAUUSD",
            timeframe=Timeframe.H4,
            timestamp=ts,
            open=2500.0,
            high=2510.0,
            low=2495.0,
            close=2505.0,
        )
        order = Order(
            order_id=f"ord-{ts.isoformat()}",
            intent_id="int-1",
            risk_decision_id="dec-1",
            symbol="XAUUSD",
            side=Side.LONG,
            order_type=OrderType.MARKET,
            lots=0.10,
            status=OrderStatus.PENDING,
            created_at=ts,
        )
        res = sim.simulate_order(order, [bar])
        assert res.order.status is OrderStatus.FILLED

    # Saturday still rejected
    sat_bar = Bar(
        symbol="XAUUSD",
        timeframe=Timeframe.H4,
        timestamp=sat_12,
        open=2500.0,
        high=2510.0,
        low=2495.0,
        close=2505.0,
    )
    sat_ord = Order(
        order_id="ord-sat",
        intent_id="int-sat",
        risk_decision_id="dec-sat",
        symbol="XAUUSD",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.10,
        status=OrderStatus.PENDING,
        created_at=sat_12,
    )
    assert sim.simulate_order(sat_ord, [sat_bar]).order.status is OrderStatus.REJECTED


@pytest.mark.failure
def test_runtime_refuses_live_enabled_mode(tmp_path: Path) -> None:
    cfg = RuntimeConfig(
        environment=Environment.DEMO,
        execution_safety=ExecutionSafetyConfig(
            live_broker_enabled=True,
            owner_authorization_ref="TEST-ONLY",
        ),
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=(
            BookRuntimeConfig(
                book_id="B1",
                strategy_id="T09_BTC_H4_CENT",
                symbol="EURUSD",
                timeframe=Timeframe.H4,
            ),
        ),
    )
    with pytest.raises(ExecutionInterlockError, match="LIVE_BROKER"):
        ApexPipeline(cfg, broker_profile=_test_profile())


@pytest.mark.integration
def test_cli_run_shadow_and_replay_on_fixture_yaml(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Write a small JSONL bar fixture for BTCUSD H4
    bars_path = tmp_path / "btcusd_h4.jsonl"
    t0 = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    with bars_path.open("w", encoding="utf-8") as fh:
        for i in range(40):
            ts = t0 + timedelta(hours=4 * i)
            px = 60_000.0 + i * 100.0
            fh.write(
                json.dumps(
                    {
                        "ts": ts.isoformat(),
                        "open": px,
                        "high": px + 150.0,
                        "low": px - 100.0,
                        "close": px + 80.0,
                        "volume": 50.0,
                    }
                )
                + "\n"
            )

    cfg_path = tmp_path / "runtime.yaml"
    cfg_data = {
        "schema_version": "1.0",
        "environment": "shadow",
        "initial_equity_usd": 500.0,
        "broker_profile": "exness-standard-cent",
        "monitoring": {"state_dir": str(tmp_path / "state")},
        "books": [
            {
                "book_id": "T09_BTC_H4_CENT",
                "strategy_id": "T09_BTC_H4_CENT",
                "symbol": "BTCUSD",
                "timeframe": "H4",
                "broker_profile": "exness-standard-cent",
                "priority": 1,
                "slot_risk_pct": 0.005,
                "data_source": "historical",
                "data_path": str(bars_path),
            }
        ],
    }
    cfg_path.write_text(yaml.safe_dump(cfg_data), encoding="utf-8")
    loaded = load_runtime_config(cfg_path)
    assert loaded.books[0].book_id == "T09_BTC_H4_CENT"

    assert cli_main(["run-shadow", "--config", str(cfg_path), "--once"]) == 0
    out_shadow = json.loads(capsys.readouterr().out)
    assert out_shadow["cycles_run"] == 1
    assert out_shadow["reconciliation_ok"] is True

    assert (
        cli_main(
            [
                "replay",
                "--config",
                str(cfg_path),
                "--from",
                "2026-06-02",
                "--to",
                "2026-06-07",
            ]
        )
        == 0
    )
    out_replay = json.loads(capsys.readouterr().out)
    assert out_replay["cycles_run"] > 0
    assert out_replay["reconciliation_failures"] == 0

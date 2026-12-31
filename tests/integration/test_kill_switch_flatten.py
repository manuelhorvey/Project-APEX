"""Regression tests for Phase 8 finding P8-H3: kill-switch --flatten."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import MappingProxyType

import pytest

from apex.brokers import BrokerProfile, SymbolSpec
from apex.cli.main import main as cli_main
from apex.config import Environment, RiskLimitsConfig
from apex.domain import (
    ApexError,
    AssetClass,
    Bar,
    Fill,
    Instrument,
    Order,
    Position,
    Side,
    Signal,
    Timeframe,
)
from apex.execution import (
    JsonOmsStateStore,
    OmsSnapshot,
    flatten_persisted_oms_positions,
)
from apex.governance import LifecycleStatus
from apex.monitoring.ledger import verify_ledger_file
from apex.runtime import (
    ApexPipeline,
    BookRuntimeConfig,
    MonitoringRuntimeConfig,
    RiskRuntimeConfig,
    RuntimeConfig,
    SimulationRuntimeConfig,
)
from apex.runtime.config import CalendarRuntimeConfig
from apex.strategies import (
    InMemoryStrategyRegistry,
    StrategyContext,
    StrategyMetadata,
)


class _AlwaysLongStrategy:
    def __init__(self, strategy_id: str, symbol: str) -> None:
        self._meta = StrategyMetadata(
            strategy_id=strategy_id,
            name=strategy_id,
            version="1.0.0",
            symbols=(symbol,),
            timeframe=Timeframe.H4,
            status=LifecycleStatus.SHADOW,
            code_hash="p8-h3",
        )

    @property
    def metadata(self) -> StrategyMetadata:
        return self._meta

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        if not context.bars:
            return None
        last = context.bars[-1]
        return Signal(
            strategy_id=self._meta.strategy_id,
            symbol=context.symbol,
            timeframe=self._meta.timeframe,
            timestamp=last.timestamp,
            direction=1,
            strength=1.0,
            stop_distance=0.0050,
            target_distance=0.0150,
            tag="p8-h3",
        )


def _profile() -> BrokerProfile:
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
        max_lot=10.0,
    )
    return BrokerProfile(
        profile_id="test-exness",
        broker_name="Exness",
        account_type="standard",
        account_currency="USD",
        leverage=100,
        symbols=MappingProxyType({"EURUSD": eur}),
    )


def _bars(n: int = 25) -> list[Bar]:
    t0 = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    bars: list[Bar] = []
    px = 1.1000
    for i in range(n):
        ts = t0 + timedelta(hours=4 * i)
        while ts.weekday() == 5 or (ts.weekday() == 6 and ts.hour < 21):
            ts += timedelta(hours=4)
        close = px + 0.0005 * (1 if i % 2 == 0 else -1)
        bars.append(
            Bar(
                symbol="EURUSD",
                timeframe=Timeframe.H4,
                timestamp=ts,
                open=px,
                high=max(px, close) + 0.0010,
                low=min(px, close) - 0.0010,
                close=close,
                volume=100.0,
            )
        )
        px = close
    return bars


def _pipeline(tmp_path: Path) -> ApexPipeline:
    cfg = RuntimeConfig(
        # These historical scenarios test other behaviour without a calendar.
        calendar=CalendarRuntimeConfig(enabled=False),
        environment=Environment.SHADOW,
        initial_equity_usd=10_000.0,
        broker_profile="test-exness",
        risk=RiskRuntimeConfig(limits=RiskLimitsConfig()),
        simulation=SimulationRuntimeConfig(seed=42, enforce_market_hours=True),
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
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
    registry = InMemoryStrategyRegistry()
    registry.register(_AlwaysLongStrategy("STRAT_EURUSD_H4", "EURUSD"))
    return ApexPipeline(
        cfg,
        broker_profile=_profile(),
        strategy_registry=registry,
    )


@pytest.mark.integration
def test_cli_kill_switch_flatten_closes_recorded_positions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pipe = _pipeline(tmp_path)
    bars = _bars(26)
    pipe.step({"EURUSD": bars[:25]}, skip_staleness_check=True)
    report = pipe.step({"EURUSD": bars}, skip_staleness_check=True)
    assert report.fills
    assert len(pipe.oms.list_positions()) == 1

    shadow = tmp_path / "state"
    oms_before = JsonOmsStateStore(shadow / "oms_state.json").load()
    assert len(oms_before.positions) == 1

    assert (
        cli_main(
            [
                "kill-switch",
                "engage",
                "--shadow-dir",
                str(shadow),
                "--reason",
                "p8-h3 flatten drill",
                "--flatten",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["kill_switch"]["global_halted"] is True
    flatten = payload["flatten"]
    assert flatten["requested"] is True
    assert flatten["execution_mode"] == "SIMULATED"
    assert flatten["live_broker_unlocked"] is False
    assert flatten["positions_flattened"] == 1
    assert flatten["remaining_positions"] == 0
    assert flatten["oms_audit_written"] is True
    assert "hard-locked" in flatten["live_broker_report"]

    oms_after = JsonOmsStateStore(shadow / "oms_state.json").load()
    assert oms_after.positions == ()
    assert oms_after.audit_events[-1].event_type == "POSITIONS_FLATTENED"

    ks = json.loads((shadow / "controls" / "kill_switch.json").read_text())
    assert ks["active"] is True
    assert ks["flatten_paper_positions"] is True

    portfolio = shadow / "ledgers" / "PORTFOLIO.jsonl"
    assert verify_ledger_file(portfolio).valid
    records = [
        json.loads(line)
        for line in portfolio.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert any(rec.get("record_type") == "kill_switch_flatten" for rec in records)

    restarted = _pipeline(tmp_path)
    assert restarted.oms.list_positions() == ()


@pytest.mark.integration
def test_pipeline_cycle_honours_flatten_flag(tmp_path: Path) -> None:
    pipe = _pipeline(tmp_path)
    bars = _bars(27)
    pipe.step({"EURUSD": bars[:24]}, skip_staleness_check=True)
    pipe.step({"EURUSD": bars[:25]}, skip_staleness_check=True)
    assert len(pipe.oms.list_positions()) == 1
    assert len(pipe.broker.fetch_open_positions()) == 1

    shadow = tmp_path / "state"
    assert (
        cli_main(
            [
                "kill-switch",
                "engage",
                "--shadow-dir",
                str(shadow),
                "--reason",
                "flatten running pipeline",
                "--flatten",
            ]
        )
        == 0
    )
    # CLI flatten clears persisted OMS state; the next cycle must also flatten
    # any in-memory simulated positions still held by the running pipeline.
    follow = pipe.step({"EURUSD": _bars(26)}, skip_staleness_check=True)
    assert follow.halted is True
    assert pipe.oms.list_positions() == ()
    assert pipe.broker.fetch_open_positions() == ()


@pytest.mark.failure
def test_flatten_refuses_corrupt_oms_state(tmp_path: Path) -> None:
    shadow = tmp_path / "shadow"
    (shadow / "controls").mkdir(parents=True)
    oms_path = shadow / "oms_state.json"
    oms_path.write_text("{broken", encoding="utf-8")
    with pytest.raises(ApexError, match="fail-closed"):
        flatten_persisted_oms_positions(oms_path, reason="corrupt")

    assert (
        cli_main(
            [
                "kill-switch",
                "engage",
                "--shadow-dir",
                str(shadow),
                "--reason",
                "corrupt oms",
                "--flatten",
            ]
        )
        == 1
    )
    assert oms_path.read_text(encoding="utf-8") == "{broken"


@pytest.mark.failure
def test_flatten_refuses_tampered_oms_audit_chain(tmp_path: Path) -> None:
    pipe = _pipeline(tmp_path)
    bars = _bars(26)
    pipe.step({"EURUSD": bars[:25]}, skip_staleness_check=True)
    pipe.step({"EURUSD": bars}, skip_staleness_check=True)
    oms_path = tmp_path / "state" / "oms_state.json"
    payload = json.loads(oms_path.read_text(encoding="utf-8"))
    payload["audit_events"][0]["event_hash"] = "f" * 64
    oms_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ApexError, match="audit chain invalid"):
        flatten_persisted_oms_positions(oms_path, reason="tampered")
    reloaded = json.loads(oms_path.read_text(encoding="utf-8"))
    assert reloaded["positions"]


@pytest.mark.unit
def test_flatten_persisted_oms_positions_noop_when_empty(tmp_path: Path) -> None:
    oms_path = tmp_path / "oms_state.json"
    JsonOmsStateStore(oms_path).save(OmsSnapshot())
    report = flatten_persisted_oms_positions(oms_path, reason="empty")
    assert report.positions_flattened == ()
    assert report.audit_event_written is False


@pytest.mark.failure
def test_cli_flatten_refuses_when_live_broker_enabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shadow = tmp_path / "shadow"
    shadow.mkdir()
    monkeypatch.setenv("APEX_EXECUTION_SAFETY__LIVE_BROKER_ENABLED", "true")
    assert (
        cli_main(
            [
                "kill-switch",
                "engage",
                "--shadow-dir",
                str(shadow),
                "--reason",
                "live flatten refuse",
                "--flatten",
            ]
        )
        == 1
    )


@pytest.mark.unit
def test_flatten_persisted_oms_positions_noop_when_missing(tmp_path: Path) -> None:
    report = flatten_persisted_oms_positions(
        tmp_path / "missing.json", reason="no state"
    )
    assert report.positions_flattened == ()
    assert report.remaining_positions == 0
    assert report.audit_event_written is False


@pytest.mark.unit
def test_oms_flatten_all_positions_writes_audit(tmp_path: Path) -> None:
    from apex.execution import DefaultOrderManagementSystem, RiskDecisionVerifier

    store = JsonOmsStateStore(tmp_path / "oms.json")
    verifier = RiskDecisionVerifier(b"flatten-test-signing-key-32byte")
    oms = DefaultOrderManagementSystem(
        broker=_NoopBroker(),
        verifier=verifier,
        store=store,
    )
    pos = Position(
        position_id="T09:EURUSD",
        strategy_id="T09",
        symbol="EURUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=1.10,
        opened_at=datetime(2026, 6, 1, tzinfo=UTC),
        stop_price=1.09,
    )
    oms._positions[pos.position_id] = pos
    oms._persist()
    flattened = oms.flatten_all_positions(reason="unit")
    assert len(flattened) == 1
    assert oms.list_positions() == ()
    assert oms.audit_events()[-1].event_type == "POSITIONS_FLATTENED"
    reloaded = JsonOmsStateStore(tmp_path / "oms.json").load()
    assert reloaded.positions == ()


class _NoopBroker:
    def submit_order(self, order: Order) -> Order:
        return order

    def cancel_order(self, order_id: str) -> Order:
        raise AssertionError(f"cancel_order should not run: {order_id}")

    def fetch_fills(self, order_id: str) -> tuple[Fill, ...]:
        return ()

    def fetch_open_positions(self) -> tuple[Position, ...]:
        return ()

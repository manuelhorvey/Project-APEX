"""Tier-0 safety and dual-run parity regression tests.

Covers FM-02, FM-03, FM-04, FM-09, FM-11, FM-12, FM-13, close-intent
INVALID_STOP, fill-driven realised PnL booking, and JPY simulated-broker
slippage FX conversion. Live execution and trade management stay default OFF
unless a test enables trade management explicitly.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import Literal

import pytest

from apex.brokers import BrokerProfile, SymbolSpec
from apex.config import Environment, RiskLimitsConfig
from apex.data import (
    DQ_DUPLICATE_TIMESTAMPS,
    DQ_OUT_OF_ORDER,
    FailClosedDataQualityGate,
)
from apex.domain import (
    AssetClass,
    Bar,
    BrokerError,
    Fill,
    Instrument,
    OrderIntent,
    OrderType,
    Position,
    RiskVetoError,
    Side,
    Signal,
    Timeframe,
)
from apex.governance import LifecycleStatus
from apex.monitoring.ledger import verify_ledger_file
from apex.portfolio import EqualWeightPortfolioConstructor, PortfolioState, SlotSpec
from apex.risk import IndependentRiskAuthority
from apex.risk.kill_switch import FileKillSwitch
from apex.runtime import (
    ApexPipeline,
    BookRuntimeConfig,
    MonitoringRuntimeConfig,
    RiskRuntimeConfig,
    RuntimeConfig,
    SimulationRuntimeConfig,
)
from apex.runtime.config import CalendarRuntimeConfig
from apex.selection import EqualWeightSelector
from apex.simulation.broker_adapter import LocalSimulatedBrokerAdapter
from apex.simulation.models import InstrumentSimSpec
from apex.simulation.simulator import RealisticExecutionSimulator
from apex.strategies import (
    InMemoryStrategyRegistry,
    StrategyContext,
    StrategyMetadata,
)
from apex.trade_management import FAILSAFE_EVENT_ID

NOW = datetime(2026, 6, 16, 12, 0, tzinfo=UTC)


class _FlipSignalStrategy:
    """Emit LONG then SHORT on configured timestamps."""

    def __init__(
        self,
        strategy_id: str,
        symbol: str,
        *,
        long_on: set[datetime],
        short_on: set[datetime],
        flat_on: set[datetime] | None = None,
        stop_distance: float,
        target_distance: float,
        timeframe: Timeframe = Timeframe.H4,
    ) -> None:
        self._meta = StrategyMetadata(
            strategy_id=strategy_id,
            name=strategy_id,
            version="1.0.0",
            symbols=(symbol,),
            timeframe=timeframe,
            status=LifecycleStatus.SHADOW,
            code_hash="tier0-hash",
        )
        self._long_on = {ts.astimezone(UTC) for ts in long_on}
        self._short_on = {ts.astimezone(UTC) for ts in short_on}
        self._flat_on = {ts.astimezone(UTC) for ts in (flat_on or set())}
        self._stop_distance = stop_distance
        self._target_distance = target_distance

    @property
    def metadata(self) -> StrategyMetadata:
        return self._meta

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        if not context.bars:
            return None
        last = context.bars[-1]
        ts = last.timestamp.astimezone(UTC)
        if ts in self._long_on:
            direction = 1
        elif ts in self._short_on:
            direction = -1
        elif ts in self._flat_on:
            direction = 0
        else:
            return None
        return Signal(
            strategy_id=self._meta.strategy_id,
            symbol=context.symbol,
            timeframe=self._meta.timeframe,
            timestamp=last.timestamp,
            direction=direction,
            strength=1.0,
            stop_distance=self._stop_distance,
            target_distance=self._target_distance,
            tag="tier0",
        )


class _AlwaysLongStrategy(_FlipSignalStrategy):
    def __init__(
        self,
        strategy_id: str,
        symbol: str,
        *,
        stop_distance: float,
        target_distance: float,
    ) -> None:
        super().__init__(
            strategy_id,
            symbol,
            long_on=set(),
            short_on=set(),
            stop_distance=stop_distance,
            target_distance=target_distance,
            flat_on=set(),
        )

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
            stop_distance=self._stop_distance,
            target_distance=self._target_distance,
            tag="tier0",
        )


def _bar(
    ts: datetime,
    *,
    symbol: str = "EURUSD",
    price: float = 1.1000,
    timeframe: Timeframe = Timeframe.H4,
) -> Bar:
    return Bar(
        symbol=symbol,
        timeframe=timeframe,
        timestamp=ts,
        open=price,
        high=price + 0.0010,
        low=price - 0.0010,
        close=price,
        volume=100.0,
    )


def _weekday_h4(n: int, start: datetime) -> list[datetime]:
    stamps: list[datetime] = []
    ts = start
    while len(stamps) < n:
        if ts.weekday() < 5:
            stamps.append(ts)
        ts += timedelta(hours=4)
    return stamps


def _series(
    symbol: str,
    stamps: list[datetime],
    *,
    base: float,
    step: float = 0.0004,
    wick: float = 0.0010,
) -> list[Bar]:
    bars: list[Bar] = []
    px = base
    for ts in stamps:
        close_px = px + step
        bars.append(
            Bar(
                symbol=symbol,
                timeframe=Timeframe.H4,
                timestamp=ts,
                open=px,
                high=max(px, close_px) + wick,
                low=min(px, close_px) - wick,
                close=close_px,
                volume=100.0,
            )
        )
        px = close_px
    return bars


def _eur_profile() -> BrokerProfile:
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


def _nzdjpy_profile() -> BrokerProfile:
    nzd = SymbolSpec(
        canonical_symbol="NZDJPY",
        broker_symbol="NZDJPY",
        instrument=Instrument(
            symbol="NZDJPY",
            asset_class=AssetClass.FX,
            base_currency="NZD",
            quote_currency="JPY",
            pip_size=0.01,
            contract_size=100_000.0,
            min_lot=0.01,
            lot_step=0.01,
        ),
        typical_spread_pips=1.5,
        stops_level_points=10,
        point_size=0.001,
        max_lot=50.0,
    )
    usdjpy = SymbolSpec(
        canonical_symbol="USDJPY",
        broker_symbol="USDJPY",
        instrument=Instrument(
            symbol="USDJPY",
            asset_class=AssetClass.FX,
            base_currency="USD",
            quote_currency="JPY",
            pip_size=0.01,
            contract_size=100_000.0,
            min_lot=0.01,
            lot_step=0.01,
        ),
        typical_spread_pips=1.0,
        stops_level_points=10,
        point_size=0.001,
        max_lot=50.0,
    )
    return BrokerProfile(
        profile_id="test-nzdjpy",
        broker_name="Exness",
        account_type="standard",
        account_currency="USD",
        leverage=100,
        symbols=MappingProxyType({"NZDJPY": nzd, "USDJPY": usdjpy}),
    )


def _btc_profile() -> BrokerProfile:
    btc = SymbolSpec(
        canonical_symbol="BTCUSD",
        broker_symbol="BTCUSD",
        instrument=Instrument(
            symbol="BTCUSD",
            asset_class=AssetClass.CRYPTO,
            base_currency="BTC",
            quote_currency="USD",
            pip_size=0.01,
            contract_size=1.0,
            min_lot=0.01,
            lot_step=0.01,
        ),
        typical_spread_pips=10.0,
        stops_level_points=0,
        point_size=0.01,
        max_lot=10.0,
    )
    return BrokerProfile(
        profile_id="test-btc",
        broker_name="Exness",
        account_type="standard-cent",
        account_currency="USD",
        leverage=100,
        symbols=MappingProxyType({"BTCUSD": btc}),
    )


def _runtime_config(
    tmp_path: Path,
    *,
    book_id: str,
    strategy_id: str,
    symbol: str,
    calendar: CalendarRuntimeConfig | None = None,
    trade_management_enabled: bool = False,
    risk_mode: Literal["in_process", "ipc"] = "in_process",
    ipc_socket_path: str | None = None,
    fx_symbol: str | None = None,
    equity: float = 10_000.0,
) -> RuntimeConfig:
    return RuntimeConfig(
        environment=Environment.SHADOW,
        initial_equity_usd=equity,
        broker_profile="test-exness",
        trade_management_enabled=trade_management_enabled,
        calendar=(
            calendar if calendar is not None else CalendarRuntimeConfig(enabled=False)
        ),
        risk=RiskRuntimeConfig(
            mode=risk_mode,
            ipc_socket_path=ipc_socket_path,
            limits=RiskLimitsConfig(),
        ),
        simulation=SimulationRuntimeConfig(seed=42, enforce_market_hours=False),
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=(
            BookRuntimeConfig(
                book_id=book_id,
                strategy_id=strategy_id,
                symbol=symbol,
                timeframe=Timeframe.H4,
                broker_profile="test-exness",
                priority=1,
                slot_risk_pct=0.01,
                fx_symbol=fx_symbol,
            ),
        ),
    )


def _write_calendar(
    path: Path,
    *,
    refreshed_at: datetime,
    scheduled_at: datetime,
) -> Path:
    payload = {
        "schema_version": "1.0.0",
        "source_id": "test-tier0-snapshot",
        "refreshed_at": refreshed_at.isoformat(),
        "events": [
            {
                "event_id": "test-usd-high-tier0-001",
                "title": "TEST_USD_HIGH_IMPACT",
                "currency": "USD",
                "impact": "HIGH",
                "scheduled_at": scheduled_at.isoformat(),
                "category": "NFP",
                "country": "US",
            }
        ],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


@pytest.mark.failure
def test_fm02_duplicate_and_out_of_order_bars_are_rejected() -> None:
    gate = FailClosedDataQualityGate()
    t0 = datetime(2026, 6, 16, 10, 0, tzinfo=UTC)
    healthy = [_bar(t0 + timedelta(hours=i), symbol="BTCUSD") for i in range(4)]
    now = t0 + timedelta(hours=4, minutes=5)
    ok = gate.evaluate(healthy, now, symbol="BTCUSD", timeframe=Timeframe.H4)
    assert ok.is_healthy is True

    duplicated = [*healthy, healthy[-1]]
    dup = gate.evaluate(duplicated, now, symbol="BTCUSD", timeframe=Timeframe.H4)
    assert dup.is_healthy is False
    assert DQ_DUPLICATE_TIMESTAMPS in dup.reasons

    shuffled = [healthy[0], healthy[2], healthy[1], healthy[3]]
    ooo = gate.evaluate(shuffled, now, symbol="BTCUSD", timeframe=Timeframe.H4)
    assert ooo.is_healthy is False
    assert DQ_OUT_OF_ORDER in ooo.reasons

    fri = datetime(2026, 6, 12, 20, 0, tzinfo=UTC)
    sun = datetime(2026, 6, 14, 22, 0, tzinfo=UTC)
    weekend = [
        _bar(fri, symbol="EURUSD"),
        _bar(sun, symbol="EURUSD"),
    ]
    weekend_report = gate.evaluate(
        weekend, sun + timedelta(hours=1, minutes=5), timeframe=Timeframe.H4
    )
    assert weekend_report.is_healthy is True


@pytest.mark.failure
def test_fm13_calendar_failsafe_independent_of_trade_management(
    tmp_path: Path,
) -> None:
    stamps = _weekday_h4(24, datetime(2026, 6, 1, 0, 0, tzinfo=UTC))
    bars = _series("EURUSD", stamps, base=1.1000)
    snapshot = _write_calendar(
        tmp_path / "calendar.json",
        refreshed_at=bars[-1].timestamp,
        scheduled_at=bars[-1].timestamp,
    )
    cfg = _runtime_config(
        tmp_path,
        book_id="BOOK_EURUSD_H4",
        strategy_id="STRAT_EURUSD_H4",
        symbol="EURUSD",
        trade_management_enabled=False,
        calendar=CalendarRuntimeConfig(
            snapshot_path=str(snapshot),
            snapshot_format="json",
        ),
    )
    registry = InMemoryStrategyRegistry()
    registry.register(
        _AlwaysLongStrategy(
            "STRAT_EURUSD_H4",
            "EURUSD",
            stop_distance=0.0050,
            target_distance=0.0150,
        )
    )
    pipe = ApexPipeline(cfg, broker_profile=_eur_profile(), strategy_registry=registry)
    assert cfg.trade_management_enabled is False
    assert pipe._trade_manager is None
    report = pipe.step({"EURUSD": bars}, skip_staleness_check=True)
    assert report.orders_submitted == ()
    assert pipe.oms.list_positions() == ()
    ledger = (tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").read_text(
        encoding="utf-8"
    )
    assert "calendar_entry_block" in ledger
    assert verify_ledger_file(tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").valid


@pytest.mark.failure
def test_fm13_missing_calendar_raise_halts_without_trade_management(
    tmp_path: Path,
) -> None:
    stamps = _weekday_h4(24, datetime(2026, 6, 1, 0, 0, tzinfo=UTC))
    bars = _series("EURUSD", stamps, base=1.1000)
    cfg = _runtime_config(
        tmp_path,
        book_id="BOOK_EURUSD_H4",
        strategy_id="STRAT_EURUSD_H4",
        symbol="EURUSD",
        trade_management_enabled=False,
        calendar=CalendarRuntimeConfig(
            snapshot_path=str(tmp_path / "missing.json"),
            snapshot_format="json",
            fail_safe_mode="RAISE",
        ),
    )
    registry = InMemoryStrategyRegistry()
    registry.register(
        _AlwaysLongStrategy(
            "STRAT_EURUSD_H4",
            "EURUSD",
            stop_distance=0.0050,
            target_distance=0.0150,
        )
    )
    pipe = ApexPipeline(cfg, broker_profile=_eur_profile(), strategy_registry=registry)
    report = pipe.step({"EURUSD": bars[:20]}, skip_staleness_check=True)
    assert report.halted is True
    assert pipe.kill_switch.status().global_halted is True
    assert report.orders_submitted == ()
    ledger = (tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").read_text(
        encoding="utf-8"
    )
    assert "calendar_failsafe_halt" in ledger
    assert "CALENDAR_FAILSAFE" in ledger
    assert FAILSAFE_EVENT_ID == "CALENDAR_FAILSAFE"


@pytest.mark.failure
def test_fm13_stale_calendar_treat_as_active_blocks_entries(
    tmp_path: Path,
) -> None:
    stamps = _weekday_h4(24, datetime(2026, 6, 1, 0, 0, tzinfo=UTC))
    bars = _series("EURUSD", stamps, base=1.1000)
    stale = _write_calendar(
        tmp_path / "stale.json",
        refreshed_at=bars[0].timestamp - timedelta(hours=12),
        scheduled_at=bars[-1].timestamp,
    )
    cfg = _runtime_config(
        tmp_path,
        book_id="BOOK_EURUSD_H4",
        strategy_id="STRAT_EURUSD_H4",
        symbol="EURUSD",
        trade_management_enabled=False,
        calendar=CalendarRuntimeConfig(
            snapshot_path=str(stale),
            snapshot_format="json",
            fail_safe_mode="TREAT_AS_ACTIVE",
            stale_after_seconds=21600.0,
        ),
    )
    registry = InMemoryStrategyRegistry()
    registry.register(
        _AlwaysLongStrategy(
            "STRAT_EURUSD_H4",
            "EURUSD",
            stop_distance=0.0050,
            target_distance=0.0150,
        )
    )
    pipe = ApexPipeline(cfg, broker_profile=_eur_profile(), strategy_registry=registry)
    report = pipe.step({"EURUSD": bars[:20]}, skip_staleness_check=True)
    assert report.orders_submitted == ()
    ledger = (tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").read_text(
        encoding="utf-8"
    )
    assert "calendar_failsafe" in ledger
    assert FAILSAFE_EVENT_ID in ledger


@pytest.mark.failure
def test_fm03_broker_error_returns_cycle_report(tmp_path: Path) -> None:
    stamps = _weekday_h4(24, datetime(2026, 6, 1, 0, 0, tzinfo=UTC))
    bars = _series("EURUSD", stamps, base=1.1000)
    cfg = _runtime_config(
        tmp_path,
        book_id="BOOK_EURUSD_H4",
        strategy_id="STRAT_EURUSD_H4",
        symbol="EURUSD",
    )
    registry = InMemoryStrategyRegistry()
    registry.register(
        _AlwaysLongStrategy(
            "STRAT_EURUSD_H4",
            "EURUSD",
            stop_distance=0.0050,
            target_distance=0.0150,
        )
    )
    pipe = ApexPipeline(cfg, broker_profile=_eur_profile(), strategy_registry=registry)
    pipe.broker.fail_next_submit = True
    report = pipe.step({"EURUSD": bars[:20]}, skip_staleness_check=True)
    assert report.reconciliation_ok is True
    assert report.orders_submitted == ()
    ledger = (tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").read_text(
        encoding="utf-8"
    )
    assert "broker_incident" in ledger
    assert verify_ledger_file(tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").valid


@pytest.mark.failure
def test_fm09_risk_ipc_outage_engages_kill_switch(tmp_path: Path) -> None:
    stamps = _weekday_h4(24, datetime(2026, 6, 1, 0, 0, tzinfo=UTC))
    bars = _series("EURUSD", stamps, base=1.1000)
    cfg = _runtime_config(
        tmp_path,
        book_id="BOOK_EURUSD_H4",
        strategy_id="STRAT_EURUSD_H4",
        symbol="EURUSD",
        risk_mode="ipc",
        ipc_socket_path=str(tmp_path / "missing-risk.sock"),
    )
    registry = InMemoryStrategyRegistry()
    registry.register(
        _AlwaysLongStrategy(
            "STRAT_EURUSD_H4",
            "EURUSD",
            stop_distance=0.0050,
            target_distance=0.0150,
        )
    )
    pipe = ApexPipeline(cfg, broker_profile=_eur_profile(), strategy_registry=registry)
    report = pipe.step({"EURUSD": bars[:20]}, skip_staleness_check=True)
    assert report.halted is True
    assert report.orders_submitted == ()
    assert pipe.kill_switch.status().global_halted is True
    ledger = (tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").read_text(
        encoding="utf-8"
    )
    assert "risk_authority_incident" in ledger
    assert verify_ledger_file(tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").valid


@pytest.mark.failure
def test_fm04_failed_broker_stop_modify_is_escalated(tmp_path: Path) -> None:
    stamps = _weekday_h4(28, datetime(2026, 6, 1, 0, 0, tzinfo=UTC))
    bars = _series("EURUSD", stamps, base=1.1000, step=0.0020, wick=0.0005)
    cfg = _runtime_config(
        tmp_path,
        book_id="BOOK_EURUSD_H4",
        strategy_id="STRAT_EURUSD_H4",
        symbol="EURUSD",
        trade_management_enabled=True,
        equity=10_000.0,
    )
    registry = InMemoryStrategyRegistry()
    registry.register(
        _AlwaysLongStrategy(
            "STRAT_EURUSD_H4",
            "EURUSD",
            stop_distance=0.0050,
            target_distance=0.0200,
        )
    )
    pipe = ApexPipeline(cfg, broker_profile=_eur_profile(), strategy_registry=registry)
    pipe.step({"EURUSD": bars[:19]}, skip_staleness_check=True)
    entry = pipe.step({"EURUSD": bars[:20]}, skip_staleness_check=True)
    assert entry.fills
    pos = pipe.oms.list_positions()[0]
    from apex.domain import RiskVerdict
    from apex.runtime.trade_management import ApprovedManagementAction
    from apex.trade_management import (
        ManagementAction,
        ManagementProposal,
        ModificationDecision,
    )

    action = ApprovedManagementAction(
        proposal=ManagementProposal(
            proposal_id="p-fail",
            position_id=pos.position_id,
            strategy_id=pos.strategy_id,
            symbol=pos.symbol,
            action=ManagementAction.MOVE_STOP,
            requested_stop=pos.entry_price,
            requested_target=None,
            close_lots=None,
            reason_code="TEST",
            rule_id="test",
            policy_id="test",
            policy_version="1.0.0",
            decided_at=bars[19].timestamp,
            based_on_confirmed_stop=pos.stop_price,
        ),
        decision=ModificationDecision(
            decision_id="d-fail",
            proposal_id="p-fail",
            verdict=RiskVerdict.APPROVED,
            decided_at=bars[19].timestamp,
            approved_stop=pos.entry_price,
        ),
        position_id=pos.position_id,
        symbol=pos.symbol,
    )
    pipe.broker.fail_next_stop_modify = True
    applied = pipe._apply_approved_management_action(
        action,
        fx_rates=pipe._last_fx_rates,
        bars_by_symbol={"EURUSD": bars[:20]},
    )
    assert applied is False
    assert pipe._trade_manager is not None
    pipe._escalate_broker_mod_failure(
        action,
        manager=pipe._trade_manager,
        bars_by_symbol={"EURUSD": bars[:20]},
        now=bars[19].timestamp,
        corr_id="test",
        halted=False,
    )
    ledger = (tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").read_text(
        encoding="utf-8"
    )
    assert "TM_BROKER_MOD_FAILED" in ledger
    assert verify_ledger_file(tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").valid


@pytest.mark.failure
def test_close_intent_invalid_stop_is_approved(tmp_path: Path) -> None:
    instrument = Instrument(
        "BTCUSD", AssetClass.CRYPTO, "BTC", "USD", 0.01, 1.0, 0.01, 0.01
    )
    slot = SlotSpec(
        slot_id="T09_BTC",
        strategy_id="T09_BTC",
        symbol="BTCUSD",
        instrument=instrument,
        priority=1,
        slot_risk_pct=0.005,
    )
    ctor = EqualWeightPortfolioConstructor([slot], max_concurrent_positions=1)
    ctor.update_reference_prices({"BTCUSD": 90_000.0})
    weights = EqualWeightSelector().compute_weights(["T09_BTC"], timestamp=NOW)
    open_pos = Position(
        position_id="pos-1",
        strategy_id="T09_BTC",
        symbol="BTCUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=88_000.0,
        opened_at=NOW,
        stop_price=86_000.0,
    )
    state = PortfolioState(
        timestamp=NOW,
        equity_usd=10_000.0,
        peak_equity_usd=10_000.0,
        open_positions=(open_pos,),
        mark_prices=MappingProxyType({"BTCUSD": 90_000.0}),
    )
    alloc = ctor.build_intents(
        [Signal("T09_BTC", "BTCUSD", Timeframe.H4, NOW, 0)],
        weights,
        state,
    )
    assert len(alloc.intents) == 1
    close_intent = alloc.intents[0]
    assert close_intent.side is Side.SHORT
    # Copied long stop (86000) would sit on the wrong side of a SHORT close.
    assert close_intent.stop_price > close_intent.entry_price

    ks = FileKillSwitch(tmp_path / "ks.json")
    authority = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_btc_profile(),
        kill_switch=ks,
        enforce_wall_clock=False,
        signing_key=b"tier0-test-signing-key-32-bytes!",
    )
    decision = authority.evaluate(close_intent, state)
    assert decision.is_approved is True
    assert "INVALID_STOP" not in decision.reasons

    # Entry-order stop validation remains strict.
    bad_entry = OrderIntent(
        intent_id="bad-entry",
        strategy_id="T09_BTC",
        symbol="BTCUSD",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.10,
        entry_price=90_000.0,
        stop_price=91_000.0,
        target_price=93_000.0,
        risk_usd=10.0,
        created_at=NOW,
    )
    rejected = authority.evaluate(
        bad_entry,
        PortfolioState(
            timestamp=NOW,
            equity_usd=10_000.0,
            peak_equity_usd=10_000.0,
            open_positions=(),
        ),
    )
    assert rejected.is_approved is False
    assert "INVALID_STOP" in rejected.reasons


@pytest.mark.failure
def test_fill_driven_close_books_realised_pnl(tmp_path: Path) -> None:
    stamps = _weekday_h4(26, datetime(2026, 6, 1, 0, 0, tzinfo=UTC))
    bars = _series("BTCUSD", stamps, base=60_000.0, step=50.0, wick=20.0)
    entry_ts = stamps[19]
    fill_ts = stamps[20]
    close_ts = stamps[21]
    close_fill_ts = stamps[22]
    strategy = _FlipSignalStrategy(
        "T09_BTC_D1_CENT",
        "BTCUSD",
        long_on={entry_ts},
        short_on=set(),
        flat_on={close_ts},
        stop_distance=5_000.0,
        target_distance=20_000.0,
    )
    cfg = _runtime_config(
        tmp_path,
        book_id="T09_BTC_D1_CENT",
        strategy_id="T09_BTC_D1_CENT",
        symbol="BTCUSD",
        equity=10_000.0,
    )
    registry = InMemoryStrategyRegistry()
    registry.register(strategy)
    pipe = ApexPipeline(cfg, broker_profile=_btc_profile(), strategy_registry=registry)
    sub = pipe.step({"BTCUSD": bars[:20]}, as_of=entry_ts, skip_staleness_check=True)
    assert sub.orders_submitted
    assert sub.fills == ()
    entry = pipe.step({"BTCUSD": bars[:21]}, as_of=fill_ts, skip_staleness_check=True)
    assert entry.fills
    opened = pipe.oms.list_positions()[0]
    equity_before = pipe.equity_usd
    close_sub = pipe.step(
        {"BTCUSD": bars[:22]}, as_of=close_ts, skip_staleness_check=True
    )
    assert close_sub.orders_submitted
    close = pipe.step(
        {"BTCUSD": bars[:23]}, as_of=close_fill_ts, skip_staleness_check=True
    )
    assert close.fills
    assert pipe.oms.list_positions() == ()
    fill = close.fills[0]
    implied = (fill.fill_price - opened.entry_price) * opened.lots * 1.0
    booked = close.equity_usd - equity_before
    # Costs are deducted as well; realised PnL must be present, not left unbooked.
    assert booked != pytest.approx(0.0, abs=1e-9)
    assert booked == pytest.approx(
        implied - fill.commission_usd - fill.slippage_usd, rel=1e-6, abs=1e-4
    )
    assert close.reconciliation_ok is True
    assert pipe.equity_usd == pytest.approx(pipe.broker.equity_usd)


@pytest.mark.failure
def test_jpy_simulated_slippage_converts_to_usd() -> None:
    spec = InstrumentSimSpec(
        symbol="NZDJPY",
        pip_size=0.01,
        point_size=0.001,
        contract_size=100_000.0,
        typical_spread=0.015,
        val_per_price_per_lot_usd=100_000.0,
        quote_currency="JPY",
        quote_to_usd=1.0 / 150.0,
        trades_7_days=False,
    )
    sim = RealisticExecutionSimulator(
        specs={"NZDJPY": spec},
        enforce_market_hours=False,
    )
    from apex.domain import Order, OrderStatus

    order = Order(
        order_id="ord-jpy",
        intent_id="int-jpy",
        risk_decision_id="dec-jpy",
        symbol="NZDJPY",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.10,
        status=OrderStatus.PENDING,
        created_at=NOW,
        stop_price=90.0,
        target_price=93.0,
    )
    bar = Bar(
        symbol="NZDJPY",
        timeframe=Timeframe.H4,
        timestamp=NOW,
        open=91.80,
        high=91.90,
        low=91.70,
        close=91.85,
        volume=100.0,
        spread=0.015,
    )
    result = sim.simulate_order(order, [bar])
    assert result.fills
    fill = result.fills[0]
    unconverted = fill.slippage_usd * 150.0
    assert fill.slippage_usd < 5.0
    assert unconverted > 10.0

    broker = LocalSimulatedBrokerAdapter(sim, initial_equity_usd=500.0)
    broker.set_symbol_economics("NZDJPY", contract_size=100_000.0, quote_currency="JPY")
    broker.set_fx_rates({"JPY": 1.0 / 150.0, "USDJPY": 150.0})
    broker.set_market_bars("NZDJPY", [bar])
    equity_before = broker.equity_usd
    broker.submit_order(order)
    cost = equity_before - broker.equity_usd
    assert cost < 5.0
    assert cost * 150.0 > 10.0 or fill.slippage_usd * 150.0 > 10.0


@pytest.mark.failure
def test_fm11_fm12_lineage_and_skipped_signals_are_persisted(
    tmp_path: Path,
) -> None:
    stamps = _weekday_h4(24, datetime(2026, 6, 1, 0, 0, tzinfo=UTC))
    bars = _series("EURUSD", stamps, base=1.1000)
    cfg = RuntimeConfig(
        # These historical scenarios test other behaviour without a calendar.
        calendar=CalendarRuntimeConfig(enabled=False),
        environment=Environment.SHADOW,
        initial_equity_usd=10_000.0,
        broker_profile="test-exness",
        trade_management_enabled=False,
        risk=RiskRuntimeConfig(limits=RiskLimitsConfig()),
        simulation=SimulationRuntimeConfig(seed=42, enforce_market_hours=False),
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
            BookRuntimeConfig(
                book_id="BOOK_EURUSD_H4_B",
                strategy_id="STRAT_EURUSD_H4_B",
                symbol="EURUSD",
                timeframe=Timeframe.H4,
                broker_profile="test-exness",
                priority=2,
                slot_risk_pct=0.01,
            ),
        ),
        max_concurrent_positions=1,
    )
    registry = InMemoryStrategyRegistry()
    registry.register(
        _AlwaysLongStrategy(
            "STRAT_EURUSD_H4",
            "EURUSD",
            stop_distance=0.0050,
            target_distance=0.0150,
        )
    )
    registry.register(
        _AlwaysLongStrategy(
            "STRAT_EURUSD_H4_B",
            "EURUSD",
            stop_distance=0.0050,
            target_distance=0.0150,
        )
    )
    pipe = ApexPipeline(cfg, broker_profile=_eur_profile(), strategy_registry=registry)
    report = pipe.step({"EURUSD": bars[:20]}, skip_staleness_check=True)
    assert report.signals_emitted
    assert all(sig.signal_id for sig in report.signals_emitted)
    assert report.intents_proposed
    intent = report.intents_proposed[0]
    assert intent.signal_id
    assert intent.intent_id
    report_fill = pipe.step({"EURUSD": bars[:21]}, skip_staleness_check=True)
    assert report_fill.fills
    if report_fill.fills:
        fill = report_fill.fills[0]
        assert fill.intent_id == intent.intent_id
        assert fill.signal_id == intent.signal_id
        assert fill.risk_decision_id
        pos = pipe.oms.list_positions()[0]
        assert pos.signal_id == intent.signal_id
        assert pos.intent_id == intent.intent_id
        assert pos.risk_decision_id == fill.risk_decision_id
        assert pos.fill_id == fill.fill_id
    book_b = tmp_path / "state" / "ledgers" / "BOOK_EURUSD_H4_B.jsonl"
    text = book_b.read_text(encoding="utf-8")
    assert "skipped_signal" in text
    assert verify_ledger_file(book_b).valid
    assert verify_ledger_file(tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").valid

    # Backward-compatible OMS deserialize: omitted lineage fields default empty.
    oms_path = tmp_path / "state" / "oms_state.json"
    raw = json.loads(oms_path.read_text(encoding="utf-8"))
    for pos in raw.get("positions", []):
        pos.pop("signal_id", None)
        pos.pop("intent_id", None)
        pos.pop("risk_decision_id", None)
        pos.pop("fill_id", None)
        pos.pop("portfolio_weight", None)
    oms_path.write_text(json.dumps(raw), encoding="utf-8")
    restored = ApexPipeline(
        cfg, broker_profile=_eur_profile(), strategy_registry=registry
    )
    assert restored.oms.list_positions()


@pytest.mark.unit
def test_defaults_remain_fail_closed(tmp_path: Path) -> None:
    from apex.config.settings import ApexSettings

    settings = ApexSettings()
    assert settings.execution_safety.live_broker_enabled is False
    assert settings.trade_management_enabled is False
    assert settings.risk.rolling_5d_drawdown_halt_pct == 4.0
    assert settings.risk.rolling_20d_drawdown_halt_pct == 6.0
    assert settings.risk.rolling_drawdown_action == "hard"
    assert settings.risk.rolling_drawdown_soft_risk_multiplier == 0.5
    cfg = RuntimeConfig(
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=(
            BookRuntimeConfig(
                book_id="B1",
                strategy_id="S1",
                symbol="EURUSD",
                timeframe=Timeframe.H4,
            ),
        ),
    )
    assert cfg.trade_management_enabled is False
    assert cfg.execution_safety.live_broker_enabled is False
    assert cfg.risk.limits.rolling_5d_drawdown_halt_pct == 4.0
    assert cfg.risk.limits.rolling_20d_drawdown_halt_pct == 6.0
    assert cfg.risk.limits.rolling_drawdown_action == "hard"
    assert cfg.risk.limits.daily_drawdown_halt_pct == 2.5


# Keep imported names live for failure-injection typing checks.
_ = (BrokerError, Fill, RiskVetoError)

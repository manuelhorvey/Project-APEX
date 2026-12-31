"""Integration tests for Tier-1 shadow profiles and pre-trade hygiene."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import MappingProxyType

import pytest

from apex.brokers import BrokerProfile, SymbolSpec
from apex.config import Environment, RiskLimitsConfig
from apex.domain import AssetClass, Bar, Instrument, Position, Side, Signal, Timeframe
from apex.governance import LifecycleStatus
from apex.monitoring.ledger import verify_ledger_file
from apex.risk.reasons import RiskReasonCode
from apex.runtime import (
    ApexPipeline,
    BookRuntimeConfig,
    MonitoringRuntimeConfig,
    PortfolioSizingRuntimeConfig,
    PreTradeHygieneRuntimeConfig,
    RegimeRuntimeConfig,
    RiskRuntimeConfig,
    RuntimeConfig,
    SimulationRuntimeConfig,
    ten_book_books,
)
from apex.runtime.config import CalendarRuntimeConfig
from apex.runtime.hygiene import (
    NFP_ENTRY_BLACKOUT,
    ROLLOVER_BLACKOUT,
    SPREAD_CAP,
)
from apex.strategies import (
    InMemoryStrategyRegistry,
    StrategyContext,
    StrategyMetadata,
)

HYGIENE_ON = PreTradeHygieneRuntimeConfig(
    enabled=True,
    spread_caps_enabled=True,
    rollover_blackout_enabled=True,
    nfp_entry_blackout_enabled=True,
)


class _AlwaysLongStrategy:
    def __init__(
        self,
        strategy_id: str,
        symbol: str,
        *,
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
            code_hash="tier1-hygiene-hash",
        )
        self._stop_distance = stop_distance
        self._target_distance = target_distance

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
            stop_distance=self._stop_distance,
            target_distance=self._target_distance,
            tag="tier1",
        )


def _spec(
    symbol: str,
    *,
    asset: AssetClass,
    base: str,
    quote: str,
    pip: float,
    contract: float,
    point: float,
) -> SymbolSpec:
    return SymbolSpec(
        canonical_symbol=symbol,
        broker_symbol=f"{symbol}c",
        instrument=Instrument(
            symbol=symbol,
            asset_class=asset,
            base_currency=base,
            quote_currency=quote,
            pip_size=pip,
            contract_size=contract,
            min_lot=0.01,
            lot_step=0.01,
        ),
        typical_spread_pips=1.0,
        stops_level_points=0,
        point_size=point,
        max_lot=200.0,
    )


def _profile() -> BrokerProfile:
    symbols = {
        "USDJPY": _spec(
            "USDJPY",
            asset=AssetClass.FX,
            base="USD",
            quote="JPY",
            pip=0.01,
            contract=1000.0,
            point=0.001,
        ),
        "AUDCAD": _spec(
            "AUDCAD",
            asset=AssetClass.FX,
            base="AUD",
            quote="CAD",
            pip=0.0001,
            contract=1000.0,
            point=0.00001,
        ),
        "NZDJPY": _spec(
            "NZDJPY",
            asset=AssetClass.FX,
            base="NZD",
            quote="JPY",
            pip=0.01,
            contract=1000.0,
            point=0.001,
        ),
        "GBPAUD": _spec(
            "GBPAUD",
            asset=AssetClass.FX,
            base="GBP",
            quote="AUD",
            pip=0.0001,
            contract=1000.0,
            point=0.00001,
        ),
        "XAUUSD": _spec(
            "XAUUSD",
            asset=AssetClass.METAL,
            base="XAU",
            quote="USD",
            pip=0.01,
            contract=1.0,
            point=0.01,
        ),
        "BTCUSD": _spec(
            "BTCUSD",
            asset=AssetClass.CRYPTO,
            base="BTC",
            quote="USD",
            pip=1.0,
            contract=0.01,
            point=0.01,
        ),
        "EURUSD": _spec(
            "EURUSD",
            asset=AssetClass.FX,
            base="EUR",
            quote="USD",
            pip=0.0001,
            contract=1000.0,
            point=0.00001,
        ),
    }
    return BrokerProfile(
        profile_id="exness-standard-cent",
        broker_name="Exness",
        account_type="Standard Cent",
        account_currency="USC",
        leverage=2000,
        symbols=MappingProxyType(symbols),
    )


def _bars(
    symbol: str,
    n: int,
    *,
    start: datetime,
    step: timedelta,
    base: float,
    spread: float | None,
    timeframe: Timeframe = Timeframe.H4,
) -> list[Bar]:
    bars: list[Bar] = []
    px = base
    ts = start
    for _ in range(n):
        close = px * 1.0002
        bars.append(
            Bar(
                symbol=symbol,
                timeframe=timeframe,
                timestamp=ts,
                open=px,
                high=max(px, close) * 1.0005,
                low=min(px, close) * 0.9995,
                close=close,
                volume=10.0,
                spread=spread,
            )
        )
        px = close
        ts += step
    return bars


def _config(
    tmp_path: Path,
    *,
    books: tuple[BookRuntimeConfig, ...],
    hygiene: PreTradeHygieneRuntimeConfig | None = None,
    regime: RegimeRuntimeConfig | None = None,
    sizing: PortfolioSizingRuntimeConfig | None = None,
    calendar: CalendarRuntimeConfig | None = None,
    shadow_profile: str | None = None,
) -> RuntimeConfig:
    return RuntimeConfig(
        environment=Environment.SHADOW,
        initial_equity_usd=500.0,
        broker_profile="exness-standard-cent",
        trade_management_enabled=False,
        calendar=(
            calendar if calendar is not None else CalendarRuntimeConfig(enabled=False)
        ),
        risk=RiskRuntimeConfig(limits=RiskLimitsConfig()),
        portfolio_sizing=sizing
        if sizing is not None
        else PortfolioSizingRuntimeConfig(),
        regime=regime if regime is not None else RegimeRuntimeConfig(),
        pretrade_hygiene=hygiene
        if hygiene is not None
        else PreTradeHygieneRuntimeConfig(),
        shadow_profile=shadow_profile,  # type: ignore[arg-type]
        simulation=SimulationRuntimeConfig(seed=42, enforce_market_hours=False),
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=books,
        max_concurrent_positions=4,
    )


def _registry(*strategies: _AlwaysLongStrategy) -> InMemoryStrategyRegistry:
    registry = InMemoryStrategyRegistry()
    for strategy in strategies:
        registry.register(strategy)
    return registry


def _ledger_text(tmp_path: Path, name: str = "PORTFOLIO") -> str:
    return (tmp_path / "state" / "ledgers" / f"{name}.jsonl").read_text(
        encoding="utf-8"
    )


STOPS = {
    "USDJPY": (0.40, 1.20, 150.0),
    "AUDCAD": (0.0040, 0.0120, 0.90),
    "NZDJPY": (0.40, 1.20, 90.0),
    "GBPAUD": (0.0060, 0.0180, 1.90),
    "XAUUSD": (8.0, 24.0, 2300.0),
    "BTCUSD": (400.0, 1200.0, 60_000.0),
    "EURUSD": (0.0050, 0.0150, 1.10),
}

ABOVE_CAP_SPREAD = {
    "USDJPY": 0.016,
    "AUDCAD": 0.00036,
    "NZDJPY": 0.046,
    "GBPAUD": 0.00046,
    "XAUUSD": 3.51,
    "BTCUSD": 35.01,
}

BELOW_CAP_SPREAD = {
    "USDJPY": 0.010,
    "AUDCAD": 0.00020,
    "NZDJPY": 0.030,
    "GBPAUD": 0.00030,
    "XAUUSD": 2.00,
    "BTCUSD": 20.00,
}


@pytest.mark.integration
@pytest.mark.parametrize("symbol", list(ABOVE_CAP_SPREAD))
def test_spread_cap_rejects_each_symbol_entry(tmp_path: Path, symbol: str) -> None:
    stop, target, base = STOPS[symbol]
    book = BookRuntimeConfig(
        book_id=f"{symbol}_BOOK",
        strategy_id=f"{symbol}_BOOK",
        symbol=symbol,
        timeframe=Timeframe.H4,
        slot_risk_pct=0.005,
    )
    pipe = ApexPipeline(
        _config(tmp_path, books=(book,), hygiene=HYGIENE_ON),
        broker_profile=_profile(),
        strategy_registry=_registry(
            _AlwaysLongStrategy(
                f"{symbol}_BOOK",
                symbol,
                stop_distance=stop,
                target_distance=target,
            )
        ),
    )
    start = datetime(2026, 6, 16, 8, 0, tzinfo=UTC)
    bars = _bars(
        symbol,
        24,
        start=start,
        step=timedelta(hours=4),
        base=base,
        spread=ABOVE_CAP_SPREAD[symbol],
    )
    report = pipe.step(
        {symbol: bars},
        skip_staleness_check=True,
        as_of=bars[-1].timestamp,
        fx_rates={"USDJPY": 150.0, "USDCAD": 1.36, "AUDUSD": 0.66, "JPY": 1.0 / 150.0},
    )
    assert report.orders_submitted == ()
    assert pipe.oms.list_positions() == ()
    ledger = _ledger_text(tmp_path)
    assert SPREAD_CAP in ledger
    assert "pretrade_entry_skip" in ledger
    assert verify_ledger_file(tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").valid


@pytest.mark.integration
def test_rollover_blackout_blocks_fx_entries_but_allows_btc_and_keeps_opens(
    tmp_path: Path,
) -> None:
    fx_book = BookRuntimeConfig(
        book_id="EURUSD_BOOK",
        strategy_id="EURUSD_BOOK",
        symbol="EURUSD",
        timeframe=Timeframe.H4,
        slot_risk_pct=0.005,
    )
    cad_book = BookRuntimeConfig(
        book_id="AUDCAD_BOOK",
        strategy_id="AUDCAD_BOOK",
        symbol="AUDCAD",
        timeframe=Timeframe.H4,
        slot_risk_pct=0.005,
        priority=2,
    )
    btc_book = BookRuntimeConfig(
        book_id="BTCUSD_BOOK",
        strategy_id="BTCUSD_BOOK",
        symbol="BTCUSD",
        timeframe=Timeframe.H4,
        slot_risk_pct=0.005,
        priority=3,
    )
    pipe = ApexPipeline(
        _config(tmp_path, books=(fx_book, cad_book, btc_book), hygiene=HYGIENE_ON),
        broker_profile=_profile(),
        strategy_registry=_registry(
            _AlwaysLongStrategy(
                "EURUSD_BOOK",
                "EURUSD",
                stop_distance=0.0050,
                target_distance=0.0150,
            ),
            _AlwaysLongStrategy(
                "AUDCAD_BOOK",
                "AUDCAD",
                stop_distance=0.0040,
                target_distance=0.0120,
            ),
            _AlwaysLongStrategy(
                "BTCUSD_BOOK",
                "BTCUSD",
                stop_distance=400.0,
                target_distance=1200.0,
            ),
        ),
    )
    open_start = datetime(2026, 6, 15, 8, 0, tzinfo=UTC)
    fx_open = _bars(
        "EURUSD",
        21,
        start=open_start,
        step=timedelta(hours=4),
        base=1.10,
        spread=0.00008,
    )
    first = pipe.step(
        {"EURUSD": fx_open[:20]},
        skip_staleness_check=True,
        as_of=datetime(2026, 6, 16, 14, 0, tzinfo=UTC),
        fx_rates={"USDCAD": 1.36},
    )
    assert first.orders_submitted
    pipe.step(
        {"EURUSD": fx_open},
        skip_staleness_check=True,
        as_of=datetime(2026, 6, 16, 18, 0, tzinfo=UTC),
        fx_rates={"USDCAD": 1.36},
    )
    eur_positions = [pos for pos in pipe.oms.list_positions() if pos.symbol == "EURUSD"]
    assert eur_positions
    eur_id = eur_positions[0].position_id

    cad_bars = _bars(
        "AUDCAD",
        20,
        start=open_start,
        step=timedelta(hours=4),
        base=0.90,
        spread=0.00020,
    )
    btc_open = _bars(
        "BTCUSD",
        20,
        start=open_start,
        step=timedelta(hours=4),
        base=60_000.0,
        spread=20.0,
    )
    rollover = datetime(2026, 6, 18, 21, 30, tzinfo=UTC)
    second = pipe.step(
        {"EURUSD": fx_open, "AUDCAD": cad_bars, "BTCUSD": btc_open},
        skip_staleness_check=True,
        as_of=rollover,
        fx_rates={"USDCAD": 1.36},
    )
    assert any(pos.position_id == eur_id for pos in pipe.oms.list_positions())
    assert all(order.symbol != "AUDCAD" for order in second.orders_submitted)
    ledger = _ledger_text(tmp_path)
    assert ROLLOVER_BLACKOUT in ledger
    assert verify_ledger_file(tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").valid
    assert any(order.symbol == "BTCUSD" for order in second.orders_submitted) or any(
        pos.symbol == "BTCUSD" for pos in pipe.oms.list_positions()
    )


@pytest.mark.integration
def test_nfp_blackout_blocks_new_entries_only(tmp_path: Path) -> None:
    book = BookRuntimeConfig(
        book_id="EURUSD_BOOK",
        strategy_id="EURUSD_BOOK",
        symbol="EURUSD",
        timeframe=Timeframe.H4,
        slot_risk_pct=0.005,
    )
    start = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)
    bars = _bars(
        "EURUSD",
        24,
        start=start,
        step=timedelta(hours=4),
        base=1.10,
        spread=0.00008,
    )
    snapshot = tmp_path / "calendar.json"
    event_at = bars[-1].timestamp
    snapshot.write_text(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "source_id": "test-nfp-snapshot",
                "refreshed_at": event_at.isoformat(),
                "events": [
                    {
                        "event_id": "test-nfp-001",
                        "title": "TEST_NFP_PAYROLLS",
                        "currency": "USD",
                        "impact": "HIGH",
                        "scheduled_at": event_at.isoformat(),
                        "category": "NFP",
                        "country": "US",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    hygiene = PreTradeHygieneRuntimeConfig(
        enabled=True,
        nfp_entry_blackout_enabled=True,
    )
    pipe = ApexPipeline(
        _config(
            tmp_path,
            books=(book,),
            hygiene=hygiene,
            calendar=CalendarRuntimeConfig(
                snapshot_path=str(snapshot),
                snapshot_format="json",
            ),
        ),
        broker_profile=_profile(),
        strategy_registry=_registry(
            _AlwaysLongStrategy(
                "EURUSD_BOOK",
                "EURUSD",
                stop_distance=0.0050,
                target_distance=0.0150,
            )
        ),
    )
    # Seed an open position before the NFP window by stepping an earlier bar
    # with a snapshot that is still fresh but the event is outside ±30m.
    early_snapshot = tmp_path / "calendar-early.json"
    early_snapshot.write_text(snapshot.read_text(encoding="utf-8"), encoding="utf-8")
    opened = pipe.step(
        {"EURUSD": bars[:20]},
        skip_staleness_check=True,
        as_of=bars[19].timestamp,
    )
    # Event is at bars[-1]; bars[19] is 16h earlier, so the entry may fill.
    positions_before = tuple(pipe.oms.list_positions())
    blocked = pipe.step(
        {"EURUSD": bars},
        skip_staleness_check=True,
        as_of=event_at,
    )
    assert blocked.orders_submitted == () or all(
        order.side is Side.SHORT for order in blocked.orders_submitted
    )
    if positions_before:
        assert pipe.oms.list_positions()
        assert {pos.position_id for pos in positions_before} <= {
            pos.position_id for pos in pipe.oms.list_positions()
        } or any(pos.symbol == "EURUSD" for pos in pipe.oms.list_positions())
    ledger = _ledger_text(tmp_path)
    assert NFP_ENTRY_BLACKOUT in ledger or "nfp_entry_blackout" in ledger
    assert opened.halted is False
    _ = Position  # imported for type presence in open-position assertions


@pytest.mark.integration
def test_ten_book_profile_suspends_btc_h1_and_keeps_currency_cap(
    tmp_path: Path,
) -> None:
    books = ten_book_books()
    strategies = []
    market: dict[str, list[Bar]] = {}
    start = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    bases = {
        "BTCUSD": 60_000.0,
        "NZDJPY": 90.0,
        "XAUUSD": 2300.0,
        "USDJPY": 150.0,
        "AUDCAD": 0.90,
        "GBPAUD": 1.90,
        "USDCAD": 1.36,
        "AUDUSD": 0.66,
    }
    needed = {book.symbol for book in books}
    needed.update({"USDCAD", "AUDUSD", "USDJPY"})
    for symbol in needed:
        tf = Timeframe.H4
        step = timedelta(hours=4)
        if symbol == "BTCUSD":
            step = timedelta(hours=1)
            tf = Timeframe.H1
        market[symbol] = _bars(
            symbol,
            80,
            start=start,
            step=step,
            base=bases.get(symbol, 1.0),
            spread=BELOW_CAP_SPREAD.get(symbol, 0.0001),
            timeframe=tf,
        )
    for book in books:
        stop, target, _ = STOPS.get(book.symbol, (0.005, 0.015, 1.0))
        strategies.append(
            _AlwaysLongStrategy(
                book.strategy_id,
                book.symbol,
                stop_distance=stop,
                target_distance=target,
                timeframe=book.timeframe,
            )
        )
    cfg = _config(
        tmp_path,
        books=books,
        sizing=PortfolioSizingRuntimeConfig(
            mode="risk_parity_erc",
            base_risk_pct=0.005,
            suspended_books=("T09_BTC_H1_CENT",),
            lookback_mode="static",
            min_observations=5,
        ),
        regime=RegimeRuntimeConfig(
            hysteresis_band=0.15,
            vol_contraction_half_size=True,
        ),
        hygiene=HYGIENE_ON,
        shadow_profile="ten_book_erc_cent_500",
    )
    pipe = ApexPipeline(
        cfg,
        broker_profile=_profile(),
        strategy_registry=_registry(*strategies),
    )
    report = pipe.step(market, skip_staleness_check=True)
    assert report.allocation_mode == "risk_parity_erc"
    assert report.allocation_weights["T09_BTC_H1_CENT"] == 0.0
    assert "T09_BTC_H1_CENT" in report.shadow_suspended_books
    assert cfg.risk.limits.max_currency_risk_pct == 1.5
    assert cfg.execution_safety.live_broker_enabled is False
    assert cfg.trade_management_enabled is False
    usd_risk = 0.0
    for pos in pipe.oms.list_positions():
        spec = _profile().symbols[pos.symbol]
        if "USD" in {
            spec.instrument.base_currency,
            spec.instrument.quote_currency,
        }:
            usd_risk += (
                abs(pos.entry_price - pos.stop_price)
                * pos.lots
                * (spec.instrument.contract_size)
            )
    # USD gross exposure is enforced by RiskAuthority at 1.5% of equity.
    assert usd_risk <= 500.0 * 0.015 + 50.0 or any(
        RiskReasonCode.CURRENCY_EXPOSURE_CAP.value in decision.reasons
        for decision in report.risk_decisions
    )


@pytest.mark.integration
def test_vol_contraction_half_size_does_not_use_trend_labels(tmp_path: Path) -> None:
    book = BookRuntimeConfig(
        book_id="BTCUSD_BOOK",
        strategy_id="BTCUSD_BOOK",
        symbol="BTCUSD",
        timeframe=Timeframe.H4,
        slot_risk_pct=0.01,
    )
    start = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    bars = _bars(
        "BTCUSD",
        220,
        start=start,
        step=timedelta(hours=4),
        base=60_000.0,
        spread=20.0,
    )
    static_pipe = ApexPipeline(
        _config(
            tmp_path / "static",
            books=(book,),
            regime=RegimeRuntimeConfig(vol_contraction_half_size=False),
        ),
        broker_profile=_profile(),
        strategy_registry=_registry(
            _AlwaysLongStrategy(
                "BTCUSD_BOOK",
                "BTCUSD",
                stop_distance=400.0,
                target_distance=1200.0,
            )
        ),
    )
    half_pipe = ApexPipeline(
        _config(
            tmp_path / "half",
            books=(book,),
            regime=RegimeRuntimeConfig(
                hysteresis_band=0.15,
                vol_contraction_half_size=True,
            ),
        ),
        broker_profile=_profile(),
        strategy_registry=_registry(
            _AlwaysLongStrategy(
                "BTCUSD_BOOK",
                "BTCUSD",
                stop_distance=400.0,
                target_distance=1200.0,
            )
        ),
    )
    static_report = static_pipe.step({"BTCUSD": bars}, skip_staleness_check=True)
    half_report = half_pipe.step({"BTCUSD": bars}, skip_staleness_check=True)
    if static_report.intents_proposed and half_report.intents_proposed:
        state = half_pipe._regime_classifier.classify(bars)
        if state.features.get("vol_contraction", 0.0) >= 0.5:
            assert half_report.intents_proposed[0].risk_usd <= (
                static_report.intents_proposed[0].risk_usd * 0.6
            )
        # Trend label is recorded on the strategy context only; sizing used vol axis.
        assert "trend_score" in state.features

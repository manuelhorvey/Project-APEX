"""Shadow-runtime integration tests for opt-in portfolio risk-budgeting."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.config import Environment, ExecutionSafetyConfig, RiskLimitsConfig
from apex.domain import Bar, Signal, Timeframe
from apex.governance import LifecycleStatus
from apex.risk.reasons import RiskReasonCode
from apex.runtime import (
    ApexPipeline,
    BookRuntimeConfig,
    MonitoringRuntimeConfig,
    PortfolioSizingRuntimeConfig,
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
    def __init__(
        self,
        strategy_id: str,
        symbol: str,
        *,
        stop_distance: float,
        target_distance: float,
    ) -> None:
        self._meta = StrategyMetadata(
            strategy_id=strategy_id,
            name=strategy_id,
            version="1.0.0",
            symbols=(symbol,),
            timeframe=Timeframe.H4,
            status=LifecycleStatus.SHADOW,
            code_hash="shadow-sizing-hash",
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
            tag="shadow-sizing",
        )


def _h4_series(
    symbol: str,
    n: int,
    *,
    base: float,
    vol: float,
    start: datetime | None = None,
    weekdays_only: bool = False,
) -> list[Bar]:
    t0 = start or datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    bars: list[Bar] = []
    px = base
    ts = t0
    idx = 0
    while len(bars) < n:
        if weekdays_only and ts.weekday() >= 5:
            ts += timedelta(hours=4)
            continue
        shock = vol * (1.0 if idx % 2 == 0 else -1.0)
        close = max(px * (1.0 + shock), base * 0.5)
        bars.append(
            Bar(
                symbol=symbol,
                timeframe=Timeframe.H4,
                timestamp=ts,
                open=px,
                high=max(px, close) * 1.001,
                low=min(px, close) * 0.999,
                close=close,
                volume=10.0,
            )
        )
        px = close
        ts += timedelta(hours=4)
        idx += 1
    return bars


def _registry(*strategies: _AlwaysLongStrategy) -> InMemoryStrategyRegistry:
    registry = InMemoryStrategyRegistry()
    for strategy in strategies:
        registry.register(strategy)
    return registry


def _books() -> tuple[BookRuntimeConfig, ...]:
    return (
        BookRuntimeConfig(
            book_id="BTC_LOWVOL",
            strategy_id="BTC_LOWVOL",
            symbol="BTCUSD",
            timeframe=Timeframe.H4,
            broker_profile="exness-standard-cent",
            priority=1,
            slot_risk_pct=0.005,
        ),
        BookRuntimeConfig(
            book_id="XAU_HIGHVOL",
            strategy_id="XAU_HIGHVOL",
            symbol="XAUUSD",
            timeframe=Timeframe.H4,
            broker_profile="exness-standard-cent",
            priority=2,
            slot_risk_pct=0.005,
        ),
        BookRuntimeConfig(
            book_id="T09_BTC_H1_CENT",
            strategy_id="T09_BTC_H1_CENT",
            symbol="EURUSD",
            timeframe=Timeframe.H4,
            broker_profile="exness-standard-cent",
            priority=3,
            slot_risk_pct=0.005,
        ),
    )


def _config(
    tmp_path: Path,
    *,
    sizing: PortfolioSizingRuntimeConfig | None = None,
    equity: float = 500.0,
) -> RuntimeConfig:
    return RuntimeConfig(
        # These historical scenarios test other behaviour without a calendar.
        calendar=CalendarRuntimeConfig(enabled=False),
        environment=Environment.SHADOW,
        initial_equity_usd=equity,
        broker_profile="exness-standard-cent",
        trade_management_enabled=False,
        execution_safety=ExecutionSafetyConfig(),
        risk=RiskRuntimeConfig(limits=RiskLimitsConfig()),
        portfolio_sizing=sizing
        if sizing is not None
        else PortfolioSizingRuntimeConfig(),
        simulation=SimulationRuntimeConfig(seed=42, enforce_market_hours=False),
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=_books(),
        max_concurrent_positions=4,
    )


def _strategies() -> tuple[_AlwaysLongStrategy, ...]:
    return (
        _AlwaysLongStrategy(
            "BTC_LOWVOL", "BTCUSD", stop_distance=400.0, target_distance=1_000.0
        ),
        _AlwaysLongStrategy(
            "XAU_HIGHVOL", "XAUUSD", stop_distance=8.0, target_distance=20.0
        ),
        _AlwaysLongStrategy(
            "T09_BTC_H1_CENT", "EURUSD", stop_distance=0.0050, target_distance=0.0150
        ),
    )


def _market(n: int = 80) -> dict[str, list[Bar]]:
    return {
        "BTCUSD": _h4_series("BTCUSD", n, base=60_000.0, vol=0.002),
        "XAUUSD": _h4_series("XAUUSD", n, base=2_300.0, vol=0.012, weekdays_only=True),
        "EURUSD": _h4_series("EURUSD", n, base=1.1000, vol=0.0015, weekdays_only=True),
    }


@pytest.mark.integration
def test_default_equal_weight_matches_explicit_equal_weight(tmp_path: Path) -> None:
    bars = _market()
    default_pipe = ApexPipeline(
        _config(tmp_path / "default"),
        strategy_registry=_registry(*_strategies()),
    )
    explicit_pipe = ApexPipeline(
        _config(
            tmp_path / "explicit",
            sizing=PortfolioSizingRuntimeConfig(mode="equal_weight"),
        ),
        strategy_registry=_registry(*_strategies()),
    )
    default_report = default_pipe.step(bars, skip_staleness_check=True)
    explicit_report = explicit_pipe.step(bars, skip_staleness_check=True)

    assert default_pipe._config.trade_management_enabled is False
    assert default_pipe._config.execution_safety.live_broker_enabled is False
    assert default_report.allocation_mode == "equal_weight"
    assert explicit_report.allocation_mode == "equal_weight"
    assert [intent.lots for intent in default_report.intents_proposed] == [
        intent.lots for intent in explicit_report.intents_proposed
    ]
    assert [intent.strategy_id for intent in default_report.intents_proposed] == [
        intent.strategy_id for intent in explicit_report.intents_proposed
    ]
    assert default_report.shadow_suspended_books == ()
    for lots in (intent.lots for intent in default_report.intents_proposed):
        assert abs(lots / 0.01 - round(lots / 0.01)) < 1e-9


@pytest.mark.integration
def test_inverse_vol_and_suspended_book_emit_zero_orders(tmp_path: Path) -> None:
    cfg = _config(
        tmp_path,
        sizing=PortfolioSizingRuntimeConfig(
            mode="inverse_volatility",
            base_risk_pct=0.01,
            suspended_books=("T09_BTC_H1_CENT",),
            lookback_mode="static",
            min_observations=5,
        ),
    )
    pipe = ApexPipeline(cfg, strategy_registry=_registry(*_strategies()))
    report = pipe.step(_market(), skip_staleness_check=True)

    assert report.allocation_mode == "inverse_volatility"
    assert report.allocation_weights["T09_BTC_H1_CENT"] == 0.0
    assert report.effective_risk_pct_by_book["T09_BTC_H1_CENT"] == 0.0
    assert "T09_BTC_H1_CENT" in report.shadow_suspended_books
    active_weight = (
        report.allocation_weights["BTC_LOWVOL"]
        + report.allocation_weights["XAU_HIGHVOL"]
    )
    assert active_weight == pytest.approx(1.0)
    assert (
        report.allocation_weights["BTC_LOWVOL"]
        > report.allocation_weights["XAU_HIGHVOL"]
    )
    proposed_ids = {intent.strategy_id for intent in report.intents_proposed}
    assert "T09_BTC_H1_CENT" not in proposed_ids
    submitted_symbols = {order.symbol for order in report.orders_submitted}
    assert "EURUSD" not in submitted_symbols
    for intent in report.intents_proposed:
        assert intent.risk_usd <= 500.0 * 0.01 + 1e-6
        assert abs(intent.lots / 0.01 - round(intent.lots / 0.01)) < 1e-9


@pytest.mark.integration
def test_erc_shadow_pipeline_respects_aggregate_and_daily_dd(
    tmp_path: Path,
) -> None:
    cfg = _config(
        tmp_path / "erc",
        sizing=PortfolioSizingRuntimeConfig(
            mode="risk_parity_erc",
            base_risk_pct=0.005,
            lookback_mode="static",
            min_observations=5,
        ),
    )
    pipe = ApexPipeline(cfg, strategy_registry=_registry(*_strategies()))
    bars = _market()
    report = pipe.step(bars, skip_staleness_check=True)
    assert report.allocation_mode == "risk_parity_erc"
    assert sum(report.allocation_weights.values()) == pytest.approx(1.0)
    open_risk = sum(pos.lots for pos in pipe.oms.list_positions())
    assert open_risk >= 0.0
    approved_risk = 0.0
    for decision, intent in zip(
        report.risk_decisions, report.intents_proposed, strict=False
    ):
        if decision.is_approved:
            approved_risk += intent.risk_usd
    assert approved_risk <= 500.0 * 0.02 + 1e-6
    assert len(pipe.oms.list_positions()) <= 4

    pipe._oms._positions.clear()
    pipe._broker._positions.clear()
    pipe._equity_usd = 500.0 * (1.0 - 0.03)
    pipe._broker._equity_usd = pipe._equity_usd
    halted = pipe.step(bars, skip_staleness_check=True)
    assert halted.halted is True
    assert halted.orders_submitted == ()
    assert halted.risk_decisions
    assert halted.risk_decisions[0].verdict.value == "HALTED"
    assert any(
        RiskReasonCode.DAILY_DD_HALT.value in decision.reasons
        or decision.verdict.value == "HALTED"
        for decision in halted.risk_decisions
    )


@pytest.mark.integration
def test_runtime_config_defaults_keep_equal_weight_and_locks(tmp_path: Path) -> None:
    cfg = RuntimeConfig(
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=(
            BookRuntimeConfig(
                book_id="B1",
                strategy_id="S1",
                symbol="BTCUSD",
                timeframe=Timeframe.H4,
            ),
        ),
    )
    assert cfg.portfolio_sizing.mode == "equal_weight"
    assert cfg.portfolio_sizing.suspended_books == ()
    assert cfg.trade_management_enabled is False
    assert cfg.execution_safety.live_broker_enabled is False
    assert cfg.initial_equity_usd == 500.0
    assert cfg.risk.limits.max_risk_per_trade_pct == 1.0
    assert cfg.risk.limits.max_aggregate_risk_pct == 2.0
    assert cfg.risk.limits.daily_drawdown_halt_pct == 2.5
    assert cfg.max_concurrent_positions == 4

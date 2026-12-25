"""Tests for the rolling multi-day drawdown circuit breaker."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from apexbt.broker import load_profile
from apexbt.config import (
    BacktestConfig,
    CostConfig,
    ResearchOverrides,
    RiskConfig,
    RollingDrawdownWindow,
    recommended_backtest_config,
    recommended_risk_config,
)
from apexbt.data import default_profiles_dir
from apexbt.engine import BacktestEngine
from apexbt.risk import RollingDrawdownBreaker, evaluate_and_size_order, rolling_skip_reason
from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Signal, SkipReason

PROFILES_DIR = default_profiles_dir()
T0 = datetime(2024, 1, 1, 12, 0, tzinfo=UTC)


def _windows() -> tuple[RollingDrawdownWindow, ...]:
    return (RollingDrawdownWindow(5, 0.04), RollingDrawdownWindow(20, 0.06))


def test_defaults_are_off_and_owner_limits_unchanged() -> None:
    cfg = RiskConfig()
    assert cfg.rolling_dd_breaker_enabled is False
    assert cfg.rolling_dd_flatten is False
    assert [(w.days, w.limit_pct) for w in cfg.rolling_dd_windows] == [(5, 0.04), (20, 0.06)]
    rec = recommended_risk_config()
    assert rec.rolling_dd_breaker_enabled is True
    assert rec.rolling_dd_flatten is False
    for name in (
        "initial_equity_usd",
        "risk_per_trade_pct",
        "min_reward_to_risk",
        "max_concurrent_positions",
        "max_aggregate_open_risk_pct",
        "daily_dd_halt_pct",
    ):
        assert getattr(rec, name) == getattr(cfg, name)
    assert recommended_backtest_config().risk == rec
    only20 = recommended_risk_config(
        rolling_dd_windows=(RollingDrawdownWindow(20, 0.06),),
    )
    assert [w.days for w in only20.rolling_dd_windows] == [20]


def test_window_validation_and_reason_codes() -> None:
    with pytest.raises(ValueError):
        RollingDrawdownWindow(0, 0.04)
    with pytest.raises(ValueError):
        RollingDrawdownWindow(5, 1.5)
    assert rolling_skip_reason(RollingDrawdownWindow(5, 0.04)) is SkipReason.ROLLING_5D_DD_HALT
    assert rolling_skip_reason(RollingDrawdownWindow(20, 0.06)) is SkipReason.ROLLING_20D_DD_HALT
    assert rolling_skip_reason(RollingDrawdownWindow(10, 0.05)) is SkipReason.ROLLING_DD_HALT
    assert SkipReason.ROLLING_5D_DD_HALT.value == "ROLLING_5D_DD_HALT"
    assert SkipReason.ROLLING_20D_DD_HALT.value == "ROLLING_20D_DD_HALT"


def test_disabled_breaker_never_halts() -> None:
    br = RollingDrawdownBreaker(windows=_windows(), enabled=False)
    assert br.update(T0, 500.0) == (False, None)
    assert br.update(T0 + timedelta(days=1), 300.0) == (False, None)


def test_five_day_breach_halts_and_recovery_releases() -> None:
    br = RollingDrawdownBreaker(windows=_windows(), enabled=True)
    assert br.update(T0, 500.0) == (False, None)
    halted, win = br.update(T0 + timedelta(days=1), 479.0)  # -4.2%
    assert halted and win is not None and win.days == 5
    halted, _ = br.update(T0 + timedelta(days=2), 485.0)  # -3.0%: recovered
    assert not halted


def test_slow_grind_trips_twenty_day_window_only() -> None:
    br = RollingDrawdownBreaker(windows=_windows(), enabled=True)
    # Lose ~0.5% per day: never 4% within 5 days, but > 6% within 20 days.
    eq = 500.0
    halted = False
    win = None
    for d in range(16):
        halted, win = br.update(T0 + timedelta(days=d), eq)
        eq *= 0.995
    assert halted and win is not None and win.days == 20
    assert br.drawdowns[5] < 0.04


def test_halt_releases_when_peak_rolls_off_window() -> None:
    br = RollingDrawdownBreaker(windows=(RollingDrawdownWindow(5, 0.04),), enabled=True)
    br.update(T0, 500.0)
    halted, _ = br.update(T0 + timedelta(days=1), 470.0)
    assert halted
    # Equity stays flat at 470; once the 500 peak is more than 5 days old it rolls off.
    halted, _ = br.update(T0 + timedelta(days=4), 470.0)
    assert halted
    halted, _ = br.update(T0 + timedelta(days=5, hours=1), 470.0)
    assert not halted


def test_sizing_reports_rolling_reason() -> None:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    cent = load_profile(PROFILES_DIR / "exness-standard-cent.json", overrides=ov)
    d = evaluate_and_size_order(
        symbol="EURUSD",
        equity_usd=500.0,
        open_positions=[],
        daily_halted=False,
        atr=0.0040,
        stop_distance=0.0040,
        target_distance=None,
        strength=1.0,
        vol_scale=1.0,
        bar_spread=0.0,
        fx_to_usd={"EURUSD": 1.10},
        profile=cent,
        risk_cfg=RiskConfig(),
        cost_cfg=CostConfig(),
        rolling_halt_window=RollingDrawdownWindow(20, 0.06),
    )
    assert not d.approved
    assert d.skip_reason is SkipReason.ROLLING_20D_DD_HALT


class _AlwaysLong(Strategy):
    """Long on every bar with a wide stop, so stop-outs are followed by fresh entry attempts."""

    name = "ALWAYS_LONG"

    def generate_signals(self, ts: datetime, history: dict[str, BarHistoryView]) -> list[Signal]:
        return [Signal(symbol="EURUSD", direction=1, stop_distance=0.05)]


class _LongShortAlternate(Strategy):
    """Flip direction every bar with a very wide stop, so every bar attempts a new entry."""

    name = "FLIP"

    def generate_signals(self, ts: datetime, history: dict[str, BarHistoryView]) -> list[Signal]:
        d = 1 if len(history["EURUSD"]) % 2 == 0 else -1
        return [Signal(symbol="EURUSD", direction=d, stop_distance=0.5)]


def _declining_daily_bars(n: int = 60, daily_drop: float = 0.02) -> pd.DataFrame:
    rows = []
    px = 1.10
    for i in range(n):
        o = px
        px = px * (1.0 - daily_drop)
        rows.append(
            {
                "ts": datetime(2024, 1, 1, tzinfo=UTC) + timedelta(days=i),
                "open": o,
                "high": o * 1.0005,
                "low": px * 0.9995,
                "close": px,
                "volume": 1.0,
                "spread": 0.0,
            }
        )
    return pd.DataFrame(rows)


def _engine(risk: RiskConfig) -> BacktestEngine:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    cent = load_profile(PROFILES_DIR / "exness-standard-cent.json", overrides=ov)
    cfg = BacktestConfig(
        risk=risk,
        costs=CostConfig(
            default_spread_price_units={"EURUSD": 0.0}, default_slippage_spread_frac=0.0
        ),
    )
    return BacktestEngine(profile=cent, config=cfg)


def test_engine_default_off_matches_plain_config_and_on_blocks_entries() -> None:
    df = _declining_daily_bars()
    base = _engine(RiskConfig()).run({"EURUSD": df}, _AlwaysLong())
    explicit_off = _engine(RiskConfig(rolling_dd_breaker_enabled=False)).run(
        {"EURUSD": df}, _AlwaysLong()
    )
    assert [p.equity_usd for p in base.equity_curve] == [
        p.equity_usd for p in explicit_off.equity_curve
    ]
    assert not any(str(s.reason).startswith("ROLLING") for s in base.skipped)

    crash = _declining_daily_bars(n=40, daily_drop=0.06)
    on = _engine(recommended_risk_config()).run({"EURUSD": crash}, _AlwaysLong())
    rolling_skips = [s for s in on.skipped if str(s.reason.value).startswith("ROLLING")]
    assert rolling_skips, "expected rolling breaker to block re-entries in a decline"
    assert on.metadata["rolling_dd_breaker_enabled"] is True
    assert len(on.metadata["rolling_dd_halt_events"]) >= 1
    # Halt entries only: nothing is force-closed by the breaker.
    assert all(t.exit_reason != "rolling_dd_flatten" for t in on.trades)
    assert on.metadata["rolling_dd_flatten_count"] == 0


def test_engine_flatten_option_closes_positions() -> None:
    df = _declining_daily_bars(n=40, daily_drop=0.06)
    flat = _engine(recommended_risk_config(rolling_dd_flatten=True)).run(
        {"EURUSD": df}, _AlwaysLong()
    )
    assert flat.metadata["rolling_dd_flatten_count"] >= 1
    assert any(t.exit_reason == "rolling_dd_flatten" for t in flat.trades)

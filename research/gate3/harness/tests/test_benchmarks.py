"""Tests for Gate 3 mandatory benchmarks: T03, T01, Buy-and-Hold, Flat/Cash."""

from __future__ import annotations

import pytest

from apexbt.benchmarks import (
    BuyAndHoldStrategy,
    FlatCashStrategy,
    T01TSMOMStrategy,
    T03HistoricalMeanStrategy,
)
from apexbt.broker import load_profile
from apexbt.config import BacktestConfig, ResearchOverrides
from apexbt.data import default_profiles_dir, generate_synthetic_ohlc
from apexbt.engine import BacktestEngine

PROFILES_DIR = default_profiles_dir()


def test_all_four_benchmarks_run_cleanly() -> None:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    cent = load_profile(PROFILES_DIR / "exness-standard-cent.json", overrides=ov)
    engine = BacktestEngine(profile=cent, config=BacktestConfig(timeframe="D1"))
    data = {"EURUSD": generate_synthetic_ohlc(n_bars=320, drift_per_bar=0.0004, seed=5)}

    res_flat = engine.run(data, FlatCashStrategy())
    assert res_flat.metrics["trade_count"] == 0
    assert res_flat.metrics["total_return"] == pytest.approx(0.0)

    res_bh = engine.run(data, BuyAndHoldStrategy(warmup_bars=15))
    assert res_bh.metrics["exposure"] > 0.0

    res_t03 = engine.run(
        data, T03HistoricalMeanStrategy(min_history_bars=60, rebalance_every_bars=20)
    )
    assert res_t03.metrics["exposure"] > 0.0

    res_t01 = engine.run(data, T01TSMOMStrategy(lookback_bars=60, rebalance_every_bars=20))
    assert res_t01.metrics["exposure"] > 0.0


def test_buy_and_hold_is_unstopped_and_sized_by_risk_rules() -> None:
    """Regression: buy-and-hold must hold through adverse moves instead of stopping out."""
    from apexbt.types import Signal

    class StoppedOnce(BuyAndHoldStrategy):
        """Old behaviour: same entry, but with the default attached stop."""

        def generate_signals(self, ts, history):  # type: ignore[no-untyped-def]
            out = super().generate_signals(ts, history)
            return [
                Signal(
                    symbol=s.symbol,
                    direction=s.direction,
                    strength=s.strength,
                    stop_distance=s.stop_distance,
                    tag=s.tag,
                )
                for s in out
            ]

    ov = ResearchOverrides(volume_step_fallback=0.01)
    cent = load_profile(PROFILES_DIR / "exness-standard-cent.json", overrides=ov)
    engine = BacktestEngine(profile=cent, config=BacktestConfig(timeframe="D1"))
    # Volatile series with a deep drawdown after entry, then a recovery.
    df = generate_synthetic_ohlc(n_bars=400, drift_per_bar=0.0, vol_per_bar=0.03, seed=17)
    data = {"EURUSD": df}

    stopped = engine.run(data, StoppedOnce(warmup_bars=15))
    held = engine.run(data, BuyAndHoldStrategy(warmup_bars=15))

    assert stopped.metrics["trade_count"] >= 1
    assert any(t.exit_reason.startswith("stop") for t in stopped.trades)
    assert held.metrics["trade_count"] == 0  # never closed before the end of the run
    assert held.equity_curve[-1].open_positions == 1
    assert held.metrics["exposure"] > stopped.metrics["exposure"]

    # Same sizing as the stopped entry: identical initial risk on the opened position.
    held_risk = max(pt.open_risk_usd for pt in held.equity_curve)
    stopped_risk = max(pt.open_risk_usd for pt in stopped.equity_curve)
    assert held_risk > 0.0
    assert held_risk == pytest.approx(stopped.trades[0].initial_risk_usd)
    assert stopped_risk == pytest.approx(stopped.trades[0].initial_risk_usd)
    assert held_risk <= 0.01 * 500.0 + 1e-9

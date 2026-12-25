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

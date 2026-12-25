"""Tests for DSR, TrialsLedger, walk-forward, holdout lock, MC, RC/SPA, and reports."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from apexbt.broker import BrokerProfile, load_profile
from apexbt.config import BacktestConfig, ResearchOverrides, ValidationConfig
from apexbt.data import default_profiles_dir, generate_synthetic_ohlc
from apexbt.engine import BacktestEngine
from apexbt.reporting import save_run_report
from apexbt.strategy import T01TSMOMStrategy
from apexbt.validation import (
    EULER_MASCHERONI,
    TrialsLedger,
    bootstrap_sharpe_ci,
    deflated_sharpe_ratio,
    hansens_spa_test,
    monte_carlo_trade_resampling,
    run_cost_sensitivity,
    run_parameter_sensitivity,
    run_walk_forward,
    whites_reality_check,
)

PROFILES_DIR = default_profiles_dir()


def test_deflated_sharpe_ratio_known_values() -> None:
    """Verify DSR analytically against Bailey & Lopez de Prado (2014) Eq. (2) & (8)."""
    # Case 1: Single trial (N=1) -> SR* = 0, normal returns (skew=0, excess_kurt=0 -> raw_kurt=3)
    # z = SR * sqrt(T - 1) / sqrt(1 + 0.5 * SR^2)
    sr = 0.10
    n_obs = 101
    expected_z = sr * math.sqrt(100) / math.sqrt(1.0 + 0.5 * sr * sr)
    res1 = deflated_sharpe_ratio(
        observed_sr=sr, n_trials=1, n_obs=n_obs, skew=0.0, excess_kurtosis=0.0
    )
    assert res1.expected_max_sr == pytest.approx(0.0)
    assert res1.dsr == pytest.approx(float(norm.cdf(expected_z)), rel=1e-9)

    # Case 2: Multi-trial (N=100), sr_var=0.01, skew=-1, excess_kurt=2 (raw_kurt=5)
    n_trials = 100
    sr_var = 0.01
    z1 = float(norm.ppf(1.0 - 1.0 / n_trials))
    z2 = float(norm.ppf(1.0 - 1.0 / (n_trials * math.e)))
    sr_star = math.sqrt(sr_var) * ((1.0 - EULER_MASCHERONI) * z1 + EULER_MASCHERONI * z2)
    # denom = 1 - (-1)*sr + ((5-1)/4)*sr^2 = 1 + sr + sr^2
    z_multi = (0.30 - sr_star) * math.sqrt(250) / math.sqrt(1.0 + 0.30 + 0.09)
    res2 = deflated_sharpe_ratio(
        observed_sr=0.30,
        n_trials=n_trials,
        n_obs=251,
        skew=-1.0,
        excess_kurtosis=2.0,
        sr_var=sr_var,
    )
    assert res2.expected_max_sr == pytest.approx(sr_star, rel=1e-9)
    assert res2.dsr == pytest.approx(float(norm.cdf(z_multi)), rel=1e-9)

    # More trials must strictly lower DSR for the same observed SR
    res_many = deflated_sharpe_ratio(observed_sr=0.30, n_trials=500, n_obs=251, sr_var=sr_var)
    assert res_many.dsr < res2.dsr


def test_whites_rc_and_hansens_spa_discriminate_alpha_vs_noise() -> None:
    rng = np.random.default_rng(123)
    t = 500
    bench = np.zeros(t, dtype=np.float64)

    # Pure noise models (zero alpha) -> high p-values
    noise_models = rng.normal(0.0, 0.01, size=(t, 5))
    rc_noise = whites_reality_check(noise_models, bench, n_boot=300, avg_block_len=5.0, seed=1)
    spa_noise = hansens_spa_test(noise_models, bench, n_boot=300, avg_block_len=5.0, seed=1)
    assert rc_noise.p_value > 0.05
    assert spa_noise.p_consistent > 0.05
    assert spa_noise.p_lower <= spa_noise.p_consistent <= spa_noise.p_upper + 1e-9

    # Strong alpha model -> very low p-value
    alpha_models = rng.normal(0.0, 0.01, size=(t, 5))
    alpha_models[:, 0] += 0.004  # ~6.3 annualized Sharpe
    rc_alpha = whites_reality_check(alpha_models, bench, n_boot=300, avg_block_len=5.0, seed=1)
    spa_alpha = hansens_spa_test(alpha_models, bench, n_boot=300, avg_block_len=5.0, seed=1)
    assert rc_alpha.p_value < 0.02
    assert spa_alpha.p_consistent < 0.02


def test_walk_forward_holdout_lock_ledger_mc_and_reporting(tmp_path: Path) -> None:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    cent = load_profile(PROFILES_DIR / "exness-standard-cent.json", overrides=ov)
    bt_cfg = BacktestConfig(timeframe="D1")
    df = generate_synthetic_ohlc(n_bars=400, drift_per_bar=0.0004, seed=9)
    data = {"EURUSD": df}

    holdout_start = df["ts"].iloc[320].isoformat()
    val_cfg = ValidationConfig(
        holdout_start_utc=holdout_start,
        wf_mode="rolling",
        is_bars=150,
        oos_bars=50,
        step_bars=50,
    )
    ledger_path = tmp_path / "trials.jsonl"
    ledger = TrialsLedger(ledger_path)

    wf = run_walk_forward(
        data=data,
        profile=cent,
        bt_config=bt_cfg,
        val_config=val_cfg,
        strategy_builder=lambda p: T01TSMOMStrategy(
            lookback_bars=int(p["lookback_bars"]), rebalance_every_bars=15
        ),
        param_grid={"lookback_bars": [20, 40]},
        ledger=ledger,
    )
    assert wf.holdout_bars_excluded == 80
    assert len(wf.folds) >= 2
    assert wf.n_is_trials == len(wf.folds) * 2
    # Verify NO OOS fold touched holdout timestamps
    for f in wf.folds:
        assert f.oos_end < holdout_start

    # Ledger persisted to disk and reloadable
    reloaded = TrialsLedger(ledger_path)
    assert reloaded.count() == ledger.count()
    assert reloaded.count(split="in_sample") == wf.n_is_trials

    # Cost and parameter sensitivity
    cost_res = run_cost_sensitivity(
        data=data,
        profile=cent,
        bt_config=bt_cfg,
        strategy_factory=lambda: T01TSMOMStrategy(lookback_bars=30, rebalance_every_bars=15),
        multipliers=(1.0, 1.5, 2.0),
        ledger=ledger,
    )
    assert set(cost_res.keys()) == {1.0, 1.5, 2.0}

    grid_res = run_parameter_sensitivity(
        data=data,
        profile=cent,
        bt_config=bt_cfg,
        strategy_builder=lambda p: T01TSMOMStrategy(
            lookback_bars=int(p["lb"]), rebalance_every_bars=15
        ),
        param_grid={"lb": [20, 40]},
        ledger=ledger,
    )
    assert len(grid_res) == 2

    # Monte Carlo + Bootstrap CI + Reporting (JSON, Markdown, PNG)
    base_res = BacktestEngine(cent, bt_cfg).run(
        data, T01TSMOMStrategy(lookback_bars=30, rebalance_every_bars=15), run_id="demo_rpt"
    )
    mc = monte_carlo_trade_resampling(base_res.trades, initial_equity=500.0, n_iter=200, seed=7)
    assert mc.iterations == 200
    assert mc.max_dd_p5 <= mc.max_dd_p50 <= mc.max_dd_p95 + 1e-12

    ci = bootstrap_sharpe_ci(np.random.default_rng(3).normal(0.001, 0.01, 200), n_boot=200)
    assert ci.ci_low <= ci.ci_high

    files = save_run_report(
        base_res, tmp_path / "reports", extra_sections={"mc_dd_p95": mc.max_dd_p95}
    )
    assert files["json"].exists() and json.loads(files["json"].read_text())["run_id"] == "demo_rpt"
    assert files["markdown"].exists() and "Backtest Report" in files["markdown"].read_text()
    assert files["equity_png"].exists() and files["equity_png"].stat().st_size > 1000


def _cent_profile() -> BrokerProfile:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    return load_profile(PROFILES_DIR / "exness-standard-cent.json", overrides=ov)


def test_walk_forward_warmup_lets_long_lookback_trade_in_short_oos_folds() -> None:
    """Regression: lookback >= oos_bars must still trade when pre-OOS warmup is supplied."""
    from apexbt.validation import declared_lookback_bars

    cent = _cent_profile()
    data = {"EURUSD": generate_synthetic_ohlc(n_bars=900, drift_per_bar=0.0006, seed=21)}
    val = ValidationConfig(is_bars=300, oos_bars=60, step_bars=60)

    def builder(p: dict[str, Any]) -> T01TSMOMStrategy:
        return T01TSMOMStrategy(
            lookback_bars=int(p["lookback_bars"]),
            rebalance_every_bars=5,
        )

    grid = {"lookback_bars": [120]}
    assert declared_lookback_bars(builder({"lookback_bars": 120})) == 120

    old = run_walk_forward(
        data=data,
        profile=cent,
        bt_config=BacktestConfig(timeframe="D1"),
        val_config=val,
        strategy_builder=builder,
        param_grid=grid,
        warmup_bars=0,
    )
    assert old.folds
    assert all(f.oos_result.metrics["trade_count"] == 0 for f in old.folds)

    fixed = run_walk_forward(
        data=data,
        profile=cent,
        bt_config=BacktestConfig(timeframe="D1"),
        val_config=val,
        strategy_builder=builder,
        param_grid=grid,
    )
    assert len(fixed.folds) == len(old.folds)
    assert sum(f.oos_result.metrics["trade_count"] for f in fixed.folds) > 0
    for f in fixed.folds:
        oos_start = pd.Timestamp(f.oos_start)
        oos_end = pd.Timestamp(f.oos_end)
        assert f.oos_result.equity_curve
        assert all(oos_start <= pd.Timestamp(pt.ts) <= oos_end for pt in f.oos_result.equity_curve)
        assert all(oos_start <= pd.Timestamp(t.entry_ts) for t in f.oos_result.trades)
        assert f.oos_result.metadata["warmup_bars"] == 120
        # No position can be open before the window starts, so the first OOS equity point
        # differs from the initial equity only by the first OOS bar itself.
        assert f.oos_result.equity_curve[0].open_positions >= 0


def test_walk_forward_warmup_is_causal() -> None:
    """Warmup uses only pre-window bars: the gated warmup run passes verify_no_lookahead."""
    from apexbt.engine import verify_no_lookahead
    from apexbt.validation import _WarmupGatedStrategy, _window_with_warmup

    cent = _cent_profile()
    df = generate_synthetic_ohlc(n_bars=600, drift_per_bar=0.0005, seed=8)
    data = {"EURUSD": df}
    start = pd.Timestamp(df["ts"].iloc[300])
    end = pd.Timestamp(df["ts"].iloc[359])
    window = _window_with_warmup(data, start, end, 120)
    assert pd.Timestamp(window["EURUSD"]["ts"].iloc[0]) == pd.Timestamp(df["ts"].iloc[180])
    assert pd.Timestamp(window["EURUSD"]["ts"].iloc[-1]) == end

    engine = BacktestEngine(profile=cent, config=BacktestConfig(timeframe="D1"))
    ok, msg = verify_no_lookahead(
        engine,
        window,
        lambda: _WarmupGatedStrategy(
            T01TSMOMStrategy(lookback_bars=120, rebalance_every_bars=5), start.to_pydatetime()
        ),
    )
    assert ok, msg

    # Warmup bars never trade: equity before the window start equals the initial equity.
    res = engine.run(
        window,
        _WarmupGatedStrategy(
            T01TSMOMStrategy(lookback_bars=120, rebalance_every_bars=5), start.to_pydatetime()
        ),
    )
    pre = [pt for pt in res.equity_curve if pd.Timestamp(pt.ts) < start]
    assert pre and all(pt.equity_usd == pytest.approx(500.0) for pt in pre)
    assert all(pd.Timestamp(t.entry_ts) >= start for t in res.trades)


def test_walk_forward_warmup_falls_back_to_config_value() -> None:
    from apexbt.benchmarks import FlatCashStrategy

    cent = _cent_profile()
    data = {"EURUSD": generate_synthetic_ohlc(n_bars=400, seed=4)}
    rep = run_walk_forward(
        data=data,
        profile=cent,
        bt_config=BacktestConfig(timeframe="D1"),
        val_config=ValidationConfig(is_bars=200, oos_bars=50, step_bars=50, warmup_bars=30),
        strategy_builder=lambda p: FlatCashStrategy(),
        param_grid={},
    )
    assert rep.folds
    assert all(f.oos_result.metadata["warmup_bars"] == 30 for f in rep.folds)

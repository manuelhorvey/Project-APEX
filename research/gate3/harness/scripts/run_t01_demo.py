"""End-to-end PIPELINE DEMO for Project APEX Gate 3 harness (T01 TSMOM).

IMPORTANT: This script is a pipeline verification demo on sample data, NOT Gate 3 research evidence.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from apexbt import (
    BacktestConfig,
    BacktestEngine,
    BuyAndHoldStrategy,
    CostConfig,
    FlatCashStrategy,
    ResearchOverrides,
    RiskConfig,
    T01TSMOMStrategy,
    T03HistoricalMeanStrategy,
    TrialsLedger,
    ValidationConfig,
    VolOverlayConfig,
    bootstrap_sharpe_ci,
    deflated_sharpe_ratio,
    equity_returns,
    hansens_spa_test,
    load_manifest,
    load_profile,
    load_universe,
    monte_carlo_trade_resampling,
    run_cost_sensitivity,
    run_walk_forward,
    save_run_report,
    verify_no_lookahead,
    whites_reality_check,
)
from apexbt.data import default_data_root, default_profiles_dir

HARNESS_ROOT = Path(__file__).resolve().parent.parent
PROFILES_DIR = default_profiles_dir()
GATE3_DATA_DIR = default_data_root()
FIXTURES_DIR = HARNESS_ROOT / "tests" / "fixtures"
OUT_DIR = HARNESS_ROOT / "demo_output"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Prefer Gate 3 shared data if manifest.json exists; else use local Yahoo D1 fixtures
    if (GATE3_DATA_DIR / "manifest.json").exists() and load_manifest(GATE3_DATA_DIR):
        data_root = GATE3_DATA_DIR
        data_label = "gate3_shared_data"
    else:
        data_root = FIXTURES_DIR
        data_label = "yahoo_5y_d1_fixtures"

    symbols = ["EURUSD", "USDJPY", "XAUUSD"]
    data = load_universe(symbols, "D1", data_root=data_root)

    # Explicit, auditable research override for public-web Exness profiles (SYMBOL_VOLUME_STEP=null)
    overrides = ResearchOverrides(volume_step_fallback=0.01)
    profiles = {
        "exness-standard": load_profile(PROFILES_DIR / "exness-standard.json", overrides=overrides),
        "exness-standard-cent": load_profile(
            PROFILES_DIR / "exness-standard-cent.json", overrides=overrides
        ),
    }

    bt_cfg = BacktestConfig(
        timeframe="D1",
        bars_per_year=252.0,
        risk=RiskConfig(initial_equity_usd=500.0),
        costs=CostConfig(spread_stress_mult=1.0),
        vol_overlay=VolOverlayConfig(enabled=False),
        overrides=overrides,
    )

    summary: dict[str, object] = {
        "notice": "PIPELINE DEMO ONLY — NOT GATE 3 RESEARCH EVIDENCE",
        "data_source": data_label,
        "symbols": symbols,
        "bars_per_symbol": {s: len(df) for s, df in data.items()},
        "profiles": {},
    }

    profiles_out: dict[str, object] = {}
    for pid, prof in profiles.items():
        engine = BacktestEngine(profile=prof, config=bt_cfg)

        # 1. Causal look-ahead self-test
        la_ok, la_msg = verify_no_lookahead(
            engine,
            data,
            lambda: T01TSMOMStrategy(lookback_bars=126, rebalance_every_bars=21),
        )
        assert la_ok, f"Look-ahead self-test failed on {pid}: {la_msg}"

        # 2. Run T01 and mandatory benchmarks
        res_t01 = engine.run(
            data, T01TSMOMStrategy(lookback_bars=126, rebalance_every_bars=21), run_id="demo_t01"
        )
        res_t03 = engine.run(
            data,
            T03HistoricalMeanStrategy(min_history_bars=126, rebalance_every_bars=21),
            run_id="demo_t03",
        )
        res_bh = engine.run(data, BuyAndHoldStrategy(warmup_bars=15), run_id="demo_bh")
        res_flat = engine.run(data, FlatCashStrategy(), run_id="demo_flat")

        # 3. Walk-forward with locked 2026 holdout + TrialsLedger
        ledger = TrialsLedger(OUT_DIR / f"trials_{pid}.jsonl")
        val_cfg = ValidationConfig(
            holdout_start_utc="2026-01-01T00:00:00Z",
            wf_mode="rolling",
            is_bars=378,
            oos_bars=126,
            step_bars=126,
        )
        wf = run_walk_forward(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            val_config=val_cfg,
            strategy_builder=lambda p: T01TSMOMStrategy(
                lookback_bars=int(p["lookback_bars"]), rebalance_every_bars=21
            ),
            param_grid={"lookback_bars": [63, 126, 252]},
            ledger=ledger,
        )

        # 4. Cost sensitivity (1x / 1.5x / 2x)
        cost_sens = run_cost_sensitivity(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            strategy_factory=lambda: T01TSMOMStrategy(lookback_bars=126, rebalance_every_bars=21),
            multipliers=(1.0, 1.5, 2.0),
            ledger=ledger,
        )

        # 5. Monte Carlo, Bootstrap CI, DSR, White RC & Hansen SPA vs T03
        mc = monte_carlo_trade_resampling(res_t01.trades, initial_equity=500.0, n_iter=500, seed=42)
        rets_t01 = equity_returns(res_t01.equity_curve)
        rets_t03 = equity_returns(res_t03.equity_curve)
        ci = bootstrap_sharpe_ci(rets_t01, bars_per_year=252.0, n_boot=500, seed=42)
        dsr = deflated_sharpe_ratio(
            observed_sr=float(res_t01.metrics["sharpe"]),
            n_trials=max(1, ledger.count()),
            n_obs=int(res_t01.metrics["n_bars"]),
            skew=float(res_t01.metrics["skewness"]),
            excess_kurtosis=float(res_t01.metrics["excess_kurtosis"]),
            annualized=True,
            bars_per_year=252.0,
        )
        n_common = min(len(rets_t01), len(rets_t03))
        rc = whites_reality_check(
            rets_t01[:n_common], rets_t03[:n_common], n_boot=500, avg_block_len=10.0, seed=42
        )
        spa = hansens_spa_test(
            rets_t01[:n_common], rets_t03[:n_common], n_boot=500, avg_block_len=10.0, seed=42
        )

        extra = {
            "notice": "PIPELINE DEMO ONLY — NOT RESEARCH EVIDENCE",
            "lookahead_self_test": la_msg,
            "walk_forward_folds": len(wf.folds),
            "holdout_bars_excluded": wf.holdout_bars_excluded,
            "wf_oos_sharpe_mean": round(wf.oos_sharpe_mean, 4),
            "wf_oos_return_compounded": round(wf.oos_return_compounded, 4),
            "cost_sensitivity_return": {
                f"{k}x": round(float(v.metrics["total_return"]), 4) for k, v in cost_sens.items()
            },
            "mc_max_dd_p95": round(mc.max_dd_p95, 4),
            "sharpe_95ci": [round(ci.ci_low, 3), round(ci.ci_high, 3)],
            "dsr": round(dsr.dsr, 4),
            "dsr_trials": dsr.n_trials,
            "white_rc_vs_t03_p": round(rc.p_value, 4),
            "hansen_spa_vs_t03_p_consistent": round(spa.p_consistent, 4),
            "benchmarks_total_return": {
                "T03_HISTORICAL_MEAN": round(float(res_t03.metrics["total_return"]), 4),
                "BUY_AND_HOLD": round(float(res_bh.metrics["total_return"]), 4),
                "FLAT_CASH": round(float(res_flat.metrics["total_return"]), 4),
            },
        }
        report_paths = save_run_report(
            res_t01, OUT_DIR, prefix=f"t01_demo_{pid}", extra_sections=extra
        )

        profiles_out[pid] = {
            "t01_metrics": {
                "final_equity_usd": round(float(res_t01.metrics["final_equity_usd"]), 2),
                "total_return_pct": round(100.0 * float(res_t01.metrics["total_return"]), 2),
                "cagr_pct": round(100.0 * float(res_t01.metrics["cagr"]), 2),
                "sharpe": round(float(res_t01.metrics["sharpe"]), 3),
                "max_dd_pct": round(100.0 * float(res_t01.metrics["max_drawdown"]), 2),
                "trades": int(res_t01.metrics["trade_count"]),
                "skipped_total": int(res_t01.metrics["skipped_total"]),
                "skipped_by_reason": res_t01.metrics["skipped_by_reason"],
                "total_costs_usd": round(float(res_t01.metrics["total_costs_usd"]), 2),
            },
            "validation": extra,
            "reports": {k: str(v) for k, v in report_paths.items()},
        }

    summary["profiles"] = profiles_out
    # Avoid unused numpy import warning if needed
    _ = np.float64(0.0)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

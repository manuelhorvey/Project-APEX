"""Gate 3 Specialist A: T09 BTC Donchian Channel Ensemble (D1, H4, H1) on Cent & Standard."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from typing import Any

import pandas as pd
from apexbt import (
    BacktestConfig,
    BacktestEngine,
    BuyAndHoldStrategy,
    FlatCashStrategy,
    RiskConfig,
    T01TSMOMStrategy,
    T03HistoricalMeanStrategy,
    TrialsLedger,
    VolOverlayConfig,
    equity_returns,
)
from common import (
    BTC_BARS_PER_YEAR,
    HOLDOUT_START_TS,
    OUT_DIR,
    RESULTS_DIR,
    build_cost_config,
    compute_cvar,
    compute_stat_tests,
    expand_grid,
    load_data_with_spreads,
    load_profiles,
    run_warmup_holdout,
    run_warmup_walk_forward,
    run_warmup_window,
    summarize_metrics,
)
from strategies import T09BTCDonchianEnsembleStrategy


def main() -> None:
    t0 = time.time()
    profiles = load_profiles()
    ledger = TrialsLedger(OUT_DIR / "trials_A_t09.jsonl")

    horizons = {
        "D1": {
            "is_bars": 730,
            "oos_bars": 365,
            "step_bars": 365,
            "warmup_bars": 130,
            "t01_lb": 180,
            "t01_reb": 30,
            "grid": {
                "channels": [(10, 20, 40, 80), (20, 40, 80, 120)],
                "stop_atr_mult": [2.0, 3.0],
                "mode": ["long_short", "long_only"],
            },
        },
        "H4": {
            "is_bars": 4380,
            "oos_bars": 2190,
            "step_bars": 2190,
            "warmup_bars": 350,
            "t01_lb": 1080,
            "t01_reb": 180,
            "grid": {
                "channels": [(20, 40, 80, 160), (40, 80, 160, 320)],
                "stop_atr_mult": [2.0, 3.0],
                "mode": ["long_short", "long_only"],
            },
        },
        "H1": {
            "is_bars": 17520,
            "oos_bars": 8760,
            "step_bars": 8760,
            "warmup_bars": 400,
            "t01_lb": 720,
            "t01_reb": 168,
            "grid": {
                "channels": [(24, 48, 96, 192), (48, 96, 192, 384)],
                "stop_atr_mult": [2.0, 3.0],
                "mode": ["long_short", "long_only"],
            },
        },
    }

    output: dict[str, object] = {
        "candidate": "T09_BTC_DONCHIAN",
        "symbol": "BTCUSD",
        "holdout_start": HOLDOUT_START_TS.isoformat(),
        "horizons": {},
    }
    eq_curves_out: dict[str, list[dict[str, object]]] = {}

    for tf, hcfg in horizons.items():
        data = load_data_with_spreads(["BTCUSD"], tf)
        bpy = BTC_BARS_PER_YEAR[tf]
        print(f"\n=== T09 BTCUSD {tf} (rows={len(data['BTCUSD'])}) ===")
        tf_out: dict[str, object] = {}

        for pid, prof in profiles.items():
            t_p = time.time()
            costs = build_cost_config(
                ["BTCUSD"], spread_stress_mult=1.0, btc_zero_swap=False
            )
            bt_cfg = BacktestConfig(
                timeframe=tf,
                bars_per_year=bpy,
                risk=RiskConfig(initial_equity_usd=500.0),
                costs=costs,
                vol_overlay=VolOverlayConfig(enabled=False),
            )

            # 1. T09 Walk-Forward
            wf_t09 = run_warmup_walk_forward(
                data=data,
                profile=prof,
                bt_config=bt_cfg,
                is_bars=hcfg["is_bars"],
                oos_bars=hcfg["oos_bars"],
                step_bars=hcfg["step_bars"],
                warmup_bars=hcfg["warmup_bars"],
                strategy_builder=lambda p: T09BTCDonchianEnsembleStrategy(
                    channels=tuple(p["channels"]),
                    stop_atr_mult=float(p["stop_atr_mult"]),
                    mode=str(p["mode"]),
                ),
                param_grid=hcfg["grid"],
                ledger=ledger,
                call_during_warmup=True,
            )
            nom_p = wf_t09.most_selected_params

            # 2. Benchmarks on identical OOS folds
            wf_t01 = run_warmup_walk_forward(
                data=data,
                profile=prof,
                bt_config=bt_cfg,
                is_bars=hcfg["is_bars"],
                oos_bars=hcfg["oos_bars"],
                step_bars=hcfg["step_bars"],
                warmup_bars=max(hcfg["warmup_bars"], hcfg["t01_lb"] + 10),
                strategy_builder=lambda p: T01TSMOMStrategy(
                    lookback_bars=hcfg["t01_lb"],
                    rebalance_every_bars=hcfg["t01_reb"],
                    stop_atr_mult=2.5,
                ),
                param_grid={"fixed": [1]},
                ledger=None,
            )
            wf_t03 = run_warmup_walk_forward(
                data=data,
                profile=prof,
                bt_config=bt_cfg,
                is_bars=hcfg["is_bars"],
                oos_bars=hcfg["oos_bars"],
                step_bars=hcfg["step_bars"],
                warmup_bars=max(hcfg["warmup_bars"], hcfg["t01_lb"] + 10),
                strategy_builder=lambda p: T03HistoricalMeanStrategy(
                    min_history_bars=hcfg["t01_lb"],
                    rebalance_every_bars=hcfg["t01_reb"],
                    stop_atr_mult=2.5,
                ),
                param_grid={"fixed": [1]},
                ledger=None,
            )
            wf_bh = run_warmup_walk_forward(
                data=data,
                profile=prof,
                bt_config=bt_cfg,
                is_bars=hcfg["is_bars"],
                oos_bars=hcfg["oos_bars"],
                step_bars=hcfg["step_bars"],
                warmup_bars=20,
                strategy_builder=lambda p: BuyAndHoldStrategy(warmup_bars=15),
                param_grid={"fixed": [1]},
                ledger=None,
            )
            wf_flat = run_warmup_walk_forward(
                data=data,
                profile=prof,
                bt_config=bt_cfg,
                is_bars=hcfg["is_bars"],
                oos_bars=hcfg["oos_bars"],
                step_bars=hcfg["step_bars"],
                warmup_bars=20,
                strategy_builder=lambda p: FlatCashStrategy(),
                param_grid={"fixed": [1]},
                ledger=None,
            )

            n_trials_so_far = max(1, ledger.count())
            t09_stats = compute_stat_tests(
                cand_rets=wf_t09.oos_returns,
                cand_trades=wf_t09.oos_trades,
                cand_metrics=wf_t09.stitched_metrics,
                bench_rets_map={
                    "T03_HISTORICAL_MEAN": wf_t03.oos_returns,
                    "T01_TSMOM": wf_t01.oos_returns,
                    "BUY_AND_HOLD": wf_bh.oos_returns,
                    "FLAT_CASH": wf_flat.oos_returns,
                },
                n_trials=n_trials_so_far,
                bars_per_year=bpy,
            )

            # 3. Cost sensitivity (1x/1.5x/2x) + 0-swap sensitivity + param sensitivity on OOS span
            oos_start_ts = pd.Timestamp(wf_t09.folds[0]["oos_start"])
            oos_end_ts = pd.Timestamp(wf_t09.folds[-1]["oos_end"])

            cost_sens: dict[str, Any] = {}
            for mult in (1.0, 1.5, 2.0):
                c_cfg = replace(
                    bt_cfg,
                    costs=build_cost_config(
                        ["BTCUSD"], spread_stress_mult=mult, btc_zero_swap=False
                    ),
                )
                r_c = run_warmup_window(
                    engine=BacktestEngine(prof, c_cfg),
                    data=data,
                    strategy=T09BTCDonchianEnsembleStrategy(
                        channels=tuple(nom_p["channels"]),
                        stop_atr_mult=float(nom_p["stop_atr_mult"]),
                        mode=str(nom_p["mode"]),
                    ),
                    window_start_ts=oos_start_ts,
                    window_end_ts=oos_end_ts,
                    warmup_bars=hcfg["warmup_bars"],
                    run_id=f"t09_{tf}_cost_{mult}x",
                    call_during_warmup=True,
                )
                r_c.metrics["cvar_95"] = compute_cvar(
                    equity_returns(r_c.equity_curve), 0.05
                )
                ledger.record(r_c, split="sensitivity", bars_per_year=bpy)
                cost_sens[f"{mult}x"] = summarize_metrics(r_c.metrics)

            # 0-swap sensitivity (Exness swap-free crypto tier)
            z_cfg = replace(
                bt_cfg,
                costs=build_cost_config(
                    ["BTCUSD"], spread_stress_mult=1.0, btc_zero_swap=True
                ),
            )
            r_z = run_warmup_window(
                engine=BacktestEngine(prof, z_cfg),
                data=data,
                strategy=T09BTCDonchianEnsembleStrategy(
                    channels=tuple(nom_p["channels"]),
                    stop_atr_mult=float(nom_p["stop_atr_mult"]),
                    mode=str(nom_p["mode"]),
                ),
                window_start_ts=oos_start_ts,
                window_end_ts=oos_end_ts,
                warmup_bars=hcfg["warmup_bars"],
                run_id=f"t09_{tf}_zero_swap",
                call_during_warmup=True,
            )
            r_z.metrics["cvar_95"] = compute_cvar(
                equity_returns(r_z.equity_curve), 0.05
            )
            cost_sens["1.0x_zero_swap_sensitivity"] = summarize_metrics(r_z.metrics)

            # Parameter sensitivity (full 8-config grid on OOS span)
            param_sens: list[dict[str, Any]] = []
            eng_base = BacktestEngine(prof, bt_cfg)
            for p in expand_grid(hcfg["grid"]):
                r_p = run_warmup_window(
                    engine=eng_base,
                    data=data,
                    strategy=T09BTCDonchianEnsembleStrategy(
                        channels=tuple(p["channels"]),
                        stop_atr_mult=float(p["stop_atr_mult"]),
                        mode=str(p["mode"]),
                    ),
                    window_start_ts=oos_start_ts,
                    window_end_ts=oos_end_ts,
                    warmup_bars=hcfg["warmup_bars"],
                    run_id=f"t09_{tf}_grid",
                    call_during_warmup=True,
                )
                r_p.metrics["cvar_95"] = compute_cvar(
                    equity_returns(r_p.equity_curve), 0.05
                )
                ledger.record(r_p, split="sensitivity", bars_per_year=bpy)
                param_sens.append(
                    {"params": p, "metrics": summarize_metrics(r_p.metrics)}
                )

            # 4. ONE-SHOT LOCKED HOLDOUT (2025-01-01 -> 2026-12-24)
            ho_t09 = run_warmup_holdout(
                data=data,
                profile=prof,
                bt_config=bt_cfg,
                strategy=T09BTCDonchianEnsembleStrategy(
                    channels=tuple(nom_p["channels"]),
                    stop_atr_mult=float(nom_p["stop_atr_mult"]),
                    mode=str(nom_p["mode"]),
                ),
                warmup_bars=hcfg["warmup_bars"],
                run_id=f"holdout_t09_{tf}_{pid}",
                ledger=ledger,
                call_during_warmup=True,
            )
            ho_bh = run_warmup_holdout(
                data=data,
                profile=prof,
                bt_config=bt_cfg,
                strategy=BuyAndHoldStrategy(warmup_bars=15),
                warmup_bars=20,
                run_id=f"holdout_bh_{tf}_{pid}",
                ledger=None,
            )
            ho_t01 = run_warmup_holdout(
                data=data,
                profile=prof,
                bt_config=bt_cfg,
                strategy=T01TSMOMStrategy(
                    lookback_bars=hcfg["t01_lb"],
                    rebalance_every_bars=hcfg["t01_reb"],
                    stop_atr_mult=2.5,
                ),
                warmup_bars=max(hcfg["warmup_bars"], hcfg["t01_lb"] + 10),
                run_id=f"holdout_t01_{tf}_{pid}",
                ledger=None,
            )

            # Save equity curves (downsample H1 to daily for compact JSON)
            step_eq = 24 if tf == "H1" else (6 if tf == "H4" else 1)
            if pid == "exness-standard-cent":
                eq_curves_out[f"cent_t09_{tf}_oos"] = [
                    {"ts": pt.ts.isoformat(), "equity": round(pt.equity_usd, 2)}
                    for pt in wf_t09.oos_equity_curve[::step_eq]
                ]
                eq_curves_out[f"cent_bh_{tf}_oos"] = [
                    {"ts": pt.ts.isoformat(), "equity": round(pt.equity_usd, 2)}
                    for pt in wf_bh.oos_equity_curve[::step_eq]
                ]
                eq_curves_out[f"cent_t09_{tf}_holdout"] = [
                    {"ts": pt.ts.isoformat(), "equity": round(pt.equity_usd, 2)}
                    for pt in ho_t09.equity_curve[::step_eq]
                ]
                eq_curves_out[f"cent_bh_{tf}_holdout"] = [
                    {"ts": pt.ts.isoformat(), "equity": round(pt.equity_usd, 2)}
                    for pt in ho_bh.equity_curve[::step_eq]
                ]

            tf_out[pid] = {
                "t09_wf": {
                    "nominated_params": nom_p,
                    "n_folds": len(wf_t09.folds),
                    "n_is_trials": wf_t09.n_is_trials,
                    "holdout_bars_excluded": wf_t09.holdout_bars_excluded,
                    "oos_metrics": summarize_metrics(wf_t09.stitched_metrics),
                    "stat_tests": t09_stats,
                    "folds": wf_t09.folds,
                },
                "benchmarks_oos": {
                    "T01_TSMOM": summarize_metrics(wf_t01.stitched_metrics),
                    "T03_HISTORICAL_MEAN": summarize_metrics(wf_t03.stitched_metrics),
                    "BUY_AND_HOLD": summarize_metrics(wf_bh.stitched_metrics),
                    "FLAT_CASH": summarize_metrics(wf_flat.stitched_metrics),
                },
                "cost_sensitivity": cost_sens,
                "param_sensitivity": param_sens,
                "holdout": {
                    "T09": summarize_metrics(ho_t09.metrics),
                    "T01_TSMOM": summarize_metrics(ho_t01.metrics),
                    "BUY_AND_HOLD": summarize_metrics(ho_bh.metrics),
                },
            }
            print(
                f"  [{tf} {pid}] ({time.time() - t_p:.1f}s) "
                f"OOS Sharpe={wf_t09.stitched_metrics['sharpe']:.3f}, ret={100 * wf_t09.stitched_metrics['total_return']:.1f}%, "
                f"trades={wf_t09.stitched_metrics['trade_count']}, skips={wf_t09.stitched_metrics['skipped_total']} | "
                f"Holdout Sharpe={ho_t09.metrics['sharpe']:.3f}, ret={100 * ho_t09.metrics['total_return']:.1f}%, "
                f"trades={ho_t09.metrics['trade_count']} | nom={nom_p}"
            )

        output["horizons"][tf] = tf_out

    output["total_trials_logged_t09"] = ledger.count()
    (RESULTS_DIR / "t09_btc.json").write_text(
        json.dumps(output, indent=2), encoding="utf-8"
    )
    (RESULTS_DIR / "t09_equity_curves.json").write_text(
        json.dumps(eq_curves_out), encoding="utf-8"
    )
    print(
        f"\nSaved t09_btc.json ({ledger.count()} trials) in {time.time() - t0:.1f}s total."
    )


if __name__ == "__main__":
    main()

"""Gate 3 Specialist A: D1 Multi-Asset T02, T01, Benchmarks, Single-Instrument & DR-04."""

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
    BARS_PER_YEAR,
    CENT_SYMBOLS,
    HOLDOUT_START_TS,
    OUT_DIR,
    RESULTS_DIR,
    STANDARD_SYMBOLS,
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
from strategies import T02MultiHorizonTrendStrategy


def main() -> None:
    t0 = time.time()
    profiles = load_profiles()
    ledger = TrialsLedger(OUT_DIR / "trials_A_d1.jsonl")

    # Pre-load all 21 D1 symbols with pre-2011 warmup history intact (start 2009-01-01)
    all_data = load_data_with_spreads(
        STANDARD_SYMBOLS, "D1", start_utc="2009-01-01T00:00:00Z"
    )
    print(f"Loaded {len(all_data)} D1 symbols in {time.time() - t0:.2f}s")

    dev_start = "2011-01-01T00:00:00Z"
    is_bars = 756
    oos_bars = 252
    step_bars = 252
    warmup_bars = 260
    bpy = BARS_PER_YEAR["D1"]

    t02_grid = {
        "rebalance_every_bars": [5, 21],
        "stop_atr_mult": [1.5, 2.5],
        "slot_strength": [0.5, 1.0],
    }
    t01_grid = {
        "stop_atr_mult": [1.5, 2.5],
    }

    output: dict[str, object] = {
        "horizon": "D1",
        "dev_start": dev_start,
        "holdout_start": HOLDOUT_START_TS.isoformat(),
        "wf_config": {
            "mode": "rolling",
            "is_bars": is_bars,
            "oos_bars": oos_bars,
            "step_bars": step_bars,
            "warmup_bars": warmup_bars,
        },
        "profiles": {},
    }

    eq_curves_out: dict[str, list[dict[str, object]]] = {}

    for pid, prof in profiles.items():
        syms = CENT_SYMBOLS if pid == "exness-standard-cent" else STANDARD_SYMBOLS
        data = {s: all_data[s] for s in syms if s in all_data}
        costs = build_cost_config(syms, spread_stress_mult=1.0)
        bt_cfg = BacktestConfig(
            timeframe="D1",
            bars_per_year=bpy,
            risk=RiskConfig(initial_equity_usd=500.0),
            costs=costs,
            vol_overlay=VolOverlayConfig(enabled=False),
        )

        print(f"\n--- Running D1 on {pid} ({len(data)} symbols) ---")
        t_p = time.time()

        # 1. T02 Walk-Forward
        wf_t02 = run_warmup_walk_forward(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            is_bars=is_bars,
            oos_bars=oos_bars,
            step_bars=step_bars,
            warmup_bars=warmup_bars,
            strategy_builder=lambda p: T02MultiHorizonTrendStrategy(
                lookbacks=(21, 63, 252),
                rebalance_every_bars=int(p["rebalance_every_bars"]),
                stop_atr_mult=float(p["stop_atr_mult"]),
                slot_strength=float(p["slot_strength"]),
            ),
            param_grid=t02_grid,
            ledger=ledger,
            dev_start_utc=dev_start,
        )
        nom_t02_p = wf_t02.most_selected_params
        print(
            f"  T02 WF done: OOS Sharpe={wf_t02.stitched_metrics['sharpe']:.3f}, ret={100 * wf_t02.stitched_metrics['total_return']:.1f}%, trades={wf_t02.stitched_metrics['trade_count']}, nom={nom_t02_p}"
        )

        # 2. T01 Baseline Walk-Forward
        wf_t01 = run_warmup_walk_forward(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            is_bars=is_bars,
            oos_bars=oos_bars,
            step_bars=step_bars,
            warmup_bars=warmup_bars,
            strategy_builder=lambda p: T01TSMOMStrategy(
                lookback_bars=252,
                rebalance_every_bars=21,
                stop_atr_mult=float(p["stop_atr_mult"]),
            ),
            param_grid=t01_grid,
            ledger=ledger,
            dev_start_utc=dev_start,
        )
        nom_t01_p = wf_t01.most_selected_params
        print(
            f"  T01 WF done: OOS Sharpe={wf_t01.stitched_metrics['sharpe']:.3f}, ret={100 * wf_t01.stitched_metrics['total_return']:.1f}%, trades={wf_t01.stitched_metrics['trade_count']}"
        )

        # 3. Benchmarks on identical OOS folds
        wf_t03 = run_warmup_walk_forward(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            is_bars=is_bars,
            oos_bars=oos_bars,
            step_bars=step_bars,
            warmup_bars=warmup_bars,
            strategy_builder=lambda p: T03HistoricalMeanStrategy(
                min_history_bars=252, rebalance_every_bars=21, stop_atr_mult=2.0
            ),
            param_grid={"fixed": [1]},
            ledger=None,
            dev_start_utc=dev_start,
        )
        wf_bh = run_warmup_walk_forward(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            is_bars=is_bars,
            oos_bars=oos_bars,
            step_bars=step_bars,
            warmup_bars=warmup_bars,
            strategy_builder=lambda p: BuyAndHoldStrategy(warmup_bars=15),
            param_grid={"fixed": [1]},
            ledger=None,
            dev_start_utc=dev_start,
        )
        wf_flat = run_warmup_walk_forward(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            is_bars=is_bars,
            oos_bars=oos_bars,
            step_bars=step_bars,
            warmup_bars=warmup_bars,
            strategy_builder=lambda p: FlatCashStrategy(),
            param_grid={"fixed": [1]},
            ledger=None,
            dev_start_utc=dev_start,
        )

        # 4. Statistical tests vs benchmarks (OOS stitched)
        n_trials_so_far = max(1, ledger.count())
        bench_rets = {
            "T03_HISTORICAL_MEAN": wf_t03.oos_returns,
            "T01_TSMOM": wf_t01.oos_returns,
            "BUY_AND_HOLD": wf_bh.oos_returns,
            "FLAT_CASH": wf_flat.oos_returns,
        }
        t02_stats = compute_stat_tests(
            cand_rets=wf_t02.oos_returns,
            cand_trades=wf_t02.oos_trades,
            cand_metrics=wf_t02.stitched_metrics,
            bench_rets_map=bench_rets,
            n_trials=n_trials_so_far,
            bars_per_year=bpy,
        )
        t01_stats = compute_stat_tests(
            cand_rets=wf_t01.oos_returns,
            cand_trades=wf_t01.oos_trades,
            cand_metrics=wf_t01.stitched_metrics,
            bench_rets_map={
                "T03_HISTORICAL_MEAN": wf_t03.oos_returns,
                "BUY_AND_HOLD": wf_bh.oos_returns,
            },
            n_trials=n_trials_so_far,
            bars_per_year=bpy,
        )

        # 5. Cost sensitivity (1.0x / 1.5x / 2.0x) on OOS period (2014 -> 2024-12-31) with nominated T02
        oos_start_ts = pd.Timestamp(wf_t02.folds[0]["oos_start"])
        oos_end_ts = pd.Timestamp(wf_t02.folds[-1]["oos_end"])
        cost_sens_out: dict[str, Any] = {}
        for mult in (1.0, 1.5, 2.0):
            c_cfg = replace(
                bt_cfg, costs=build_cost_config(syms, spread_stress_mult=mult)
            )
            eng_c = BacktestEngine(prof, c_cfg)
            r_c = run_warmup_window(
                engine=eng_c,
                data=data,
                strategy=T02MultiHorizonTrendStrategy(
                    lookbacks=(21, 63, 252),
                    rebalance_every_bars=int(nom_t02_p["rebalance_every_bars"]),
                    stop_atr_mult=float(nom_t02_p["stop_atr_mult"]),
                    slot_strength=float(nom_t02_p["slot_strength"]),
                ),
                window_start_ts=oos_start_ts,
                window_end_ts=oos_end_ts,
                warmup_bars=warmup_bars,
                run_id=f"t02_cost_{mult}x",
            )
            r_c.metrics["cvar_95"] = compute_cvar(
                equity_returns(r_c.equity_curve), 0.05
            )
            ledger.record(r_c, split="sensitivity", bars_per_year=bpy)
            cost_sens_out[f"{mult}x"] = summarize_metrics(r_c.metrics)

        # 6. Parameter sensitivity across full 8-config grid on OOS span (2014-2024)
        param_sens_out: list[dict[str, Any]] = []
        eng_base = BacktestEngine(prof, bt_cfg)
        for p in expand_grid(t02_grid):
            r_p = run_warmup_window(
                engine=eng_base,
                data=data,
                strategy=T02MultiHorizonTrendStrategy(
                    lookbacks=(21, 63, 252),
                    rebalance_every_bars=int(p["rebalance_every_bars"]),
                    stop_atr_mult=float(p["stop_atr_mult"]),
                    slot_strength=float(p["slot_strength"]),
                ),
                window_start_ts=oos_start_ts,
                window_end_ts=oos_end_ts,
                warmup_bars=warmup_bars,
                run_id=f"t02_grid_{p['rebalance_every_bars']}_{p['stop_atr_mult']}_{p['slot_strength']}",
            )
            r_p.metrics["cvar_95"] = compute_cvar(
                equity_returns(r_p.equity_curve), 0.05
            )
            ledger.record(r_p, split="sensitivity", bars_per_year=bpy)
            param_sens_out.append(
                {"params": p, "metrics": summarize_metrics(r_p.metrics)}
            )

        # 7. DR-04 Volatility-Scaling Overlay comparison on OOS span (2014-2024)
        dr04_out: dict[str, Any] = {}
        for label, vol_cfg in [
            ("unscaled", VolOverlayConfig(enabled=False)),
            (
                "ewma_vol_10pct",
                VolOverlayConfig(
                    enabled=True,
                    target_annual_vol=0.10,
                    ewma_halflife_bars=20,
                    bars_per_year=bpy,
                ),
            ),
            (
                "ewma_vol_15pct",
                VolOverlayConfig(
                    enabled=True,
                    target_annual_vol=0.15,
                    ewma_halflife_bars=20,
                    bars_per_year=bpy,
                ),
            ),
        ]:
            v_bt = replace(bt_cfg, vol_overlay=vol_cfg)
            eng_v = BacktestEngine(prof, v_bt)
            r_v = run_warmup_window(
                engine=eng_v,
                data=data,
                strategy=T02MultiHorizonTrendStrategy(
                    lookbacks=(21, 63, 252),
                    rebalance_every_bars=int(nom_t02_p["rebalance_every_bars"]),
                    stop_atr_mult=float(nom_t02_p["stop_atr_mult"]),
                    slot_strength=float(nom_t02_p["slot_strength"]),
                ),
                window_start_ts=oos_start_ts,
                window_end_ts=oos_end_ts,
                warmup_bars=warmup_bars,
                run_id=f"t02_dr04_{label}",
            )
            r_v.metrics["cvar_95"] = compute_cvar(
                equity_returns(r_v.equity_curve), 0.05
            )
            ledger.record(r_v, split="sensitivity", bars_per_year=bpy)
            dr04_out[label] = summarize_metrics(r_v.metrics)
            if pid == "exness-standard-cent" and label in (
                "unscaled",
                "ewma_vol_10pct",
            ):
                eq_curves_out[f"cent_t02_oos_{label}"] = [
                    {"ts": pt.ts.isoformat(), "equity": round(pt.equity_usd, 2)}
                    for pt in r_v.equity_curve
                ]

        # 8. Single-Instrument Contribution (standalone on each symbol over OOS span 2014-2024)
        single_inst_out: dict[str, Any] = {}
        for sym in syms:
            if sym not in data:
                continue
            r_s = run_warmup_window(
                engine=eng_base,
                data={sym: data[sym]},
                strategy=T02MultiHorizonTrendStrategy(
                    lookbacks=(21, 63, 252),
                    rebalance_every_bars=int(nom_t02_p["rebalance_every_bars"]),
                    stop_atr_mult=float(nom_t02_p["stop_atr_mult"]),
                    slot_strength=1.0,  # single-instrument standalone uses full 1% budget
                ),
                window_start_ts=oos_start_ts,
                window_end_ts=oos_end_ts,
                warmup_bars=warmup_bars,
                run_id=f"t02_single_{sym}",
            )
            r_s.metrics["cvar_95"] = compute_cvar(
                equity_returns(r_s.equity_curve), 0.05
            )
            single_inst_out[sym] = summarize_metrics(r_s.metrics)

        # 9. ONE-SHOT LOCKED HOLDOUT (2025-01-01 -> end)
        ho_t02_unscaled = run_warmup_holdout(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            strategy=T02MultiHorizonTrendStrategy(
                lookbacks=(21, 63, 252),
                rebalance_every_bars=int(nom_t02_p["rebalance_every_bars"]),
                stop_atr_mult=float(nom_t02_p["stop_atr_mult"]),
                slot_strength=float(nom_t02_p["slot_strength"]),
            ),
            warmup_bars=warmup_bars,
            run_id=f"holdout_t02_unscaled_{pid}",
            ledger=ledger,
        )
        ho_t02_vol10 = run_warmup_holdout(
            data=data,
            profile=prof,
            bt_config=replace(
                bt_cfg,
                vol_overlay=VolOverlayConfig(
                    enabled=True,
                    target_annual_vol=0.10,
                    ewma_halflife_bars=20,
                    bars_per_year=bpy,
                ),
            ),
            strategy=T02MultiHorizonTrendStrategy(
                lookbacks=(21, 63, 252),
                rebalance_every_bars=int(nom_t02_p["rebalance_every_bars"]),
                stop_atr_mult=float(nom_t02_p["stop_atr_mult"]),
                slot_strength=float(nom_t02_p["slot_strength"]),
            ),
            warmup_bars=warmup_bars,
            run_id=f"holdout_t02_vol10_{pid}",
            ledger=ledger,
        )
        ho_t01 = run_warmup_holdout(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            strategy=T01TSMOMStrategy(
                lookback_bars=252,
                rebalance_every_bars=21,
                stop_atr_mult=float(nom_t01_p["stop_atr_mult"]),
            ),
            warmup_bars=warmup_bars,
            run_id=f"holdout_t01_{pid}",
            ledger=ledger,
        )
        ho_t03 = run_warmup_holdout(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            strategy=T03HistoricalMeanStrategy(
                min_history_bars=252, rebalance_every_bars=21, stop_atr_mult=2.0
            ),
            warmup_bars=warmup_bars,
            run_id=f"holdout_t03_{pid}",
            ledger=None,
        )
        ho_bh = run_warmup_holdout(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            strategy=BuyAndHoldStrategy(warmup_bars=15),
            warmup_bars=warmup_bars,
            run_id=f"holdout_bh_{pid}",
            ledger=None,
        )

        # Save equity curves for plotting
        eq_curves_out[f"{pid}_t02_wf_oos"] = [
            {"ts": pt.ts.isoformat(), "equity": round(pt.equity_usd, 2)}
            for pt in wf_t02.oos_equity_curve
        ]
        eq_curves_out[f"{pid}_t01_wf_oos"] = [
            {"ts": pt.ts.isoformat(), "equity": round(pt.equity_usd, 2)}
            for pt in wf_t01.oos_equity_curve
        ]
        eq_curves_out[f"{pid}_t03_wf_oos"] = [
            {"ts": pt.ts.isoformat(), "equity": round(pt.equity_usd, 2)}
            for pt in wf_t03.oos_equity_curve
        ]
        eq_curves_out[f"{pid}_bh_wf_oos"] = [
            {"ts": pt.ts.isoformat(), "equity": round(pt.equity_usd, 2)}
            for pt in wf_bh.oos_equity_curve
        ]
        eq_curves_out[f"{pid}_t02_holdout"] = [
            {"ts": pt.ts.isoformat(), "equity": round(pt.equity_usd, 2)}
            for pt in ho_t02_unscaled.equity_curve
        ]
        eq_curves_out[f"{pid}_t02_vol10_holdout"] = [
            {"ts": pt.ts.isoformat(), "equity": round(pt.equity_usd, 2)}
            for pt in ho_t02_vol10.equity_curve
        ]
        eq_curves_out[f"{pid}_t01_holdout"] = [
            {"ts": pt.ts.isoformat(), "equity": round(pt.equity_usd, 2)}
            for pt in ho_t01.equity_curve
        ]
        eq_curves_out[f"{pid}_t03_holdout"] = [
            {"ts": pt.ts.isoformat(), "equity": round(pt.equity_usd, 2)}
            for pt in ho_t03.equity_curve
        ]

        output["profiles"][pid] = {
            "n_symbols": len(data),
            "t02_wf": {
                "nominated_params": nom_t02_p,
                "n_folds": len(wf_t02.folds),
                "n_is_trials": wf_t02.n_is_trials,
                "holdout_bars_excluded": wf_t02.holdout_bars_excluded,
                "oos_metrics": summarize_metrics(wf_t02.stitched_metrics),
                "stat_tests": t02_stats,
                "folds": wf_t02.folds,
            },
            "t01_wf": {
                "nominated_params": nom_t01_p,
                "oos_metrics": summarize_metrics(wf_t01.stitched_metrics),
                "stat_tests": t01_stats,
            },
            "benchmarks_oos": {
                "T03_HISTORICAL_MEAN": summarize_metrics(wf_t03.stitched_metrics),
                "BUY_AND_HOLD": summarize_metrics(wf_bh.stitched_metrics),
                "FLAT_CASH": summarize_metrics(wf_flat.stitched_metrics),
            },
            "cost_sensitivity_t02": cost_sens_out,
            "param_sensitivity_t02": param_sens_out,
            "dr04_vol_overlay_t02": dr04_out,
            "single_instrument_t02": single_inst_out,
            "holdout": {
                "T02_unscaled": summarize_metrics(ho_t02_unscaled.metrics),
                "T02_vol10": summarize_metrics(ho_t02_vol10.metrics),
                "T01_baseline": summarize_metrics(ho_t01.metrics),
                "T03_HISTORICAL_MEAN": summarize_metrics(ho_t03.metrics),
                "BUY_AND_HOLD": summarize_metrics(ho_bh.metrics),
            },
        }
        print(
            f"  {pid} completed in {time.time() - t_p:.1f}s | Holdout T02 Sharpe={ho_t02_unscaled.metrics['sharpe']:.3f}, ret={100 * ho_t02_unscaled.metrics['total_return']:.1f}%"
        )

    output["total_trials_logged_d1"] = ledger.count()
    (RESULTS_DIR / "d1_t02_t01.json").write_text(
        json.dumps(output, indent=2), encoding="utf-8"
    )
    (RESULTS_DIR / "d1_equity_curves.json").write_text(
        json.dumps(eq_curves_out), encoding="utf-8"
    )
    print(
        f"\nSaved d1_t02_t01.json ({ledger.count()} trials logged) in {time.time() - t0:.1f}s total."
    )


if __name__ == "__main__":
    main()

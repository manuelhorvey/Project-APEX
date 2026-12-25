"""Gate 3 Specialist A: H4 & H1 Multi-Asset T02, T01, Benchmarks, DR-04 & Holdout."""

from __future__ import annotations

import json
import time
from dataclasses import replace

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
    build_cost_config,
    compute_cvar,
    compute_stat_tests,
    load_data_with_spreads,
    load_profiles,
    run_warmup_holdout,
    run_warmup_walk_forward,
    run_warmup_window,
    summarize_metrics,
)
from strategies import T02MultiHorizonTrendStrategy

H1_CORE_SYMBOLS = [
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "AUDUSD",
    "USDCAD",
    "XAUUSD",
    "WTI",
    "BTCUSD",
]


def run_horizon(
    *,
    tf: str,
    symbols_by_profile: dict[str, list[str]],
    load_start_utc: str,
    dev_start_utc: str,
    is_bars: int,
    oos_bars: int,
    step_bars: int,
    warmup_bars: int,
    t02_grid: dict[str, list[object]],
    t01_lb: int,
    t01_reb: int,
    ledger: TrialsLedger,
) -> dict[str, object]:
    profiles = load_profiles()
    bpy = BARS_PER_YEAR[tf]
    all_syms = sorted(set().union(*symbols_by_profile.values()))
    t0 = time.time()
    all_data = load_data_with_spreads(all_syms, tf, start_utc=load_start_utc)
    print(f"\n=== {tf}: Loaded {len(all_data)} symbols in {time.time() - t0:.2f}s ===")

    out: dict[str, object] = {
        "horizon": tf,
        "dev_start": dev_start_utc,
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

    for pid, prof in profiles.items():
        t_p = time.time()
        syms = [s for s in symbols_by_profile[pid] if s in all_data]
        data = {s: all_data[s] for s in syms}
        costs = build_cost_config(syms, spread_stress_mult=1.0)
        bt_cfg = BacktestConfig(
            timeframe=tf,
            bars_per_year=bpy,
            risk=RiskConfig(initial_equity_usd=500.0),
            costs=costs,
            vol_overlay=VolOverlayConfig(enabled=False),
        )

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
                lookbacks=tuple(p["lookbacks"]),
                rebalance_every_bars=int(p["rebalance_every_bars"]),
                stop_atr_mult=float(p["stop_atr_mult"]),
                slot_strength=float(p["slot_strength"]),
            ),
            param_grid=t02_grid,
            ledger=ledger,
            dev_start_utc=dev_start_utc,
        )
        nom_p = wf_t02.most_selected_params

        # 2. T01 Baseline Walk-Forward (2 stop mults)
        wf_t01 = run_warmup_walk_forward(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            is_bars=is_bars,
            oos_bars=oos_bars,
            step_bars=step_bars,
            warmup_bars=warmup_bars,
            strategy_builder=lambda p: T01TSMOMStrategy(
                lookback_bars=t01_lb,
                rebalance_every_bars=t01_reb,
                stop_atr_mult=float(p["stop_atr_mult"]),
            ),
            param_grid={"stop_atr_mult": [1.5, 2.5]},
            ledger=ledger,
            dev_start_utc=dev_start_utc,
        )
        nom_t01_p = wf_t01.most_selected_params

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
                min_history_bars=t01_lb, rebalance_every_bars=t01_reb, stop_atr_mult=2.0
            ),
            param_grid={"fixed": [1]},
            ledger=None,
            dev_start_utc=dev_start_utc,
        )
        wf_bh = run_warmup_walk_forward(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            is_bars=is_bars,
            oos_bars=oos_bars,
            step_bars=step_bars,
            warmup_bars=20,
            strategy_builder=lambda p: BuyAndHoldStrategy(warmup_bars=15),
            param_grid={"fixed": [1]},
            ledger=None,
            dev_start_utc=dev_start_utc,
        )
        wf_flat = run_warmup_walk_forward(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            is_bars=is_bars,
            oos_bars=oos_bars,
            step_bars=step_bars,
            warmup_bars=20,
            strategy_builder=lambda p: FlatCashStrategy(),
            param_grid={"fixed": [1]},
            ledger=None,
            dev_start_utc=dev_start_utc,
        )

        n_trials_so_far = max(1, ledger.count())
        t02_stats = compute_stat_tests(
            cand_rets=wf_t02.oos_returns,
            cand_trades=wf_t02.oos_trades,
            cand_metrics=wf_t02.stitched_metrics,
            bench_rets_map={
                "T03_HISTORICAL_MEAN": wf_t03.oos_returns,
                "T01_TSMOM": wf_t01.oos_returns,
                "BUY_AND_HOLD": wf_bh.oos_returns,
                "FLAT_CASH": wf_flat.oos_returns,
            },
            n_trials=n_trials_so_far,
            bars_per_year=bpy,
        )

        # 4. Cost sensitivity (1.0x / 1.5x / 2.0x) & DR-04 on OOS span
        oos_start_ts = pd.Timestamp(wf_t02.folds[0]["oos_start"])
        oos_end_ts = pd.Timestamp(wf_t02.folds[-1]["oos_end"])

        cost_sens: dict[str, object] = {}
        for mult in (1.0, 1.5, 2.0):
            c_cfg = replace(
                bt_cfg, costs=build_cost_config(syms, spread_stress_mult=mult)
            )
            r_c = run_warmup_window(
                engine=BacktestEngine(prof, c_cfg),
                data=data,
                strategy=T02MultiHorizonTrendStrategy(
                    lookbacks=tuple(nom_p["lookbacks"]),
                    rebalance_every_bars=int(nom_p["rebalance_every_bars"]),
                    stop_atr_mult=float(nom_p["stop_atr_mult"]),
                    slot_strength=float(nom_p["slot_strength"]),
                ),
                window_start_ts=oos_start_ts,
                window_end_ts=oos_end_ts,
                warmup_bars=warmup_bars,
                run_id=f"t02_{tf}_cost_{mult}x",
            )
            r_c.metrics["cvar_95"] = compute_cvar(
                equity_returns(r_c.equity_curve), 0.05
            )
            ledger.record(r_c, split="sensitivity", bars_per_year=bpy)
            cost_sens[f"{mult}x"] = summarize_metrics(r_c.metrics)

        dr04_out: dict[str, object] = {}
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
        ]:
            v_bt = replace(bt_cfg, vol_overlay=vol_cfg)
            r_v = run_warmup_window(
                engine=BacktestEngine(prof, v_bt),
                data=data,
                strategy=T02MultiHorizonTrendStrategy(
                    lookbacks=tuple(nom_p["lookbacks"]),
                    rebalance_every_bars=int(nom_p["rebalance_every_bars"]),
                    stop_atr_mult=float(nom_p["stop_atr_mult"]),
                    slot_strength=float(nom_p["slot_strength"]),
                ),
                window_start_ts=oos_start_ts,
                window_end_ts=oos_end_ts,
                warmup_bars=warmup_bars,
                run_id=f"t02_{tf}_dr04_{label}",
            )
            r_v.metrics["cvar_95"] = compute_cvar(
                equity_returns(r_v.equity_curve), 0.05
            )
            ledger.record(r_v, split="sensitivity", bars_per_year=bpy)
            dr04_out[label] = summarize_metrics(r_v.metrics)

        # 5. ONE-SHOT LOCKED HOLDOUT
        ho_t02 = run_warmup_holdout(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            strategy=T02MultiHorizonTrendStrategy(
                lookbacks=tuple(nom_p["lookbacks"]),
                rebalance_every_bars=int(nom_p["rebalance_every_bars"]),
                stop_atr_mult=float(nom_p["stop_atr_mult"]),
                slot_strength=float(nom_p["slot_strength"]),
            ),
            warmup_bars=warmup_bars,
            run_id=f"holdout_t02_{tf}_{pid}",
            ledger=ledger,
        )
        ho_t01 = run_warmup_holdout(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            strategy=T01TSMOMStrategy(
                lookback_bars=t01_lb,
                rebalance_every_bars=t01_reb,
                stop_atr_mult=float(nom_t01_p["stop_atr_mult"]),
            ),
            warmup_bars=warmup_bars,
            run_id=f"holdout_t01_{tf}_{pid}",
            ledger=ledger,
        )
        ho_t03 = run_warmup_holdout(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            strategy=T03HistoricalMeanStrategy(
                min_history_bars=t01_lb, rebalance_every_bars=t01_reb, stop_atr_mult=2.0
            ),
            warmup_bars=warmup_bars,
            run_id=f"holdout_t03_{tf}_{pid}",
            ledger=None,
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

        out["profiles"][pid] = {
            "n_symbols": len(data),
            "symbols": syms,
            "t02_wf": {
                "nominated_params": nom_p,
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
            },
            "benchmarks_oos": {
                "T03_HISTORICAL_MEAN": summarize_metrics(wf_t03.stitched_metrics),
                "BUY_AND_HOLD": summarize_metrics(wf_bh.stitched_metrics),
                "FLAT_CASH": summarize_metrics(wf_flat.stitched_metrics),
            },
            "cost_sensitivity_t02": cost_sens,
            "dr04_vol_overlay_t02": dr04_out,
            "holdout": {
                "T02": summarize_metrics(ho_t02.metrics),
                "T01_baseline": summarize_metrics(ho_t01.metrics),
                "T03_HISTORICAL_MEAN": summarize_metrics(ho_t03.metrics),
                "BUY_AND_HOLD": summarize_metrics(ho_bh.metrics),
            },
        }
        print(
            f"  [{tf} {pid}] ({time.time() - t_p:.1f}s) "
            f"T02 OOS Sharpe={wf_t02.stitched_metrics['sharpe']:.3f}, ret={100 * wf_t02.stitched_metrics['total_return']:.1f}%, trades={wf_t02.stitched_metrics['trade_count']} | "
            f"T01 OOS Sharpe={wf_t01.stitched_metrics['sharpe']:.3f} | "
            f"Holdout T02 Sharpe={ho_t02.metrics['sharpe']:.3f}, ret={100 * ho_t02.metrics['total_return']:.1f}% | nom={nom_p}"
        )
    return out


def main() -> None:
    t0 = time.time()
    ledger = TrialsLedger(OUT_DIR / "trials_A_h4_h1.jsonl")

    # H4: Full 20-symbol (Cent) / 20-symbol (Standard — NATGAS has no H4 in manifest)
    h4_syms = [s for s in CENT_SYMBOLS]  # 20 symbols with H4 data
    h4_res = run_horizon(
        tf="H4",
        symbols_by_profile={
            "exness-standard-cent": h4_syms,
            "exness-standard": h4_syms,
        },
        load_start_utc="2014-01-01T00:00:00Z",
        dev_start_utc="2015-01-01T00:00:00Z",
        is_bars=4680,
        oos_bars=1560,
        step_bars=1560,
        warmup_bars=1550,
        t02_grid={
            "lookbacks": [(126, 378, 1512)],
            "rebalance_every_bars": [30, 126],
            "stop_atr_mult": [1.5, 2.5],
            "slot_strength": [0.5, 1.0],
        },
        t01_lb=1512,
        t01_reb=126,
        ledger=ledger,
    )
    (RESULTS_DIR / "h4_t02_t01.json").write_text(
        json.dumps(h4_res, indent=2), encoding="utf-8"
    )

    # H1: Intraday analogue on 8 core multi-asset symbols (FX majors + Gold + Oil + BTC), 2020-2024 dev
    h1_res = run_horizon(
        tf="H1",
        symbols_by_profile={
            "exness-standard-cent": H1_CORE_SYMBOLS,
            "exness-standard": H1_CORE_SYMBOLS,
        },
        load_start_utc="2019-10-01T00:00:00Z",
        dev_start_utc="2020-01-01T00:00:00Z",
        is_bars=6240,
        oos_bars=3120,
        step_bars=3120,
        warmup_bars=500,
        t02_grid={
            "lookbacks": [(24, 72, 240), (48, 144, 480)],
            "rebalance_every_bars": [24],
            "stop_atr_mult": [1.5, 2.5],
            "slot_strength": [0.5, 1.0],
        },
        t01_lb=240,
        t01_reb=24,
        ledger=ledger,
    )
    (RESULTS_DIR / "h1_t02_t01.json").write_text(
        json.dumps(h1_res, indent=2), encoding="utf-8"
    )

    print(
        f"\nSaved h4_t02_t01.json & h1_t02_t01.json ({ledger.count()} trials) in {time.time() - t0:.1f}s total."
    )


if __name__ == "__main__":
    main()

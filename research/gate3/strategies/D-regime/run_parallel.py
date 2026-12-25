"""Parallelized Gate 3 Specialist D runner for H4 and H1 (exact same protocol as D1)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from apexbt import (
    BacktestConfig,
    BacktestEngine,
    BacktestResult,
    ResearchOverrides,
    TrialsLedger,
    bootstrap_sharpe_ci,
    compute_metrics,
    deflated_sharpe_ratio,
    hansens_spa_test,
    load_profile,
    load_universe,
    monte_carlo_trade_resampling,
    whites_reality_check,
)
from run_experiments import (
    GRIDS,
    HOLDOUT_START,
    PROFILES,
    TF_SPECS,
    UNIVERSES,
    _fit_fold_worker,
    build_candidate_strategy,
    config_key,
    is_selection_score,
    slice_by_ts,
    stitch_fold_outputs,
    trim_result_to_window,
)


def _run_single_bt(args: tuple[Any, ...]) -> tuple[BacktestResult, dict[str, float]]:
    (
        profile_path,
        bt_cfg,
        data_slice,
        cand,
        base_name,
        timeframe,
        cfg,
        trade_start_ts,
        h_map,
        j_map,
        run_id,
    ) = args
    profile = load_profile(
        profile_path, overrides=ResearchOverrides(volume_step_fallback=0.01)
    )
    engine = BacktestEngine(profile=profile, config=bt_cfg)
    strat = build_candidate_strategy(
        cand,
        base_name,
        timeframe,
        cfg,
        trade_start_ts,
        hmm_cache=h_map,
        jump_cache=j_map,
    )
    res = engine.run(data_slice, strat, run_id=run_id)
    rstats = strat.regime_stats() if hasattr(strat, "regime_stats") else {}
    return res, rstats


def run_job(timeframe: str, base_name: str, workers: int, ledger_path: Path) -> None:
    spec = TF_SPECS[timeframe]
    bars_per_year = float(spec["bars_per_year"])
    holdout_ts = pd.Timestamp(HOLDOUT_START, tz="UTC")
    ledger = TrialsLedger(ledger_path)

    t0_all = time.time()
    syms = UNIVERSES[base_name]
    print(
        f"\n================ {base_name} | {timeframe} | {len(syms)} symbols | workers={workers} ================",
        flush=True,
    )
    full_data = load_universe(syms, timeframe, start_utc=spec["dev_start"])
    all_ts = sorted(
        set().union(*(pd.DatetimeIndex(df["ts"]).tolist() for df in full_data.values()))
    )
    dev_ts = [t for t in all_ts if t < holdout_ts]
    holdout_ts_list = [t for t in all_ts if t >= holdout_ts]
    print(
        f"Loaded dev_ts={len(dev_ts)} ({dev_ts[0].date()}..{dev_ts[-1].date()}), holdout_ts={len(holdout_ts_list)}",
        flush=True,
    )

    folds_meta: list[dict[str, Any]] = []
    is_start_idx = 0
    is_end_idx = int(spec["is_bars"])
    oos_bars = int(spec["oos_bars"])
    step_bars = int(spec["step_bars"])
    warmup_bars = int(spec["warmup_bars"])
    while is_end_idx + oos_bars <= len(dev_ts):
        folds_meta.append(
            {
                "fold_idx": len(folds_meta),
                "is_t0": dev_ts[is_start_idx],
                "is_t1": dev_ts[is_end_idx - 1],
                "warm_t0": dev_ts[max(0, is_end_idx - warmup_bars)],
                "oos_t0": dev_ts[is_end_idx],
                "oos_t1": dev_ts[is_end_idx + oos_bars - 1],
            }
        )
        is_start_idx += step_bars
        is_end_idx += step_bars

    print(f"Constructed {len(folds_meta)} rolling WF folds.", flush=True)

    hmm_states_needed = sorted({int(c["n_states"]) for c in GRIDS[base_name]["Q01"]})
    jump_pairs_needed = sorted(
        {
            (int(c["n_states"]), float(c["jump_penalty"]))
            for c in GRIDS[base_name]["Q02"]
        }
    )

    fold_slices = [
        (
            slice_by_ts(full_data, fm["is_t0"], fm["is_t1"]),
            slice_by_ts(full_data, fm["warm_t0"], fm["oos_t1"]),
        )
        for fm in folds_meta
    ]

    t_fit0 = time.time()
    with ProcessPoolExecutor(max_workers=workers) as ex:
        fitted = list(
            ex.map(
                _fit_fold_worker,
                [
                    (is_d, hmm_states_needed, jump_pairs_needed)
                    for is_d, _ in fold_slices
                ],
            )
        )
    fold_models_hmm = [h for h, _ in fitted]
    fold_models_jump = [j for _, j in fitted]
    print(
        f"Fitted HMM & Jump models across {len(folds_meta)} folds in {time.time() - t_fit0:.1f}s",
        flush=True,
    )

    # Pre-fit final IS models for one-shot holdout (strictly <= 2024-12-31)
    ho_is_data = slice_by_ts(
        full_data, pd.Timestamp(spec["holdout_is_start"], tz="UTC"), dev_ts[-1]
    )
    ho_warm_data = slice_by_ts(
        full_data,
        pd.Timestamp(spec["holdout_warmup_start"], tz="UTC"),
        holdout_ts_list[-1],
    )
    ho_hmm, ho_jump = _fit_fold_worker(
        (ho_is_data, hmm_states_needed, jump_pairs_needed)
    )

    with ProcessPoolExecutor(max_workers=workers) as pool:
        for profile_id, ppath in PROFILES.items():
            t_p0 = time.time()
            bt_cfg = BacktestConfig(timeframe=timeframe, bars_per_year=bars_per_year)
            print(
                f"\n--- Profile: {profile_id} ({base_name} {timeframe}) ---", flush=True
            )

            oos_rets_map: dict[str, np.ndarray] = {}
            oos_metrics_map: dict[str, dict[str, Any]] = {}
            oos_curves_map: dict[str, list[dict[str, Any]]] = {}

            # 1. BASE + benchmarks in parallel across folds
            for bname in ["BASE", "T03", "BH", "FLAT"]:
                tasks = [
                    (
                        ppath,
                        bt_cfg,
                        oos_warm,
                        bname,
                        base_name,
                        timeframe,
                        {},
                        fm["oos_t0"].to_pydatetime(),
                        None,
                        None,
                        f"{base_name}_{timeframe}_{profile_id}_{bname}_f{fm['fold_idx']}",
                    )
                    for fm, (_, oos_warm) in zip(folds_meta, fold_slices)
                ]
                fold_outs = []
                for fm, (res, _) in zip(folds_meta, pool.map(_run_single_bt, tasks)):
                    ledger.record(res, split="oos", bars_per_year=bars_per_year)
                    eq, tr, sk = trim_result_to_window(
                        res, fm["oos_t0"].to_pydatetime()
                    )
                    fold_outs.append((eq, tr, sk, {}))
                st_eq, st_rets, _, _, st_met = stitch_fold_outputs(
                    fold_outs, bt_cfg.risk.initial_equity_usd, bars_per_year
                )
                oos_rets_map[bname] = st_rets
                oos_metrics_map[bname] = st_met
                oos_curves_map[bname] = [
                    {"ts": p.ts.isoformat(), "eq": round(p.equity_usd, 4)}
                    for p in st_eq
                ]
                print(
                    f"  {bname:6s} OOS: Sharpe={st_met['sharpe']:+.3f} CAGR={st_met['cagr'] * 100:+.2f}% "
                    f"DD={st_met['max_drawdown'] * 100:.2f}% Trades={st_met['trade_count']} Skips={st_met['skipped_total']}",
                    flush=True,
                )

            # 2. Candidates Q07, Q01, Q02
            candidate_reports: dict[str, Any] = {}
            for cand in ["Q07", "Q01", "Q02"]:
                grid = GRIDS[base_name][cand]
                # Batch ALL IS runs across all folds × configs in parallel!
                is_tasks = []
                for fm, (is_data, _), h_map, j_map in zip(
                    folds_meta, fold_slices, fold_models_hmm, fold_models_jump
                ):
                    for idx_c, cfg in enumerate(grid):
                        is_tasks.append(
                            (
                                ppath,
                                bt_cfg,
                                is_data,
                                cand,
                                base_name,
                                timeframe,
                                cfg,
                                None,
                                h_map,
                                j_map,
                                f"{base_name}_{timeframe}_{profile_id}_{cand}_f{fm['fold_idx']}_is{idx_c}",
                            )
                        )
                is_results = list(pool.map(_run_single_bt, is_tasks))
                n_cand_trials = 0
                selected_cfgs: list[dict[str, Any]] = []
                k_grid = len(grid)
                for f_i in range(len(folds_meta)):
                    best_cfg = grid[0]
                    best_score = -1e9
                    for idx_c, cfg in enumerate(grid):
                        res_is, _ = is_results[f_i * k_grid + idx_c]
                        ledger.record(
                            res_is, split="in_sample", bars_per_year=bars_per_year
                        )
                        n_cand_trials += 1
                        sc = is_selection_score(res_is)
                        if sc > best_score:
                            best_score = sc
                            best_cfg = cfg
                    selected_cfgs.append(best_cfg)

                # Run OOS folds in parallel
                oos_tasks = [
                    (
                        ppath,
                        bt_cfg,
                        oos_warm,
                        cand,
                        base_name,
                        timeframe,
                        best_cfg,
                        fm["oos_t0"].to_pydatetime(),
                        h_map,
                        j_map,
                        f"{base_name}_{timeframe}_{profile_id}_{cand}_f{fm['fold_idx']}_oos",
                    )
                    for fm, (_, oos_warm), h_map, j_map, best_cfg in zip(
                        folds_meta,
                        fold_slices,
                        fold_models_hmm,
                        fold_models_jump,
                        selected_cfgs,
                    )
                ]
                fold_outs = []
                for fm, (res_oos, rstats) in zip(
                    folds_meta, pool.map(_run_single_bt, oos_tasks)
                ):
                    ledger.record(res_oos, split="oos", bars_per_year=bars_per_year)
                    n_cand_trials += 1
                    eq, tr, sk = trim_result_to_window(
                        res_oos, fm["oos_t0"].to_pydatetime()
                    )
                    fold_outs.append((eq, tr, sk, rstats))

                st_eq, st_rets, st_tr, _, st_met = stitch_fold_outputs(
                    fold_outs, bt_cfg.risk.initial_equity_usd, bars_per_year
                )
                oos_rets_map[cand] = st_rets
                oos_metrics_map[cand] = st_met
                oos_curves_map[cand] = [
                    {"ts": p.ts.isoformat(), "eq": round(p.equity_usd, 4)}
                    for p in st_eq
                ]

                modal_key, modal_cnt = Counter(
                    config_key(c) for c in selected_cfgs
                ).most_common(1)[0]
                modal_cfg = json.loads(modal_key)

                dsr_res = deflated_sharpe_ratio(
                    observed_sr=float(st_met["sharpe"]),
                    n_trials=max(1, n_cand_trials),
                    n_obs=max(2, len(st_rets)),
                    skew=float(st_met["skewness"]),
                    excess_kurtosis=float(st_met["excess_kurtosis"]),
                    annualized=True,
                    bars_per_year=bars_per_year,
                )
                mc_res = monte_carlo_trade_resampling(
                    st_tr,
                    initial_equity=bt_cfg.risk.initial_equity_usd,
                    n_iter=1000,
                    seed=42,
                )
                bci_res = bootstrap_sharpe_ci(
                    st_rets,
                    bars_per_year=bars_per_year,
                    n_boot=1000,
                    avg_block_len=float(spec["boot_block"]),
                    seed=42,
                )

                def _rc_spa(bench_key: str) -> dict[str, float]:
                    b_r = oos_rets_map[bench_key]
                    n_min = min(len(st_rets), len(b_r))
                    if n_min < 20:
                        return {
                            "rc_p": 1.0,
                            "spa_p_upper": 1.0,
                            "spa_p_consistent": 1.0,
                        }
                    rc = whites_reality_check(
                        st_rets[:n_min],
                        b_r[:n_min],
                        n_boot=1000,
                        avg_block_len=float(spec["boot_block"]),
                        seed=42,
                    )
                    spa = hansens_spa_test(
                        st_rets[:n_min],
                        b_r[:n_min],
                        n_boot=1000,
                        avg_block_len=float(spec["boot_block"]),
                        seed=42,
                    )
                    return {
                        "rc_p": float(rc.p_value),
                        "spa_p_upper": float(spa.p_upper),
                        "spa_p_consistent": float(spa.p_consistent),
                    }

                tests_vs = {
                    "vs_BASE": _rc_spa("BASE"),
                    "vs_T03": _rc_spa("T03"),
                    "vs_FLAT": _rc_spa("FLAT"),
                }
                if cand in ("Q01", "Q02"):
                    tests_vs["vs_Q07"] = _rc_spa("Q07")

                # Parameter sensitivity (all 6 configs in parallel)
                ps_tasks = []
                for idx_c, cfg in enumerate(grid):
                    for fm, (_, oos_warm), h_map, j_map in zip(
                        folds_meta, fold_slices, fold_models_hmm, fold_models_jump
                    ):
                        ps_tasks.append(
                            (
                                ppath,
                                bt_cfg,
                                oos_warm,
                                cand,
                                base_name,
                                timeframe,
                                cfg,
                                fm["oos_t0"].to_pydatetime(),
                                h_map,
                                j_map,
                                f"{base_name}_{timeframe}_{profile_id}_{cand}_ps{idx_c}_f{fm['fold_idx']}",
                            )
                        )
                ps_results = list(pool.map(_run_single_bt, ps_tasks))
                param_sens: list[dict[str, Any]] = []
                modal_1x_met: dict[str, Any] | None = None
                n_f = len(folds_meta)
                for idx_c, cfg in enumerate(grid):
                    p_outs = []
                    for f_i, fm in enumerate(folds_meta):
                        rp, rstats = ps_results[idx_c * n_f + f_i]
                        ledger.record(
                            rp, split="sensitivity", bars_per_year=bars_per_year
                        )
                        eq, tr, sk = trim_result_to_window(
                            rp, fm["oos_t0"].to_pydatetime()
                        )
                        p_outs.append((eq, tr, sk, rstats))
                    _, _, _, _, p_met = stitch_fold_outputs(
                        p_outs, bt_cfg.risk.initial_equity_usd, bars_per_year
                    )
                    if config_key(cfg) == modal_key:
                        modal_1x_met = p_met
                    param_sens.append(
                        {
                            "cfg": cfg,
                            "sharpe": p_met["sharpe"],
                            "cagr": p_met["cagr"],
                            "max_drawdown": p_met["max_drawdown"],
                            "trade_count": p_met["trade_count"],
                            "switches_per_100_bars": p_met["switches_per_100_bars"],
                            "regime_active_frac": p_met["regime_active_frac"],
                        }
                    )

                # Cost sensitivity (1.0x reused from param_sens, 1.5x & 2.0x in parallel)
                cost_sens: dict[str, dict[str, Any]] = {}
                assert modal_1x_met is not None
                cost_sens["1.0x"] = {
                    "sharpe": modal_1x_met["sharpe"],
                    "cagr": modal_1x_met["cagr"],
                    "max_drawdown": modal_1x_met["max_drawdown"],
                    "trade_count": modal_1x_met["trade_count"],
                    "profit_factor": modal_1x_met["profit_factor"],
                }
                for mult in (1.5, 2.0):
                    bt_c = replace(
                        bt_cfg, costs=replace(bt_cfg.costs, spread_stress_mult=mult)
                    )
                    c_tasks = [
                        (
                            ppath,
                            bt_c,
                            oos_warm,
                            cand,
                            base_name,
                            timeframe,
                            modal_cfg,
                            fm["oos_t0"].to_pydatetime(),
                            h_map,
                            j_map,
                            f"{base_name}_{timeframe}_{profile_id}_{cand}_cost{mult}_f{fm['fold_idx']}",
                        )
                        for fm, (_, oos_warm), h_map, j_map in zip(
                            folds_meta, fold_slices, fold_models_hmm, fold_models_jump
                        )
                    ]
                    c_outs = []
                    for fm, (rc, rstats) in zip(
                        folds_meta, pool.map(_run_single_bt, c_tasks)
                    ):
                        ledger.record(
                            rc, split="sensitivity", bars_per_year=bars_per_year
                        )
                        eq, tr, sk = trim_result_to_window(
                            rc, fm["oos_t0"].to_pydatetime()
                        )
                        c_outs.append((eq, tr, sk, rstats))
                    _, _, _, _, c_met = stitch_fold_outputs(
                        c_outs, bt_cfg.risk.initial_equity_usd, bars_per_year
                    )
                    cost_sens[f"{mult}x"] = {
                        "sharpe": c_met["sharpe"],
                        "cagr": c_met["cagr"],
                        "max_drawdown": c_met["max_drawdown"],
                        "trade_count": c_met["trade_count"],
                        "profit_factor": c_met["profit_factor"],
                    }

                # ONE-SHOT LOCKED HOLDOUT
                res_ho, ho_rstats = _run_single_bt(
                    (
                        ppath,
                        bt_cfg,
                        ho_warm_data,
                        cand,
                        base_name,
                        timeframe,
                        modal_cfg,
                        holdout_ts.to_pydatetime(),
                        ho_hmm,
                        ho_jump,
                        f"{base_name}_{timeframe}_{profile_id}_{cand}_HOLDOUT",
                    )
                )
                ledger.record(res_ho, split="holdout", bars_per_year=bars_per_year)
                ho_eq, ho_tr, ho_sk = trim_result_to_window(
                    res_ho, holdout_ts.to_pydatetime()
                )
                ho_met = compute_metrics(
                    ho_eq, ho_tr, ho_sk, bt_cfg.risk.initial_equity_usd, bars_per_year
                )
                ho_met.update(ho_rstats)

                candidate_reports[cand] = {
                    "modal_cfg": modal_cfg,
                    "modal_fold_count": modal_cnt,
                    "n_folds": len(folds_meta),
                    "n_trials_cand": n_cand_trials,
                    "oos_metrics": st_met,
                    "dsr": float(dsr_res.dsr),
                    "dsr_expected_max_sr": float(dsr_res.expected_max_sr),
                    "mc_dd_p95": float(mc_res.max_dd_p95),
                    "mc_dd_median": float(mc_res.max_dd_p50),
                    "bootstrap_sharpe_ci": [
                        float(bci_res.ci_low),
                        float(bci_res.ci_high),
                    ],
                    "tests": tests_vs,
                    "cost_sensitivity": cost_sens,
                    "param_sensitivity": param_sens,
                    "holdout_metrics": ho_met,
                }
                print(
                    f"  {cand:6s} OOS: Sharpe={st_met['sharpe']:+.3f} (Base={oos_metrics_map['BASE']['sharpe']:+.3f}) "
                    f"CAGR={st_met['cagr'] * 100:+.2f}% DD={st_met['max_drawdown'] * 100:.2f}% "
                    f"Trades={st_met['trade_count']} Sw/100={st_met['switches_per_100_bars']:.2f} "
                    f"DSR={dsr_res.dsr:.3f} RC_vsBase={tests_vs['vs_BASE']['rc_p']:.3f} "
                    f"| HO: Sharpe={ho_met['sharpe']:+.3f} CAGR={ho_met['cagr'] * 100:+.2f}%",
                    flush=True,
                )

            # Holdout benchmarks in parallel
            bho_tasks = [
                (
                    ppath,
                    bt_cfg,
                    ho_warm_data,
                    bname,
                    base_name,
                    timeframe,
                    {},
                    holdout_ts.to_pydatetime(),
                    None,
                    None,
                    f"{base_name}_{timeframe}_{profile_id}_{bname}_HOLDOUT",
                )
                for bname in ["BASE", "T03", "BH", "FLAT"]
            ]
            holdout_benchmarks: dict[str, dict[str, Any]] = {}
            for bname, (res_bho, _) in zip(
                ["BASE", "T03", "BH", "FLAT"], pool.map(_run_single_bt, bho_tasks)
            ):
                ledger.record(res_bho, split="holdout", bars_per_year=bars_per_year)
                beq, btr, bsk = trim_result_to_window(
                    res_bho, holdout_ts.to_pydatetime()
                )
                holdout_benchmarks[bname] = compute_metrics(
                    beq, btr, bsk, bt_cfg.risk.initial_equity_usd, bars_per_year
                )

            out_obj = {
                "base": base_name,
                "timeframe": timeframe,
                "profile": profile_id,
                "symbols": syms,
                "dev_range": [dev_ts[0].isoformat(), dev_ts[-1].isoformat()],
                "holdout_range": [
                    holdout_ts_list[0].isoformat(),
                    holdout_ts_list[-1].isoformat(),
                ],
                "n_folds": len(folds_meta),
                "benchmarks_oos": {
                    k: oos_metrics_map[k] for k in ["BASE", "T03", "BH", "FLAT"]
                },
                "benchmarks_holdout": holdout_benchmarks,
                "candidates": candidate_reports,
            }
            res_path = HERE / "results" / f"{base_name}_{timeframe}_{profile_id}.json"
            res_path.write_text(json.dumps(out_obj, indent=2, default=str))
            curves_path = (
                HERE / "results" / f"{base_name}_{timeframe}_{profile_id}_curves.json"
            )
            curves_path.write_text(json.dumps(oos_curves_map))
            print(f"Saved {res_path.name} in {time.time() - t_p0:.1f}s", flush=True)

    print(
        f"Finished {base_name} | {timeframe} in {time.time() - t0_all:.1f}s", flush=True
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf", required=True, choices=["H4", "H1"])
    ap.add_argument("--base", required=True, choices=["T01", "BB_REV"])
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    ledger_path = HERE / f"trials_{args.base}_{args.tf}.jsonl"
    if ledger_path.exists():
        ledger_path.unlink()
    run_job(args.tf, args.base, args.workers, ledger_path)


if __name__ == "__main__":
    main()

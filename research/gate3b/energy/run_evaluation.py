"""Gate 3B Energy Evaluation, Diagnostics & One-Shot Holdout (APEX-G3B-NRG).

Merges all discovery trial ledgers, selects up to 2 nominated configs per
(instrument x profile x horizon) strictly from Development OOS, runs full
diagnostics (cost stress 1.0/1.5/2.0x, param sensitivity, causal regime breakdown,
rolling 5d/20d DD, DSR with FULL agent trial count, bootstrap CI, Monte Carlo,
White's RC / Hansen's SPA), and executes the ONE-SHOT 2025-2026 holdout.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from apexbt import (
    BacktestEngine,
    BuyAndHoldStrategy,
    FlatCashStrategy,
    T01TSMOMStrategy,
    T03HistoricalMeanStrategy,
    bootstrap_sharpe_ci,
    deflated_sharpe_ratio,
    equity_returns,
    hansens_spa_test,
    monte_carlo_trade_resampling,
    run_walk_forward,
    whites_reality_check,
)
from apexbt.validation import expand_param_grid

from common import (
    BARS_PER_YEAR,
    HERE,
    HOLDOUT_START_TS,
    RESULTS_DIR,
    WTI_POST_GAP_TS,
    WarmupGate,
    build_bt_config,
    causal_regime_breakdown,
    load_energy_series,
    load_profiles,
    rolling_calendar_drawdowns,
    stitch_oos_results,
    wf_config_for,
)
from run_discovery import get_family_specs
from strategies import T02MultiHorizonStrategy


def merge_ledgers() -> tuple[int, float, list[dict[str, Any]]]:
    merged_path = HERE / "trials_energy.jsonl"
    records: list[dict[str, Any]] = []
    for part in ("swing", "h1", "m15"):
        p = HERE / f"trials_energy_{part}.jsonl"
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line:
                    records.append(json.loads(line))
    with merged_path.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")

    srs = [
        float(r.get("sharpe_per_bar", 0.0))
        for r in records
        if math.isfinite(float(r.get("sharpe_per_bar", 0.0)))
    ]
    sr_var = float(np.var(srs, ddof=1)) if len(srs) > 2 else 1e-4
    return len(records), sr_var, records


def find_family_spec(symbol: str, timeframe: str, family: str) -> dict[str, Any]:
    for sp in get_family_specs(symbol, timeframe):
        if sp["family"] == family:
            return sp
    raise KeyError(f"Family {family} not found for {symbol}/{timeframe}")


def eval_single_run(
    symbol: str,
    profile_id: str,
    timeframe: str,
    df: pd.DataFrame,
    strategy_factory: Any,
    active_from: datetime | None = None,
    spread_stress_mult: float = 1.0,
) -> tuple[dict[str, Any], np.ndarray, list[Any], list[dict[str, Any]]]:
    profiles = load_profiles()
    prof = profiles[profile_id]
    bt_cfg = build_bt_config(symbol, timeframe, spread_stress_mult=spread_stress_mult)
    eng = BacktestEngine(profile=prof, config=bt_cfg)
    strat = strategy_factory()
    if active_from is not None:
        strat = WarmupGate(strat, active_from=active_from)
    res = eng.run({symbol: df}, strat, run_id=f"eval_{symbol}_{profile_id}_{timeframe}")

    # Slice equity curve to active_from if warmup used
    eq = res.equity_curve
    if active_from is not None:
        eq_eval = [p for p in eq if p.ts >= active_from]
        if len(eq_eval) >= 2:
            eq = eq_eval

    rets = equity_returns(eq) if len(eq) >= 2 else np.array([], dtype=np.float64)
    n_obs = len(rets)
    bpy = BARS_PER_YEAR[timeframe]
    if n_obs >= 5 and float(np.std(rets, ddof=1)) > 1e-12:
        sr_bar = float(np.mean(rets) / np.std(rets, ddof=1))
        sr_ann = sr_bar * math.sqrt(bpy)
        skew = float(pd.Series(rets).skew())
        kurt = float(pd.Series(rets).kurt())
    else:
        sr_bar, sr_ann, skew, kurt = 0.0, 0.0, 0.0, 0.0

    if eq:
        vals = np.array([float(p.equity_usd) for p in eq], dtype=np.float64)
        base = vals[0] if vals[0] > 0 else 500.0
        total_ret = float(vals[-1] / base - 1.0)
        peaks = np.maximum.accumulate(vals)
        max_dd = float(np.min(vals / peaks - 1.0))
        roll_dd = rolling_calendar_drawdowns(eq)
    else:
        total_ret, max_dd = 0.0, 0.0
        roll_dd = {"max_dd_5d": 0.0, "max_dd_20d": 0.0}

    pnls = [float(t.net_pnl_usd) for t in res.trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    gw, gl = sum(wins), abs(sum(losses))
    pf = float(gw / gl) if gl > 1e-12 else (99.0 if gw > 0 else 0.0)
    wr = float(len(wins) / len(pnls)) if pnls else 0.0
    skips = Counter(str(s.reason) for s in res.skipped)

    metrics = {
        "sharpe": round(sr_ann, 4),
        "sharpe_per_bar": round(sr_bar, 6),
        "n_obs": n_obs,
        "skewness": round(skew if math.isfinite(skew) else 0.0, 4),
        "excess_kurtosis": round(kurt if math.isfinite(kurt) else 0.0, 4),
        "total_return": round(total_ret, 4),
        "max_drawdown": round(max_dd, 4),
        "max_dd_5d": round(roll_dd["max_dd_5d"], 4),
        "max_dd_20d": round(roll_dd["max_dd_20d"], 4),
        "trade_count": len(res.trades),
        "win_rate": round(wr, 4),
        "profit_factor": round(pf, 4),
        "total_net_pnl_usd": round(sum(pnls), 2),
        "skipped_total": int(sum(skips.values())),
        "skipped_by_reason": dict(skips),
    }
    # Compact daily-sampled equity curve for plotting
    eq_ser = [
        {"ts": p.ts.isoformat(), "equity_usd": round(float(p.equity_usd), 2)}
        for p in eq
    ]
    if len(eq_ser) > 600:
        step = max(1, len(eq_ser) // 600)
        eq_ser = eq_ser[::step] + [eq_ser[-1]]
    return metrics, rets, res.trades, eq_ser


def verify_gate3_t02_baseline() -> dict[str, Any]:
    """Directly verify Gate 3 Specialist A's standalone T02 Cent D1 WTI (+0.51) & BRENT (+0.25)."""
    out: dict[str, Any] = {}
    for sym in ("WTI", "BRENT"):
        df_dev = load_energy_series(sym, "D1", "dev")
        # Fixed T02 (21,63,252), rebal=21, signal exit, stop_atr_mult=1.0 (Gate 3 default)
        m1, _, _, _ = eval_single_run(
            sym,
            "exness-standard-cent",
            "D1",
            df_dev,
            lambda: T02MultiHorizonStrategy(
                (21, 63, 252), 21, "signal", stop_atr_mult=1.0
            ),
        )
        m15, _, _, _ = eval_single_run(
            sym,
            "exness-standard-cent",
            "D1",
            df_dev,
            lambda: T02MultiHorizonStrategy(
                (21, 63, 252), 21, "signal", stop_atr_mult=1.5
            ),
        )
        # Also holdout on fixed T02 (1.0x ATR)
        df_ho = load_energy_series(sym, "D1", "holdout_full")
        m_ho, _, _, _ = eval_single_run(
            sym,
            "exness-standard-cent",
            "D1",
            df_ho,
            lambda: T02MultiHorizonStrategy(
                (21, 63, 252), 21, "signal", stop_atr_mult=1.0
            ),
            active_from=HOLDOUT_START_TS.to_pydatetime(),
        )
        out[sym] = {
            "gate3_reported_sharpe": 0.510 if sym == "WTI" else 0.254,
            "fixed_harness_dev_stop1p0": m1,
            "fixed_harness_dev_stop1p5": m15,
            "fixed_harness_holdout_stop1p0": m_ho,
            "holdout_source": "Yahoo CL=F (2025-01..2026-12)"
            if sym == "WTI"
            else "HistData BRENT (2025-01..2026-11)",
            "holdout_contamination": "partially_contaminated",
        }
    return out


def diagnose_nominated(
    symbol: str,
    profile_id: str,
    timeframe: str,
    fam_rec: dict[str, Any],
    total_trials: int,
    sr_var: float,
    eq_store: dict[str, Any],
) -> dict[str, Any]:
    family = fam_rec["family"]
    reopened = bool(fam_rec["reopened"])
    params = fam_rec["modal_selected_params"]
    fspec = find_family_spec(symbol, timeframe, family)
    builder = fspec["builder"]

    df_dev = load_energy_series(symbol, timeframe, "dev")
    profiles = load_profiles()
    prof = profiles[profile_id]
    val_cfg = wf_config_for(timeframe, holdout_start=None)

    # 1. Re-run fixed-param modal config over the same WF OOS folds to get exact OOS returns, trades, regime & benchmarks
    bt_1x = build_bt_config(symbol, timeframe, 1.0)
    wf_1x = run_walk_forward(
        data={symbol: df_dev},
        profile=prof,
        bt_config=bt_1x,
        val_config=val_cfg,
        strategy_builder=lambda _p: builder(params),
        param_grid={"_": [0]},
        ledger=None,
    )
    oos_m1, oos_rets, oos_trades = stitch_oos_results(
        wf_1x.folds, BARS_PER_YEAR[timeframe]
    )

    # Stitched equity curve for plotting
    stitched_eq: list[dict[str, Any]] = []
    scale = 1.0
    for f in wf_1x.folds:
        eq = f.oos_result.equity_curve
        if len(eq) >= 2:
            b0 = float(eq[0].equity_usd) if float(eq[0].equity_usd) > 0 else 500.0
            for pt in eq:
                stitched_eq.append(
                    {
                        "ts": pt.ts.isoformat(),
                        "equity_usd": round(
                            500.0 * scale * float(pt.equity_usd) / b0, 2
                        ),
                    }
                )
            scale *= float(eq[-1].equity_usd) / b0
    if len(stitched_eq) > 600:
        st = max(1, len(stitched_eq) // 600)
        stitched_eq = stitched_eq[::st] + [stitched_eq[-1]]

    # 2. Cost sensitivity (1.0x, 1.5x, 2.0x)
    cost_sens: dict[str, Any] = {"1.0x": oos_m1}
    for mult in (1.5, 2.0):
        wf_c = run_walk_forward(
            data={symbol: df_dev},
            profile=prof,
            bt_config=build_bt_config(symbol, timeframe, mult),
            val_config=val_cfg,
            strategy_builder=lambda _p: builder(params),
            param_grid={"_": [0]},
            ledger=None,
        )
        mc, _, _ = stitch_oos_results(wf_c.folds, BARS_PER_YEAR[timeframe])
        cost_sens[f"{mult:.1f}x"] = mc

    # 3. Parameter sensitivity across family grid (fixed-param on dev full run for clean neighborhood stability)
    grid_pts = expand_param_grid(fspec["grid"])
    grid_srs: list[float] = []
    for gp in grid_pts:
        mg, _, _, _ = eval_single_run(
            symbol, profile_id, timeframe, df_dev, lambda gp=gp: builder(gp)
        )
        grid_srs.append(float(mg["sharpe"]))
    param_sens = {
        "n_grid_configs": len(grid_srs),
        "pct_positive_sharpe": round(
            sum(1 for x in grid_srs if x > 0) / max(len(grid_srs), 1), 4
        ),
        "median_sharpe": round(float(np.median(grid_srs)), 4) if grid_srs else 0.0,
        "min_sharpe": round(float(np.min(grid_srs)), 4) if grid_srs else 0.0,
        "max_sharpe": round(float(np.max(grid_srs)), 4) if grid_srs else 0.0,
    }

    # 4. Statistical validation: DSR (FULL agent trials), Bootstrap CI, Monte Carlo, White RC / Hansen SPA vs T03
    dsr_res = deflated_sharpe_ratio(
        observed_sr=float(oos_m1["sharpe_per_bar"]),
        n_trials=max(total_trials, 1),
        n_obs=max(int(oos_m1["n_obs"]), 5),
        skew=float(oos_m1["skewness"]),
        excess_kurtosis=float(oos_m1["excess_kurtosis"]),
        sr_var=sr_var,
        annualized=False,
        bars_per_year=BARS_PER_YEAR[timeframe],
    )
    boot_ci = bootstrap_sharpe_ci(
        oos_rets, bars_per_year=BARS_PER_YEAR[timeframe], n_boot=500, seed=42
    )
    mc_res = monte_carlo_trade_resampling(
        oos_trades, initial_equity=500.0, n_iter=500, seed=42
    )

    # T03 returns on identical folds for White RC / Hansen SPA
    wf_t03 = run_walk_forward(
        data={symbol: df_dev},
        profile=prof,
        bt_config=bt_1x,
        val_config=val_cfg,
        strategy_builder=lambda _p: T03HistoricalMeanStrategy(
            min_history_bars=60, rebalance_every_bars=21
        ),
        param_grid={"_": [0]},
        ledger=None,
    )
    _, t03_rets, _ = stitch_oos_results(wf_t03.folds, BARS_PER_YEAR[timeframe])
    n_align = min(len(oos_rets), len(t03_rets))
    if n_align >= 20:
        wrc = whites_reality_check(
            oos_rets[:n_align].reshape(-1, 1), t03_rets[:n_align], n_boot=500, seed=42
        )
        hspa = hansens_spa_test(
            oos_rets[:n_align].reshape(-1, 1), t03_rets[:n_align], n_boot=500, seed=42
        )
        wrc_p = round(float(wrc.p_value), 4)
        hspa_p = round(float(hspa.p_consistent), 4)
    else:
        wrc_p, hspa_p = 1.0, 1.0

    # 5. Causal regime breakdown on OOS trades
    regimes = causal_regime_breakdown(df_dev, oos_trades)

    # 6. ONE-SHOT HOLDOUT (2025-01-01 -> end)
    df_ho = load_energy_series(symbol, timeframe, "holdout_full")
    ho_start = (
        WTI_POST_GAP_TS.to_pydatetime()
        if (symbol == "WTI" and timeframe == "M15")
        else HOLDOUT_START_TS.to_pydatetime()
    )
    ho_m, _, _, ho_eq = eval_single_run(
        symbol,
        profile_id,
        timeframe,
        df_ho,
        lambda: builder(params),
        active_from=ho_start,
        spread_stress_mult=1.0,
    )
    ho_m_15, _, _, _ = eval_single_run(
        symbol,
        profile_id,
        timeframe,
        df_ho,
        lambda: builder(params),
        active_from=ho_start,
        spread_stress_mult=1.5,
    )

    holdout_payload: dict[str, Any] = {
        "contamination_label": "clean" if reopened else "partially_contaminated",
        "source": (
            "HistData WTI post-gap tail (2026-06-29..2026-11-13; limited_holdout_coverage)"
            if (symbol == "WTI" and timeframe == "M15")
            else (
                "Yahoo CL=F continuous futures (2025-01-01..2026-12-24; source_switch)"
                if symbol == "WTI"
                else "Canonical HistData BRENT (2025-01-01..2026-11-13)"
            )
        ),
        "metrics_1p0x": ho_m,
        "metrics_1p5x": ho_m_15,
    }

    # For WTI D1/H4/H1, also record secondary HistData post-gap tail holdout
    if symbol == "WTI" and timeframe in ("D1", "H4", "H1"):
        df_tail = load_energy_series("WTI", timeframe, "holdout_histdata_tail")
        tail_m, _, _, _ = eval_single_run(
            "WTI",
            profile_id,
            timeframe,
            df_tail,
            lambda: builder(params),
            active_from=None,
            spread_stress_mult=1.0,
        )
        holdout_payload["secondary_histdata_tail"] = {
            "source": "Canonical HistData WTI post-gap tail (2026-06-29..2026-11-13; ~4.5m limited_holdout_coverage)",
            "metrics_1p0x": tail_m,
        }

    # Holdout benchmarks on same data
    ho_bench: dict[str, Any] = {}
    for bname, bfac in [
        (
            "T03_HISTORICAL_MEAN",
            lambda: T03HistoricalMeanStrategy(
                min_history_bars=60, rebalance_every_bars=21
            ),
        ),
        (
            "T01_BASELINE",
            lambda: T01TSMOMStrategy(
                lookback_bars=126 if timeframe == "D1" else 240,
                rebalance_every_bars=21 if timeframe == "D1" else 24,
            ),
        ),
        ("BUY_AND_HOLD", lambda: BuyAndHoldStrategy(warmup_bars=15)),
        ("FLAT_CASH", lambda: FlatCashStrategy()),
    ]:
        bm, _, _, _ = eval_single_run(
            symbol, profile_id, timeframe, df_ho, bfac, active_from=ho_start
        )
        ho_bench[bname] = bm
    holdout_payload["benchmarks"] = ho_bench

    eq_key = f"{symbol}_{profile_id}_{timeframe}_{family}"
    eq_store[eq_key] = {"oos_stitched": stitched_eq, "holdout": ho_eq}

    return {
        "family": family,
        "reopened": reopened,
        "timeframe": timeframe,
        "nominated_params": params,
        "wf_adaptive_oos": fam_rec["oos_metrics"],
        "fixed_modal_oos": oos_m1,
        "cost_sensitivity_oos": cost_sens,
        "param_sensitivity_dev": param_sens,
        "stats": {
            "full_agent_trials": total_trials,
            "dsr": round(float(dsr_res.dsr), 4),
            "expected_max_sr_per_bar": round(float(dsr_res.expected_max_sr), 6),
            "bootstrap_sharpe_95ci": [
                round(float(boot_ci.ci_low), 4),
                round(float(boot_ci.ci_high), 4),
            ],
            "mc_prob_loss": round(float(mc_res.prob_loss), 4),
            "mc_max_dd_p95": round(float(mc_res.max_dd_p95), 4),
            "whites_rc_p_vs_t03": wrc_p,
            "hansens_spa_p_vs_t03": hspa_p,
        },
        "regime_breakdown_oos": regimes,
        "holdout": holdout_payload,
    }


def assign_verdict(symbol: str, nominated: list[dict[str, Any]]) -> tuple[str, str]:
    if not nominated:
        return (
            "NO TRADE",
            "No strategy family achieved positive OOS Sharpe with >= 15 trades on Development.",
        )
    best = nominated[0]
    oos_sr = float(best["wf_adaptive_oos"]["sharpe"])
    c15_sr = float(best["cost_sensitivity_oos"]["1.5x"]["sharpe"])
    c20_sr = float(best["cost_sensitivity_oos"]["2.0x"]["sharpe"])
    ho_sr = float(best["holdout"]["metrics_1p0x"]["sharpe"])
    ho_tr = int(best["holdout"]["metrics_1p0x"]["trade_count"])
    dsr = float(best["stats"]["dsr"])
    trades = int(best["wf_adaptive_oos"]["trade_count"])

    if (
        oos_sr >= 0.40
        and c15_sr >= 0.25
        and dsr >= 0.50
        and ho_sr > 0.0
        and ho_tr >= 5
        and trades >= 30
    ):
        if symbol == "WTI":
            return (
                "WATCHLIST",
                f"Strong OOS (SR={oos_sr:+.3f}, 1.5x={c15_sr:+.3f}) and positive Yahoo CL=F holdout (SR={ho_sr:+.3f}), capped at WATCHLIST due to WTI HistData 2023-12..2026-06 gap / source switch.",
            )
        return (
            "ADMIT-CANDIDATE",
            f"Positive OOS (SR={oos_sr:+.3f}), survives 1.5x costs (SR={c15_sr:+.3f}), DSR={dsr:.3f}, positive holdout (SR={ho_sr:+.3f}).",
        )
    if oos_sr >= 0.20 and c15_sr > 0.0 and ho_sr > 0.0 and trades >= 20:
        return (
            "WATCHLIST",
            f"Positive OOS (SR={oos_sr:+.3f}, 1.5x={c15_sr:+.3f}, 2.0x={c20_sr:+.3f}) and positive holdout (SR={ho_sr:+.3f}), but DSR={dsr:.3f} after {best['stats']['full_agent_trials']} trials.",
        )
    if oos_sr >= 0.20 and c15_sr > 0.0 and ho_sr <= 0.0:
        return (
            "NO TRADE",
            f"Positive Dev OOS (SR={oos_sr:+.3f}) did not hold up in 2025-2026 holdout (SR={ho_sr:+.3f}) and DSR={dsr:.3f}.",
        )
    return (
        "NO TRADE",
        f"Weak/negative OOS or fails cost/DSR bar (OOS SR={oos_sr:+.3f}, 1.5x={c15_sr:+.3f}, DSR={dsr:.3f}, Holdout SR={ho_sr:+.3f}).",
    )


def main() -> None:
    total_trials, sr_var, _ = merge_ledgers()
    print(
        f"Merged trials_energy.jsonl: total_trials={total_trials}, sr_var={sr_var:.6e}",
        flush=True,
    )

    gate3_verify = verify_gate3_t02_baseline()
    print(
        "Gate 3 T02 Cent D1 verification:",
        json.dumps(
            {
                k: {
                    "g3": v["gate3_reported_sharpe"],
                    "dev_1p0": v["fixed_harness_dev_stop1p0"]["sharpe"],
                    "ho_1p0": v["fixed_harness_holdout_stop1p0"]["sharpe"],
                }
                for k, v in gate3_verify.items()
            }
        ),
        flush=True,
    )

    eq_store: dict[str, Any] = {}
    summary: dict[str, Any] = {
        "total_trials": total_trials,
        "sr_var": sr_var,
        "gate3_t02_verification": gate3_verify,
        "instruments": {},
    }

    horizon_map = {
        "swing": ["D1", "H4"],
        "intraday": ["H1", "M15"],
    }

    for sym in ("WTI", "BRENT", "NATGAS"):
        inst_out: dict[str, Any] = {"symbol": sym, "profiles": {}}
        for prof in ("exness-standard-cent", "exness-standard"):
            prof_out: dict[str, Any] = {}
            for horiz, tfs in horizon_map.items():
                if sym == "NATGAS" and horiz == "intraday":
                    prof_out[horiz] = {
                        "verdict": "NO TRADE",
                        "reason": "No intraday data available for NATGAS (Yahoo NG=F is D1 only).",
                        "nominated": [],
                        "dev_cells": {},
                    }
                    continue

                dev_cells: dict[str, Any] = {}
                candidates: list[tuple[float, str, dict[str, Any]]] = []
                for tf in tfs:
                    p = RESULTS_DIR / f"dev_{sym}_{prof}_{tf}.json"
                    if not p.exists():
                        continue
                    cell = json.loads(p.read_text(encoding="utf-8"))
                    dev_cells[tf] = cell
                    if not cell.get("offered", True):
                        continue
                    for fam in cell.get("families", []):
                        m = fam["oos_metrics"]
                        if m["trade_count"] >= 15 and m["sharpe"] > 0.0:
                            candidates.append((float(m["sharpe"]), tf, fam))

                candidates.sort(key=lambda x: x[0], reverse=True)
                # Nominate up to 2 distinct families (strictly from Development OOS)
                nominated: list[dict[str, Any]] = []
                seen_fams: set[tuple[str, str]] = set()
                for _sr, tf, fam in candidates:
                    key = (tf, fam["family"])
                    if key in seen_fams:
                        continue
                    seen_fams.add(key)
                    print(
                        f"Evaluating nominated: {sym} | {prof} | {horiz} ({tf}) | {fam['family']} (WF OOS SR={_sr:+.3f})",
                        flush=True,
                    )
                    diag = diagnose_nominated(
                        sym, prof, tf, fam, total_trials, sr_var, eq_store
                    )
                    nominated.append(diag)
                    if len(nominated) >= 2:
                        break

                if any(not c.get("offered", True) for c in dev_cells.values()):
                    verdict, reason = "NO TRADE", f"{sym} is NOT OFFERED on {prof}."
                else:
                    verdict, reason = assign_verdict(sym, nominated)

                prof_out[horiz] = {
                    "verdict": verdict,
                    "reason": reason,
                    "nominated": nominated,
                    "dev_cells_summary": {
                        tf: {
                            "dev_bars": c["dev_bars"],
                            "dev_start": c["dev_start"],
                            "dev_end": c["dev_end"],
                            "benchmarks": c["benchmarks"],
                            "top_families": sorted(
                                [
                                    {
                                        "family": f["family"],
                                        "reopened": f["reopened"],
                                        "sharpe": f["oos_metrics"]["sharpe"],
                                        "total_return": f["oos_metrics"][
                                            "total_return"
                                        ],
                                        "max_drawdown": f["oos_metrics"][
                                            "max_drawdown"
                                        ],
                                        "max_dd_5d": f["oos_metrics"]["max_dd_5d"],
                                        "max_dd_20d": f["oos_metrics"]["max_dd_20d"],
                                        "trade_count": f["oos_metrics"]["trade_count"],
                                        "skipped_total": f["oos_metrics"][
                                            "skipped_total"
                                        ],
                                    }
                                    for f in c.get("families", [])
                                ],
                                key=lambda x: x["sharpe"],
                                reverse=True,
                            ),
                        }
                        for tf, c in dev_cells.items()
                    },
                }
            inst_out["profiles"][prof] = prof_out

        (RESULTS_DIR / f"{sym}.json").write_text(
            json.dumps(inst_out, indent=2), encoding="utf-8"
        )
        summary["instruments"][sym] = inst_out

    (RESULTS_DIR / "equity_curves.json").write_text(
        json.dumps(eq_store), encoding="utf-8"
    )
    (RESULTS_DIR / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(
        "Wrote results/WTI.json, BRENT.json, NATGAS.json, summary.json, equity_curves.json",
        flush=True,
    )


if __name__ == "__main__":
    main()

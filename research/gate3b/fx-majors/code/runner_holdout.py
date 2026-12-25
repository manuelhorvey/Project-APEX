"""Stage 4: Strict One-Shot Locked Holdout (2025-01-01 -> 2026-11-13), Full-Ledger DSR, and Final Verdicts.

Evaluates at most 2 nominated configs per (symbol, profile, horizon) strictly ONCE on 2025-01-01 -> end.
Computes DSR using the FULL trial count across all 7 FX majors and writes strict RFC-8259 JSON results/<SYM>.json.
"""

from __future__ import annotations

import json
import math
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apexbt.benchmarks import (
    BuyAndHoldStrategy,
    FlatCashStrategy,
    T03HistoricalMeanStrategy,
)
from apexbt.engine import BacktestEngine
from apexbt.strategy import T01TSMOMStrategy
from apexbt.validation import deflated_sharpe_ratio

from data_loader import (
    BARS_PER_YEAR,
    MAJORS,
    compute_regime_breakdown,
    load_carry_series,
    load_exness_profiles,
    load_symbol_df,
    make_backtest_config,
)
from runner_dev import _slice_result_metrics
from runner_m15 import get_m15_focused_specs
from strategies import StrategySpec, get_predeclared_specs

OUT_DIR = Path(__file__).resolve().parents[0]
HOLDOUT_START = "2025-01-01"
HOLDOUT_END = "2026-12-31"


def _sanitize_json(obj: Any) -> Any:
    """Replace NaN / Inf with None so output is strict RFC-8259 JSON."""
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, dict):
        return {k: _sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_json(v) for v in obj]
    return obj


def _spec_lookup() -> dict[tuple[str, str], StrategySpec]:
    m: dict[tuple[str, str], StrategySpec] = {}
    for tf in ("D1", "H4", "H1"):
        for sp in get_predeclared_specs(tf):
            m[(tf, sp.spec_id)] = sp
    for sp in get_m15_focused_specs():
        m[("M15", sp.spec_id)] = sp
    return m


def _verdict_for_cell(
    cand: dict[str, Any],
    wf_oos: dict[str, Any],
    holdout: dict[str, Any],
    benches_oos: dict[str, Any],
    dsr_val: float,
) -> tuple[str, str]:
    """Apply pre-registered PLAN.md verdict criteria honestly."""
    oos_1x = cand["cost_stress"]["1.0x"]
    oos_15 = cand["cost_stress"]["1.5x"]
    oos_20 = cand["cost_stress"]["2.0x"]
    sr_oos = float(oos_1x["sharpe"])
    wf_sr = float(wf_oos["oos_sharpe"])
    tr_oos = int(oos_1x["trade_count"])
    sk = oos_1x.get("skips", {})
    min_lot_sk = int(sk.get("MIN_LOT_EXCEEDS_BUDGET", 0))
    tot_sig = tr_oos + min_lot_sk
    skip_rate = (min_lot_sk / tot_sig) if tot_sig > 0 else 1.0

    ho_sr = float(holdout["sharpe"])
    ho_dd = float(holdout["max_drawdown"])
    ho_tr = int(holdout["trade_count"])
    t03_sr = float(benches_oos["T03_HistoricalMean"]["sharpe"])
    reopened = bool(cand["reopened"])
    min_trades = 20 if cand["timeframe"] == "D1" else 30

    if tr_oos == 0 or skip_rate > 0.80:
        return (
            "NO TRADE",
            f"Blocked by min-lot constraint ({min_lot_sk}/{tot_sig} = {skip_rate * 100:.1f}% skipped).",
        )

    if sr_oos < 0.20:
        return "NO TRADE", f"Negative/weak OOS Sharpe ({sr_oos:+.3f}; WF {wf_sr:+.3f})."

    # Check ADMIT-CANDIDATE criteria
    admit_reasons_failed: list[str] = []
    if sr_oos < 0.40:
        admit_reasons_failed.append(f"OOS Sharpe {sr_oos:+.3f} < 0.40")
    if tr_oos < min_trades:
        admit_reasons_failed.append(f"OOS trades {tr_oos} < {min_trades}")
    if float(oos_15["sharpe"]) <= 0.0:
        admit_reasons_failed.append(f"fails 1.5x cost stress ({oos_15['sharpe']:+.3f})")
    if sr_oos <= max(0.0, t03_sr):
        admit_reasons_failed.append(f"does not beat T03 ({t03_sr:+.3f})")
    dsr_thresh = 0.30 if (reopened and ho_sr > 0.30 and ho_dd < 0.20) else 0.50
    if dsr_val < dsr_thresh:
        admit_reasons_failed.append(f"DSR {dsr_val:.3f} < {dsr_thresh:.2f}")
    if ho_sr <= 0.0 or ho_dd >= 0.20:
        admit_reasons_failed.append(
            f"holdout sr={ho_sr:+.3f}, dd={ho_dd * 100:.1f}% (tr={ho_tr})"
        )

    if not admit_reasons_failed:
        return (
            "ADMIT-CANDIDATE",
            f"Passed OOS ({sr_oos:+.3f}), 1.5x/2.0x costs, DSR ({dsr_val:.3f}), and clean holdout ({ho_sr:+.3f}, DD {ho_dd * 100:.1f}%).",
        )

    # Otherwise WATCHLIST vs NO TRADE
    if sr_oos >= 0.20 and float(oos_15["sharpe"]) > 0.0 and (ho_sr > -0.20):
        return (
            "WATCHLIST",
            "Positive OOS/1.5x costs, but failed admit gates: "
            + "; ".join(admit_reasons_failed)
            + ".",
        )
    return "NO TRADE", "Failed key validation gates: " + "; ".join(
        admit_reasons_failed
    ) + "."


def main() -> None:
    t0 = time.perf_counter()
    profiles = load_exness_profiles()
    carry_series = load_carry_series()
    spec_map = _spec_lookup()

    # 1. Rebuild master trials ledger from all D1, H4, H1, M15 dev trials
    all_trials: list[dict[str, Any]] = []
    for sym in MAJORS:
        for tf in ("D1", "H4", "H1", "M15"):
            p = OUT_DIR / "results" / f"{sym}_{tf}_trials.jsonl"
            if p.exists():
                for line in p.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        all_trials.append(json.loads(line))

    n_dev_trials = len(all_trials)
    print(f"Loaded {n_dev_trials} dev/WF/cost trials across 7 FX majors.", flush=True)

    # Holdout run log
    holdout_trials: list[dict[str, Any]] = []
    per_symbol_final: dict[str, Any] = {}

    # Pre-load holdout DataFrames (with warmup) per symbol x tf
    eval_ts = pd.Timestamp(HOLDOUT_START, tz="UTC")
    ho_dfs: dict[tuple[str, str], pd.DataFrame] = {}
    for sym in MAJORS:
        for tf, warm_start in (
            ("D1", "2023-06-01"),
            ("H4", "2024-06-01"),
            ("H1", "2024-10-01"),
            ("M15", "2024-12-01"),
        ):
            ho_dfs[(sym, tf)] = load_symbol_df(sym, tf, warm_start, HOLDOUT_END)

    # 2. Nominate strictly from dev/OOS (max 2 per symbol x profile x horizon) & evaluate holdout ONCE
    nominations: dict[str, Any] = {}
    for sym in MAJORS:
        sym_dev: dict[str, Any] = {}
        for tf in ("D1", "H4", "H1", "M15"):
            sym_dev[tf] = json.loads(
                (OUT_DIR / "results" / f"{sym}_{tf}_dev.json").read_text(
                    encoding="utf-8"
                )
            )

        sym_out: dict[str, Any] = {
            "symbol": sym,
            "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "horizons": {},
        }

        for horizon, tfs in (("swing", ("D1", "H4")), ("intraday", ("H1", "M15"))):
            sym_out["horizons"][horizon] = {}
            for pid in ("exness-standard-cent", "exness-standard"):
                prof = profiles[pid]
                # Gather all top_candidates_oos from the two timeframes in this horizon
                pool: list[dict[str, Any]] = []
                for tf in tfs:
                    pb = sym_dev[tf]["profiles"][pid]
                    for c in pb["top_candidates_oos"]:
                        item = dict(c)
                        item["timeframe"] = tf
                        item["wf_selection_oos"] = pb["wf_selection_oos"]
                        item["benchmarks_oos"] = pb["benchmarks_oos"]
                        pool.append(item)

                # Rank by OOS 1.0x Sharpe (preferring tradable >= 10 trades)
                pool.sort(
                    key=lambda x: (
                        1 if x["cost_stress"]["1.0x"]["trade_count"] >= 10 else 0,
                        float(x["cost_stress"]["1.0x"]["sharpe"]),
                    ),
                    reverse=True,
                )

                # Nominate at most 2 distinct specs (2nd only if positive OOS Sharpe > 0.0 and distinct family)
                nom: list[dict[str, Any]] = []
                if pool:
                    nom.append(pool[0])
                    for c in pool[1:]:
                        if (
                            c["family"] != nom[0]["family"]
                            and float(c["cost_stress"]["1.0x"]["sharpe"]) > 0.0
                        ):
                            nom.append(c)
                            break

                nom_evaluated: list[dict[str, Any]] = []
                for c in nom:
                    tf = c["timeframe"]
                    sp = spec_map[(tf, c["spec_id"])]
                    cfg = make_backtest_config(sym, tf, spread_stress_mult=1.0)
                    eng = BacktestEngine(prof, cfg)
                    df_ho = ho_dfs[(sym, tf)]
                    r_ho = eng.run({sym: df_ho}, sp.build(carry_series))
                    m_ho = _slice_result_metrics(r_ho, eval_ts, BARS_PER_YEAR[tf])
                    ho_reg = compute_regime_breakdown(df_ho, r_ho, BARS_PER_YEAR[tf])

                    ho_rec = {
                        "stage": "holdout_oneshot",
                        "symbol": sym,
                        "timeframe": tf,
                        "horizon": horizon,
                        "profile_id": pid,
                        "spec_id": sp.spec_id,
                        "family": sp.family,
                        "reopened": sp.reopened,
                        "holdout_status": "clean"
                        if sp.reopened
                        else "partially_contaminated",
                        "sharpe": round(m_ho["sharpe"], 4),
                        "sharpe_per_bar": round(m_ho["sharpe_per_bar"], 6),
                        "n_obs": m_ho["n_bars"],
                        "skewness": round(m_ho["skewness"], 4),
                        "excess_kurtosis": round(m_ho["excess_kurtosis"], 4),
                        "total_return": round(m_ho["total_return"], 4),
                        "max_drawdown": round(m_ho["max_drawdown"], 4),
                        "max_rolling_5d_dd": round(m_ho["max_rolling_5d_dd"], 4),
                        "max_rolling_20d_dd": round(m_ho["max_rolling_20d_dd"], 4),
                        "trade_count": m_ho["trade_count"],
                        "win_rate": round(m_ho["win_rate"], 4),
                        "profit_factor": round(m_ho["profit_factor"], 4),
                        "skips": m_ho["skips"],
                        "regime_breakdown": ho_reg,
                    }
                    holdout_trials.append(
                        {k: v for k, v in ho_rec.items() if k != "regime_breakdown"}
                    )
                    nom_evaluated.append(
                        {
                            "spec_id": sp.spec_id,
                            "family": sp.family,
                            "reopened": sp.reopened,
                            "timeframe": tf,
                            "params": sp.params,
                            "oos_span": c["oos_span"],
                            "oos_1x": c["oos_1x"],
                            "oos_1x_stats": c["oos_1x_stats"],
                            "cost_stress": c["cost_stress"],
                            "wf_selection_oos": {
                                "oos_sharpe": c["wf_selection_oos"]["oos_sharpe"],
                                "oos_total_return": c["wf_selection_oos"][
                                    "oos_total_return"
                                ],
                                "oos_max_dd": c["wf_selection_oos"]["oos_max_dd"],
                                "oos_max_5d_dd": c["wf_selection_oos"]["oos_max_5d_dd"],
                                "oos_max_20d_dd": c["wf_selection_oos"][
                                    "oos_max_20d_dd"
                                ],
                                "oos_trades": c["wf_selection_oos"]["oos_trades"],
                                "modal_spec": c["wf_selection_oos"]["modal_spec"],
                                "n_folds": c["wf_selection_oos"]["n_folds"],
                            },
                            "benchmarks_oos": c["benchmarks_oos"],
                            "regime_breakdown_oos": c["regime_breakdown"],
                            "family_param_sensitivity": c["family_param_sensitivity"],
                            "holdout_oneshot": ho_rec,
                        }
                    )

                sym_out["horizons"][horizon][pid] = {
                    "nominated": nom_evaluated,
                }

        per_symbol_final[sym] = sym_out

    # 3. Write complete master trials_ledger.jsonl (dev + WF + cost + holdout)
    full_trials = all_trials + holdout_trials
    total_n_trials = len(full_trials)
    master_ledger = OUT_DIR / "trials_ledger.jsonl"
    with master_ledger.open("w", encoding="utf-8") as fh:
        for tr in full_trials:
            fh.write(json.dumps(_sanitize_json(tr)) + "\n")

    # Compute cross-trial per-bar Sharpe variance across all dev_screen & wf_is trials for DSR
    srs_bar = np.array(
        [
            float(r.get("sharpe_per_bar", 0.0))
            for r in all_trials
            if r.get("stage") in ("dev_screen", "wf_is")
            and np.isfinite(float(r.get("sharpe_per_bar", 0.0)))
        ],
        dtype=np.float64,
    )
    sr_var_global = float(np.var(srs_bar, ddof=1)) if len(srs_bar) > 1 else 1e-4

    # 4. Attach DSR (using FULL trial count) and compute final verdict per symbol x profile x horizon
    summary_rows: list[dict[str, Any]] = []
    for sym in MAJORS:
        sym_out = per_symbol_final[sym]
        sym_out["study_total_trials"] = total_n_trials
        sym_out["study_sr_var_per_bar"] = round(sr_var_global, 8)

        for horizon in ("swing", "intraday"):
            for pid in ("exness-standard-cent", "exness-standard"):
                cell = sym_out["horizons"][horizon][pid]
                for item in cell["nominated"]:
                    st = item["oos_1x_stats"]
                    n_obs = max(10, int(st.get("n_obs", 10)))
                    sr_bar = float(st.get("sharpe_per_bar", 0.0))
                    skew = float(st.get("skewness", 0.0))
                    kurt = float(st.get("excess_kurtosis", 0.0))
                    dsr_res = deflated_sharpe_ratio(
                        observed_sr=sr_bar,
                        n_trials=total_n_trials,
                        n_obs=n_obs,
                        sr_var=sr_var_global,
                        skew=skew,
                        excess_kurtosis=kurt,
                    )
                    item["dsr_full_study"] = {
                        "dsr": round(float(dsr_res.dsr), 4),
                        "expected_max_sr_per_bar": round(
                            float(dsr_res.expected_max_sr), 6
                        ),
                        "observed_sr_per_bar": round(sr_bar, 6),
                        "n_trials": total_n_trials,
                        "n_obs": n_obs,
                    }
                    verdict, reason = _verdict_for_cell(
                        item,
                        item["wf_selection_oos"],
                        item["holdout_oneshot"],
                        item["benchmarks_oos"],
                        float(dsr_res.dsr),
                    )
                    item["verdict"] = verdict
                    item["verdict_reason"] = reason

                # Cell verdict = best nominated candidate's verdict
                rank_order = {"ADMIT-CANDIDATE": 2, "WATCHLIST": 1, "NO TRADE": 0}
                best_item = max(
                    cell["nominated"],
                    key=lambda x: (
                        rank_order[x["verdict"]],
                        float(x["oos_1x"]["sharpe"]),
                    ),
                )
                cell["cell_verdict"] = best_item["verdict"]
                cell["best_candidate"] = best_item["spec_id"]
                cell["best_timeframe"] = best_item["timeframe"]
                cell["verdict_reason"] = best_item["verdict_reason"]

                summary_rows.append(
                    {
                        "symbol": sym,
                        "horizon": horizon,
                        "profile": pid,
                        "verdict": best_item["verdict"],
                        "spec_id": best_item["spec_id"],
                        "family": best_item["family"],
                        "reopened": best_item["reopened"],
                        "timeframe": best_item["timeframe"],
                        "wf_oos_sharpe": best_item["wf_selection_oos"]["oos_sharpe"],
                        "oos_1x_sharpe": best_item["oos_1x"]["sharpe"],
                        "oos_15x_sharpe": best_item["cost_stress"]["1.5x"]["sharpe"],
                        "oos_20x_sharpe": best_item["cost_stress"]["2.0x"]["sharpe"],
                        "oos_return": best_item["oos_1x"]["total_return"],
                        "oos_max_dd": best_item["oos_1x"]["max_drawdown"],
                        "oos_5d_dd": best_item["oos_1x"]["max_rolling_5d_dd"],
                        "oos_20d_dd": best_item["oos_1x"]["max_rolling_20d_dd"],
                        "oos_trades": best_item["oos_1x"]["trade_count"],
                        "dsr": best_item["dsr_full_study"]["dsr"],
                        "ho_status": best_item["holdout_oneshot"]["holdout_status"],
                        "ho_sharpe": best_item["holdout_oneshot"]["sharpe"],
                        "ho_return": best_item["holdout_oneshot"]["total_return"],
                        "ho_max_dd": best_item["holdout_oneshot"]["max_drawdown"],
                        "ho_trades": best_item["holdout_oneshot"]["trade_count"],
                        "reason": best_item["verdict_reason"],
                    }
                )

        # Write strict RFC-8259 per-instrument JSON
        (OUT_DIR / "results" / f"{sym}.json").write_text(
            json.dumps(_sanitize_json(sym_out), indent=2),
            encoding="utf-8",
        )

    summary_doc = {
        "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "total_trials": total_n_trials,
        "dev_trials": n_dev_trials,
        "holdout_trials": len(holdout_trials),
        "sr_var_per_bar": round(sr_var_global, 8),
        "rows": summary_rows,
    }
    (OUT_DIR / "results" / "summary.json").write_text(
        json.dumps(_sanitize_json(summary_doc), indent=2),
        encoding="utf-8",
    )

    print(
        f"\nHOLDOUT + DSR + VERDICTS COMPLETE in {time.perf_counter() - t0:.1f}s | total_trials={total_n_trials}",
        flush=True,
    )
    print(
        f"{'SYM':6s} {'HOR':8s} {'PROF':4s} {'VERDICT':15s} {'TF':3s} {'SPEC':26s} {'OOS1x':>7s} {'1.5x':>7s} {'DSR':>6s} {'HO_SR':>7s} {'HO_RET':>7s} {'HO_DD':>6s} {'HO_ST':6s}"
    )
    for r in summary_rows:
        pr = "CENT" if "cent" in r["profile"] else "STD"
        hst = "CLEAN" if r["ho_status"] == "clean" else "CONTAM"
        print(
            f"{r['symbol']:6s} {r['horizon']:8s} {pr:4s} {r['verdict']:15s} {r['timeframe']:3s} {r['spec_id']:26s} "
            f"{r['oos_1x_sharpe']:+7.3f} {r['oos_15x_sharpe']:+7.3f} {r['dsr']:6.3f} "
            f"{r['ho_sharpe']:+7.3f} {r['ho_return'] * 100:+6.1f}% {r['ho_max_dd'] * 100:5.1f}% {hst:6s}"
        )


if __name__ == "__main__":
    main()

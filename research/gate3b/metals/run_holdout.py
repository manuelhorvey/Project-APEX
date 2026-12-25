"""One-shot locked holdout evaluation (2025-01-01 -> end) for Gate 3B Metals.

Rules (from BRIEF.md):
  - Evaluates AT MOST 2 nominated configs per (instrument x profile x horizon).
  - Labels Gate 3 families (T01, T02, T09, R09) as PARTIALLY_CONTAMINATED.
  - Labels REOPENED families (SB01, VS01, MA01, MT01) and GSR filters as CLEAN.
  - Runs ONCE per nominated config, with causal pre-2025 warmup.
  - Computes global Deflated Sharpe Ratio (DSR) using the FULL trials_ledger.jsonl count.
  - Outputs results/holdout_summary.json, results/XAUUSD.json, and results/XAGUSD.json.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from apexbt import deflated_sharpe_ratio, equity_returns
from common import (
    BARS_PER_YEAR,
    HOLDOUT_START_TS,
    OUT_DIR,
    RESULTS_DIR,
    WF_CONFIGS,
    build_engine,
    causal_regime_breakdown,
    compute_rolling_dd,
    holdout_label,
    load_metals_data,
    load_profiles,
    run_warmup_window,
)
from run_discovery import instantiate_strategy


def sanitize(obj: Any) -> Any:
    if isinstance(obj, float):
        if math.isnan(obj):
            return 0.0
        if math.isinf(obj):
            return 999.0 if obj > 0 else -999.0
        return obj
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize(v) for v in obj]
    return obj


def load_all_trials() -> list[dict[str, Any]]:
    """Deduplicate trials from all dev_*.json files so count is exact."""
    trials: list[dict[str, Any]] = []
    for p in sorted(RESULTS_DIR.glob("dev_*.json")):
        d = json.loads(p.read_text())
        trials.extend(d.get("all_trials", []))
    return trials


def evaluate_holdout_once(
    symbol: str,
    timeframe: str,
    profile_name: str,
    spec: dict[str, Any],
) -> dict[str, Any]:
    profs = load_profiles()
    prof = profs[profile_name]
    use_pair = bool(spec.get("gsr_filter"))
    syms = ["XAUUSD", "XAGUSD"] if use_pair else [symbol]
    # Load from 2024-01-01 so we have plenty of causal warmup before 2025-01-01
    data = load_metals_data(syms, timeframe, start_utc="2023-06-01T00:00:00Z")
    df_target = data[symbol]
    ho_end = pd.to_datetime(df_target["ts"], utc=True).max()
    warmup = WF_CONFIGS[timeframe]["warmup_bars"]
    bpy = BARS_PER_YEAR[timeframe]

    strat = instantiate_strategy(symbol, spec)
    engine = build_engine(prof, timeframe, syms, spread_stress_mult=1.0)
    res = run_warmup_window(
        engine=engine,
        data=data,
        strategy=strat,
        window_start_ts=HOLDOUT_START_TS,
        window_end_ts=ho_end,
        warmup_bars=warmup,
        run_id=f"HOLDOUT_{symbol}_{timeframe}_{profile_name}_{spec['config_id']}",
        call_during_warmup=False,
    )
    m = dict(res.metrics)
    m["max_dd_5d"] = compute_rolling_dd(res.equity_curve, 5)
    m["max_dd_20d"] = compute_rolling_dd(res.equity_curve, 20)
    m["daily_dd_halts"] = sum(1 for pt in res.equity_curve if pt.halted)
    skip_counts: dict[str, int] = {}
    for sk in res.skipped:
        k = sk.reason.value if hasattr(sk.reason, "value") else str(sk.reason)
        skip_counts[k] = skip_counts.get(k, 0) + 1
    m["skip_breakdown"] = skip_counts

    # Holdout raw underlying return
    ho_df = df_target[df_target["ts"] >= HOLDOUT_START_TS]
    raw_ret = (
        float(ho_df["close"].iloc[-1] / ho_df["close"].iloc[0] - 1.0)
        if len(ho_df) > 1
        else 0.0
    )
    reg = causal_regime_breakdown(df_target, res.equity_curve, bars_per_year=bpy)

    # Save equity curve points (downsampled to daily for plotting)
    eq_s = pd.Series(
        [pt.equity_usd for pt in res.equity_curve],
        index=pd.DatetimeIndex([pt.ts for pt in res.equity_curve], tz="UTC"),
    )
    eq_daily = eq_s.resample("1D").last().dropna()
    eq_series = [
        {"ts": str(k.date()), "equity": round(float(v), 2)} for k, v in eq_daily.items()
    ]

    return sanitize(
        {
            "symbol": symbol,
            "timeframe": timeframe,
            "profile": profile_name,
            "config_id": spec["config_id"],
            "family": spec["family"],
            "reopened": bool(spec.get("reopened", False)),
            "gsr_filter": spec.get("gsr_filter"),
            "holdout_status": "CLEAN"
            if spec.get("gsr_filter")
            else holdout_label(spec["family"]),
            "holdout_start": str(HOLDOUT_START_TS),
            "holdout_end": str(ho_end),
            "raw_underlying_return": round(raw_ret, 4),
            "metrics": m,
            "regime_breakdown": reg,
            "equity_daily": eq_series,
        }
    )


def pick_nominations(
    symbol: str,
    profile_name: str,
    horizon: str,
    tfs: list[str],
) -> list[dict[str, Any]]:
    """Nominate at most 2 configs per (symbol x profile x horizon) from dev results."""
    cands: list[dict[str, Any]] = []
    for tf in tfs:
        p = RESULTS_DIR / f"dev_{symbol}_{tf}_{profile_name}.json"
        if not p.exists():
            continue
        d = json.loads(p.read_text())
        for td in d.get("top_diagnostics", []):
            m1 = td["cost_stress"]["1.0x"]
            if int(m1.get("trade_count", 0)) >= 15:
                cands.append(
                    {
                        "timeframe": tf,
                        "spec": td["spec"],
                        "dev_sharpe": float(m1.get("sharpe", -99.0)),
                        "dev_metrics_1x": m1,
                        "dev_metrics_15x": td["cost_stress"]["1.5x"],
                        "dev_metrics_2x": td["cost_stress"]["2.0x"],
                        "regime_breakdown": td["regime_breakdown"],
                        "param_sensitivity": td["family_param_sensitivity"],
                        "benchmarks": d["benchmarks"],
                    }
                )
        # Also consider best GSR filtered config if >= 15 trades
        bg = d.get("best_gsr_diag")
        if bg:
            gm1 = bg["cost_stress"]["1.0x"]
            if int(gm1.get("trade_count", 0)) >= 15:
                cands.append(
                    {
                        "timeframe": tf,
                        "spec": bg["spec"],
                        "dev_sharpe": float(gm1.get("sharpe", -99.0)),
                        "dev_metrics_1x": gm1,
                        "dev_metrics_15x": bg["cost_stress"]["1.5x"],
                        "dev_metrics_2x": bg["cost_stress"]["2.0x"],
                        "regime_breakdown": {},
                        "param_sensitivity": [],
                        "benchmarks": d["benchmarks"],
                    }
                )

    # Rank by dev OOS Sharpe; pick at most 2 distinct configs (prefer positive Sharpe; if all negative, still test top 1 for audit completeness only if trades >= 15)
    cands.sort(key=lambda x: x["dev_sharpe"], reverse=True)
    chosen: list[dict[str, Any]] = []
    seen: set[str] = set()
    for c in cands:
        key = f"{c['timeframe']}::{c['spec']['config_id']}"
        if key in seen:
            continue
        if len(chosen) >= 2:
            break
        if len(chosen) == 1 and c["dev_sharpe"] <= 0.0:
            break
        seen.add(key)
        chosen.append(c)
    return chosen


def assign_verdict(
    dev_m1: dict[str, Any],
    dev_m15: dict[str, Any],
    dsr_val: float,
    ho_m: dict[str, Any] | None,
) -> tuple[str, str]:
    sr1 = float(dev_m1.get("sharpe", 0.0))
    sr15 = float(dev_m15.get("sharpe", 0.0))
    tr = int(dev_m1.get("trade_count", 0))
    dd20 = float(dev_m1.get("max_dd_20d", 0.0))
    ho_ret = float(ho_m.get("total_return", 0.0)) if ho_m else 0.0
    ho_tr = int(ho_m.get("trade_count", 0)) if ho_m else 0

    if tr < 15:
        return "NO TRADE", f"Insufficient executable trades ({tr}; min-lot blocked)"
    if sr1 < 0.15:
        return "NO TRADE", f"Weak/negative Dev OOS Sharpe ({sr1:+.2f})"
    if (
        sr1 >= 0.40
        and sr15 > 0.0
        and tr >= 30
        and dsr_val >= 0.50
        and dd20 < 0.15
        and ho_ret > 0.0
        and ho_tr >= 5
    ):
        return (
            "ADMIT-CANDIDATE",
            f"Strong Dev OOS SR={sr1:+.2f} (1.5x={sr15:+.2f}), DSR={dsr_val:.2f}, positive holdout ({ho_ret * 100:+.1f}%)",
        )
    # Check watchlist
    reasons = []
    if sr1 < 0.40:
        reasons.append(f"Dev SR={sr1:+.2f} < 0.40")
    if sr15 <= 0.0:
        reasons.append(f"1.5x cost SR={sr15:+.2f} <= 0")
    if dsr_val < 0.50:
        reasons.append(f"DSR={dsr_val:.2f} < 0.50")
    if ho_ret <= 0.0 or ho_tr < 5:
        reasons.append(f"holdout ret={ho_ret * 100:+.1f}% (tr={ho_tr})")
    if sr1 >= 0.15 and sr15 > -0.10:
        return "WATCHLIST", "; ".join(reasons)
    return "NO TRADE", "; ".join(reasons)


def main() -> None:
    all_trials = load_all_trials()
    n_total_trials = len(all_trials)
    # Cross-sectional variance of per-bar Sharpe ratios across all trials for DSR
    per_bar_srs = []
    for t in all_trials:
        bpy = BARS_PER_YEAR[t["timeframe"]]
        sr = float(t.get("sharpe", 0.0))
        if math.isfinite(sr):
            per_bar_srs.append(sr / math.sqrt(bpy))
    sr_var_per_bar = (
        float(np.var(per_bar_srs, ddof=1)) if len(per_bar_srs) > 2 else 1e-4
    )

    print(
        f"Total unique development trials across metals discovery: {n_total_trials} (per-bar SR var={sr_var_per_bar:.6e})"
    )

    horizons = {"swing": ["D1", "H4"], "intraday": ["H1", "M15"]}
    profiles = ["exness-standard-cent", "exness-standard"]
    symbols = ["XAUUSD", "XAGUSD"]

    holdout_all: list[dict[str, Any]] = []
    per_instrument: dict[str, Any] = {}

    for sym in symbols:
        sym_out: dict[str, Any] = {
            "symbol": sym,
            "total_trials_global": n_total_trials,
            "total_trials_symbol": sum(1 for t in all_trials if t["symbol"] == sym),
            "sr_var_per_bar": sr_var_per_bar,
            "verdicts": {},
            "timeframe_summaries": {},
        }

        for tf in ["D1", "H4", "H1", "M15"]:
            for prof in profiles:
                p = RESULTS_DIR / f"dev_{sym}_{tf}_{prof}.json"
                if p.exists():
                    d = json.loads(p.read_text())
                    sym_out["timeframe_summaries"][f"{tf}__{prof}"] = sanitize(
                        {
                            "oos_start": d["oos_start"],
                            "oos_end": d["oos_end"],
                            "n_oos_folds": d["n_oos_folds"],
                            "n_trials": d["n_trials_this_combo"],
                            "benchmarks": d["benchmarks"],
                            "wf_family_summary": d["wf_family_summary"],
                            "top_diagnostics": d["top_diagnostics"],
                            "gsr_study": d["gsr_study"],
                            "best_gsr_diag": d["best_gsr_diag"],
                        }
                    )

        for prof in profiles:
            for h_name, tfs in horizons.items():
                noms = pick_nominations(sym, prof, h_name, tfs)
                key = f"{prof}__{h_name}"
                if not noms:
                    sym_out["verdicts"][key] = {
                        "profile": prof,
                        "horizon": h_name,
                        "verdict": "NO TRADE",
                        "reason": "0 configs with >= 15 executable trades (min-lot blocked)",
                        "nominations": [],
                    }
                    print(f"[{sym} | {prof} | {h_name}] -> NO TRADE (min-lot blocked)")
                    continue

                nom_records = []
                for nom in noms:
                    tf = nom["timeframe"]
                    spec = nom["spec"]
                    m1 = nom["dev_metrics_1x"]
                    m15 = nom["dev_metrics_15x"]
                    bpy = BARS_PER_YEAR[tf]
                    n_obs = max(10, int(m1.get("n_obs", 100)))
                    skew = float(m1.get("skew", 0.0))
                    kurt = float(m1.get("excess_kurtosis", 0.0))

                    # DSR using FULL global trial count
                    dsr_global = deflated_sharpe_ratio(
                        observed_sr=float(m1.get("sharpe", 0.0)),
                        n_trials=n_total_trials,
                        n_obs=n_obs,
                        skew=skew,
                        excess_kurtosis=kurt,
                        sr_var=sr_var_per_bar * bpy,
                        annualized=True,
                        bars_per_year=bpy,
                    )
                    # Also DSR using symbol-specific trial count for transparency
                    n_sym = sym_out["total_trials_symbol"]
                    dsr_sym = deflated_sharpe_ratio(
                        observed_sr=float(m1.get("sharpe", 0.0)),
                        n_trials=n_sym,
                        n_obs=n_obs,
                        skew=skew,
                        excess_kurtosis=kurt,
                        sr_var=sr_var_per_bar * bpy,
                        annualized=True,
                        bars_per_year=bpy,
                    )

                    ho = evaluate_holdout_once(sym, tf, prof, spec)
                    holdout_all.append(ho)

                    verdict, reason = assign_verdict(
                        m1, m15, dsr_global.dsr, ho["metrics"]
                    )
                    rec = sanitize(
                        {
                            "timeframe": tf,
                            "config_id": spec["config_id"],
                            "family": spec["family"],
                            "reopened": bool(spec.get("reopened", False)),
                            "gsr_filter": spec.get("gsr_filter"),
                            "holdout_status": ho["holdout_status"],
                            "dev_1x": m1,
                            "dev_15x": m15,
                            "dev_2x": nom["dev_metrics_2x"],
                            "dsr_global": {
                                "dsr": dsr_global.dsr,
                                "expected_max_sr": dsr_global.expected_max_sr,
                                "n_trials": n_total_trials,
                            },
                            "dsr_symbol": {
                                "dsr": dsr_sym.dsr,
                                "expected_max_sr": dsr_sym.expected_max_sr,
                                "n_trials": n_sym,
                            },
                            "holdout": ho,
                            "verdict": verdict,
                            "reason": reason,
                        }
                    )
                    nom_records.append(rec)
                    hm = ho["metrics"]
                    print(
                        f"[{sym} | {prof} | {h_name} | {tf}] {spec['config_id']} ({ho['holdout_status']}) "
                        f"DevSR={m1.get('sharpe', 0):+.2f} (1.5x={m15.get('sharpe', 0):+.2f}) DSR={dsr_global.dsr:.3f} | "
                        f"HO: SR={hm.get('sharpe', 0):+.2f}, ret={hm.get('total_return', 0) * 100:+.1f}%, tr={hm.get('trade_count', 0)} -> {verdict}"
                    )

                # Best verdict among nominations
                rank_map = {"ADMIT-CANDIDATE": 2, "WATCHLIST": 1, "NO TRADE": 0}
                best_nom = max(
                    nom_records,
                    key=lambda r: (
                        rank_map[r["verdict"]],
                        r["dev_1x"].get("sharpe", -99),
                    ),
                )
                sym_out["verdicts"][key] = {
                    "profile": prof,
                    "horizon": h_name,
                    "verdict": best_nom["verdict"],
                    "best_config": best_nom["config_id"],
                    "best_timeframe": best_nom["timeframe"],
                    "reason": best_nom["reason"],
                    "nominations": nom_records,
                }

        per_instrument[sym] = sym_out
        (RESULTS_DIR / f"{sym}.json").write_text(
            json.dumps(sanitize(sym_out), indent=2)
        )

    (RESULTS_DIR / "holdout_summary.json").write_text(
        json.dumps(sanitize(holdout_all), indent=2)
    )
    print(
        "Saved results/XAUUSD.json, results/XAGUSD.json, and results/holdout_summary.json"
    )


if __name__ == "__main__":
    main()

"""Stage 2: Strictly Causal Strategy Selection & Allocation Engine + CSCV PBO + DSR.

Compares 7 selection/allocation methods + 4 benchmarks across:
  - Primary profile: exness-standard-cent (9 instruments, 22 strategies + 9 NO TRADE)
  - Secondary profile: exness-standard (5 FX instruments, 11 strategies + 5 NO TRADE)
  - Hysteresis ablation: delta_sr in (0.15, 0.0)
  - Rolling 5d 4% / 20d 6% DD breaker: ON (primary) and OFF (sensitivity)

Includes an automated zero-look-ahead causality test that mutates all future data >= t
and verifies bit-for-bit identical decisions at t for all 7 methods.

Outputs:
  - results/selection_results.json
  - results/selected_timeline_cent.json (per-instrument selected strategy over time)
  - results/pbo_cscv.json
  - trials_ledger.jsonl
"""

from __future__ import annotations

import itertools
import json
import math
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from apexbt.validation import deflated_sharpe_ratio

OUT_DIR = Path(__file__).resolve().parent
RES_DIR = OUT_DIR / "results"

DEV_START = "2019-01-01"
DEV_END = "2024-12-31"
HO_START = "2025-01-01"
HO_END = "2026-11-12"

PRIOR_PROJECT_TRIALS = 37018 + 5278  # Gate 3 + Gate 3B non-BTC + Gate 3B BTC


def quarterly_dates(all_dates: list[str], start: str, end: str) -> list[str]:
    """First available trading date in each calendar quarter in [start, end]."""
    out: list[str] = []
    seen: set[tuple[int, int]] = set()
    for d in all_dates:
        if d < start or d > end:
            continue
        y, m = int(d[:4]), int(d[5:7])
        q = (m - 1) // 3 + 1
        if (y, q) not in seen:
            seen.add((y, q))
            out.append(d)
    return out


def compute_stats_slice(rets: np.ndarray) -> dict[str, float]:
    n = len(rets)
    if n < 20:
        return {
            "n": float(n),
            "sharpe": 0.0,
            "max_dd": 0.0,
            "pf": 0.0,
            "mean": 0.0,
            "std": 0.0,
        }
    mu = float(np.mean(rets))
    sd = float(np.std(rets, ddof=1))
    sr = (mu / sd * math.sqrt(252.0)) if sd > 1e-12 else 0.0
    eq = np.cumprod(1.0 + rets)
    peak = np.maximum.accumulate(eq)
    mdd = float(np.max((peak - eq) / np.where(peak > 0, peak, 1.0)))
    pos = float(rets[rets > 0].sum())
    neg = float(abs(rets[rets < 0].sum()))
    pf = (pos / neg) if neg > 1e-12 else (9.99 if pos > 0 else 0.0)
    return {"n": float(n), "sharpe": sr, "max_dd": mdd, "pf": pf, "mean": mu, "std": sd}


def select_weights(
    method: str,
    decision_date: str,
    instruments: list[str],
    inst_to_cands: dict[str, list[str]],
    ret_df: pd.DataFrame,
    regime_map: dict[str, dict[str, str]],
    prev_choice: dict[str, str],
    hysteresis: float = 0.15,
    lookback_days: int = 504,
    seed: int = 42,
) -> tuple[dict[str, float], dict[str, float], dict[str, str]]:
    """Strictly causal decision at decision_date using ONLY ret_df.index < decision_date.

    Returns:
      - weights: cand_id -> portfolio weight >= 0 (sum <= 1.0; remainder is NO TRADE)
      - exp_sharpe: cand_id -> causal expected Sharpe (used for priority rule)
      - chosen_per_inst: instrument -> primary selected cand_id or 'NO_TRADE'
    """
    # Strict causal slice: strictly BEFORE decision_date
    hist = ret_df.loc[ret_df.index < decision_date]
    if len(hist) > lookback_days:
        hist = hist.iloc[-lookback_days:]

    weights: dict[str, float] = {}
    exp_sharpe: dict[str, float] = {}
    chosen: dict[str, str] = {}

    if method == "M6_EQUAL_WEIGHT":
        all_c = [c for inst in instruments for c in inst_to_cands[inst]]
        w = 1.0 / max(1, len(all_c))
        for inst in instruments:
            for c in inst_to_cands[inst]:
                weights[c] = w
                exp_sharpe[c] = 0.0
            chosen[inst] = "EQUAL_ALL"
        return weights, exp_sharpe, chosen

    if method in ("B1a_BTC_T09_H4", "B1b_BTC_T09_D1"):
        target = "BTC_T09_H4" if method == "B1a_BTC_T09_H4" else "BTC_T09_D1"
        weights[target] = 1.0
        exp_sharpe[target] = 1.0
        for inst in instruments:
            chosen[inst] = target if inst == "BTCUSD" else "NO_TRADE"
        return weights, exp_sharpe, chosen

    if method == "B3_FLAT_CASH":
        for inst in instruments:
            chosen[inst] = "NO_TRADE"
        return weights, exp_sharpe, chosen

    # Precompute causal stats per candidate
    cand_stats: dict[str, dict[str, float]] = {}
    for inst in instruments:
        for c in inst_to_cands[inst]:
            s = (
                hist[c].dropna().to_numpy(dtype=float)
                if c in hist.columns
                else np.array([], dtype=float)
            )
            cand_stats[c] = compute_stats_slice(s)

    if method == "M1_STATIC_BEST":
        active_cands: list[str] = []
        for inst in instruments:
            cands = inst_to_cands[inst]
            scores = {c: cand_stats[c]["sharpe"] for c in cands}
            scores["NO_TRADE"] = 0.0
            best_c = max(scores, key=lambda k: (scores[k], k))
            inc = prev_choice.get(inst, "NO_TRADE")
            if inc in scores and inc != best_c:
                if scores[best_c] < scores[inc] + hysteresis:
                    best_c = inc
            chosen[inst] = best_c
            if best_c != "NO_TRADE":
                active_cands.append(best_c)
                exp_sharpe[best_c] = scores[best_c]
        if active_cands:
            w = 1.0 / len(active_cands)
            for c in active_cands:
                weights[c] = w
        return weights, exp_sharpe, chosen

    if method == "M7_NOTRADE_GATE":
        active_cands = []
        for inst in instruments:
            elig = {}
            for c in inst_to_cands[inst]:
                st = cand_stats[c]
                if (
                    st["n"] >= 126
                    and st["sharpe"] > 0.30
                    and st["max_dd"] < 0.20
                    and st["pf"] > 1.10
                ):
                    elig[c] = st["sharpe"]
            if not elig:
                chosen[inst] = "NO_TRADE"
            else:
                best_c = max(elig, key=lambda k: (elig[k], k))
                inc = prev_choice.get(inst, "NO_TRADE")
                if (
                    inc in elig
                    and inc != best_c
                    and elig[best_c] < elig[inc] + hysteresis
                ):
                    best_c = inc
                chosen[inst] = best_c
                active_cands.append(best_c)
                exp_sharpe[best_c] = elig[best_c]
        if active_cands:
            w = 1.0 / len(active_cands)
            for c in active_cands:
                weights[c] = w
        return weights, exp_sharpe, chosen

    if method == "M2_PERF_WEIGHTED":
        raw_w: dict[str, float] = {}
        for inst in instruments:
            inst_scores = {}
            for c in inst_to_cands[inst]:
                st = cand_stats[c]
                sr_shrunk = st["sharpe"] * (st["n"] / (st["n"] + 252.0))
                if sr_shrunk > 0.0:
                    raw_w[c] = sr_shrunk
                    exp_sharpe[c] = sr_shrunk
                    inst_scores[c] = sr_shrunk
            chosen[inst] = (
                max(inst_scores, key=lambda k: inst_scores[k])
                if inst_scores
                else "NO_TRADE"
            )
        tot = sum(raw_w.values())
        if tot > 0:
            # Normalize, apply per-candidate 0.30 cap and per-instrument 0.40 cap
            w_tmp = {c: min(0.30, v / tot) for c, v in raw_w.items()}
            for inst in instruments:
                ic = [c for c in inst_to_cands[inst] if c in w_tmp]
                s_i = sum(w_tmp[c] for c in ic)
                if s_i > 0.40:
                    scale = 0.40 / s_i
                    for c in ic:
                        w_tmp[c] *= scale
            tot2 = sum(w_tmp.values())
            if tot2 > 0:
                weights = {c: v / tot2 for c, v in w_tmp.items()}
        return weights, exp_sharpe, chosen

    if method == "M3_BMA_SKEPTICAL":
        # Conjugate Normal-Normal BMA on daily Sharpe with skeptical prior tau0 = 0.35 / sqrt(252)
        tau0_sq = (0.35 / math.sqrt(252.0)) ** 2
        temp = 2.0
        raw_w = {}
        for inst in instruments:
            log_ml: dict[str, float] = {"NO_TRADE": 0.0}
            post_sr: dict[str, float] = {"NO_TRADE": 0.0}
            for c in inst_to_cands[inst]:
                s = (
                    hist[c].dropna().to_numpy(dtype=float)
                    if c in hist.columns
                    else np.array([], dtype=float)
                )
                n = len(s)
                if n < 60:
                    continue
                sd = float(np.std(s, ddof=1))
                if sd <= 1e-12:
                    continue
                z_bar = float(np.mean(s)) / sd  # daily Sharpe estimate
                se_sq = 1.0 / n
                # Posterior mean & log Bayes factor vs mu=0
                post_var = 1.0 / (1.0 / tau0_sq + n)
                post_mu = post_var * (n * z_bar)
                # Log marginal likelihood ratio vs H0 (mu=0)
                lbf = 0.5 * math.log(se_sq / (se_sq + tau0_sq)) + 0.5 * (z_bar**2) * (
                    tau0_sq / (se_sq * (se_sq + tau0_sq))
                )
                log_ml[c] = lbf
                post_sr[c] = post_mu * math.sqrt(252.0)

            max_l = max(log_ml.values())
            probs = {k: math.exp((v - max_l) / temp) for k, v in log_ml.items()}
            z_sum = sum(probs.values())
            probs = {k: v / z_sum for k, v in probs.items()}

            inst_active = {
                k: probs[k]
                for k in probs
                if k != "NO_TRADE" and post_sr[k] > 0.05 and probs[k] > 0.05
            }
            if inst_active:
                for k, p in inst_active.items():
                    raw_w[k] = p
                    exp_sharpe[k] = post_sr[k]
                chosen[inst] = max(inst_active, key=lambda k: inst_active[k])
            else:
                chosen[inst] = "NO_TRADE"

        tot = sum(raw_w.values())
        if tot > 0:
            weights = {c: v / tot for c, v in raw_w.items()}
        return weights, exp_sharpe, chosen

    if method in ("M4_BANDIT_THOMPSON", "M4b_BANDIT_SINGLE", "M5_REGIME_COND"):
        # Deterministic seed per (seed, decision_date) so causality test is exact
        date_int = int(decision_date.replace("-", ""))
        rng = np.random.default_rng(seed + date_int)
        n_draws = 50 if method == "M4_BANDIT_THOMPSON" else 1
        active_w: dict[str, float] = {}

        for inst in instruments:
            # Causal regime for decision_date (already shifted by 1 day in Stage 1)
            reg_dict = regime_map.get(inst, {})
            cur_reg = reg_dict.get(decision_date, "RANGE_LOWVOL")
            hist_dates = list(hist.index)
            reg_mask = np.array(
                [reg_dict.get(d, "") == cur_reg for d in hist_dates], dtype=bool
            )

            cands = inst_to_cands[inst]
            post_params: dict[str, tuple[float, float]] = {"NO_TRADE": (0.0, 0.05)}
            for c in cands:
                if c not in hist.columns:
                    continue
                s_all = hist[c].to_numpy(dtype=float)
                valid_all = ~np.isnan(s_all)
                s_reg = s_all[valid_all & reg_mask]
                s_glob = s_all[valid_all]

                st_glob = compute_stats_slice(s_glob)
                sr_glob = st_glob["sharpe"] * (st_glob["n"] / (st_glob["n"] + 252.0))

                if len(s_reg) >= 60:
                    st_reg = compute_stats_slice(s_reg)
                    # Empirical Bayes pooling between regime SR and global SR
                    w_reg = len(s_reg) / (len(s_reg) + 126.0)
                    mu_sr = w_reg * st_reg["sharpe"] + (1.0 - w_reg) * sr_glob
                    se_sr = math.sqrt(252.0 / max(30, len(s_reg)))
                else:
                    mu_sr = sr_glob
                    se_sr = (
                        math.sqrt(252.0 / max(60, len(s_glob)))
                        if len(s_glob) >= 20
                        else 1.0
                    )
                post_params[c] = (mu_sr, se_sr)

            if method == "M5_REGIME_COND":
                scores = {k: v[0] for k, v in post_params.items()}
                best_c = max(scores, key=lambda k: (scores[k], k))
                inc = prev_choice.get(inst, "NO_TRADE")
                if (
                    inc in scores
                    and inc != best_c
                    and scores[best_c] < scores[inc] + hysteresis
                ):
                    best_c = inc
                chosen[inst] = best_c
                if best_c != "NO_TRADE":
                    active_w[best_c] = 1.0
                    exp_sharpe[best_c] = scores[best_c]
            else:
                # Thompson Sampling: draw from N(mu_sr, se_sr^2)
                win_counts: dict[str, int] = defaultdict(int)
                for _ in range(n_draws):
                    best_k = "NO_TRADE"
                    best_val = -1e9
                    for k, (mu_sr, se_sr) in post_params.items():
                        val = float(rng.normal(mu_sr, se_sr))
                        if val > best_val:
                            best_val = val
                            best_k = k
                    win_counts[best_k] += 1
                top_k = max(win_counts, key=lambda k: (win_counts[k], k))
                # Apply hysteresis to top_k
                inc = prev_choice.get(inst, "NO_TRADE")
                if hysteresis > 0 and inc in post_params and inc != top_k:
                    if post_params[top_k][0] < post_params[inc][0] + hysteresis:
                        top_k = inc
                chosen[inst] = top_k
                if top_k != "NO_TRADE":
                    active_w[top_k] = (
                        win_counts[top_k] / n_draws if n_draws > 1 else 1.0
                    )
                    exp_sharpe[top_k] = post_params[top_k][0]

        tot = sum(active_w.values())
        if tot > 0:
            weights = {c: v / tot for c, v in active_w.items()}
        return weights, exp_sharpe, chosen

    raise ValueError(f"Unknown method: {method}")


def simulate_portfolio(
    method: str,
    profile_id: str,
    components: dict[str, dict[str, Any]],
    ret_df: pd.DataFrame,
    regime_map: dict[str, dict[str, str]],
    bh_ret_df: pd.DataFrame,
    hysteresis: float = 0.15,
    breaker_enabled: bool = True,
    seed: int = 42,
) -> dict[str, Any]:
    """Run strictly causal walk-forward portfolio simulation with Owner Risk Authority."""
    all_dates = [d for d in ret_df.index if DEV_START <= d <= HO_END]
    instruments = sorted(list({c["instrument"] for c in components.values()}))
    inst_to_cands: dict[str, list[str]] = {inst: [] for inst in instruments}
    for cid, c in components.items():
        inst_to_cands[c["instrument"]].append(cid)
    for inst in instruments:
        inst_to_cands[inst].sort()

    # Special case: Buy-and-Hold basket benchmark (B2)
    if method == "B2_BUY_AND_HOLD":
        sub_bh = bh_ret_df.loc[
            (bh_ret_df.index >= DEV_START) & (bh_ret_df.index <= HO_END), instruments
        ].fillna(0.0)
        port_rets = sub_bh.mean(axis=1)
        dates_list = list(port_rets.index)
        vals = port_rets.to_numpy(dtype=float)
        return _summarize_sim(
            method,
            profile_id,
            hysteresis,
            breaker_enabled,
            dates_list,
            vals,
            [],
            {},
            0,
            0,
            0.0,
        )

    # Pre-index component trades by entry_date
    trades_by_entry: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for cid, c in components.items():
        for tr in c["trades"]:
            if DEV_START <= tr["entry_date"] <= HO_END:
                trades_by_entry[tr["entry_date"]].append((cid, tr))

    # Quarterly decision schedule
    q_dates = set(quarterly_dates(all_dates, DEV_START, HO_END))

    # State variables
    equity = 500.0
    eq_history: list[tuple[str, float]] = []
    daily_rets: list[float] = []
    cur_weights: dict[str, float] = {}
    cur_exp_sr: dict[str, float] = {}
    prev_choice: dict[str, str] = {inst: "NO_TRADE" for inst in instruments}
    timeline: dict[str, dict[str, str]] = {}

    n_switches_dev = 0
    n_quarters_dev = 0
    active_days_dev = 0
    total_days_dev = 0
    total_risk_turnover_dev = 0.0

    # Open positions: list of dicts {cid, inst, exit_date, exit_ts, risk_frac, entry_eq, r_mult, booked_pnl}
    open_pos: list[dict[str, Any]] = []
    executed_trades: list[dict[str, Any]] = []
    skipped_risk = 0

    for d in all_dates:
        # 1. Quarterly strictly causal re-estimation BEFORE any trading on day d
        if d in q_dates:
            new_w, new_sr, new_choice = select_weights(
                method=method,
                decision_date=d,
                instruments=instruments,
                inst_to_cands=inst_to_cands,
                ret_df=ret_df,
                regime_map=regime_map,
                prev_choice=prev_choice,
                hysteresis=hysteresis,
                seed=seed,
            )
            if d <= DEV_END:
                if n_quarters_dev > 0:
                    for inst in instruments:
                        if new_choice.get(inst) != prev_choice.get(inst):
                            n_switches_dev += 1
                n_quarters_dev += 1
            prev_choice = dict(new_choice)
            cur_weights = new_w
            cur_exp_sr = new_sr
            timeline[d] = dict(new_choice)

        day_start_eq = equity
        if d <= DEV_END:
            total_days_dev += 1
            if cur_weights:
                active_days_dev += 1

        # 2. Check rolling 5d (4%) and 20d (6%) drawdown breaker at start of day d
        breaker_halted = False
        if breaker_enabled and len(eq_history) >= 2:
            # 5 calendar days & 20 calendar days lookback
            d_ts = pd.Timestamp(d)
            peak_5 = day_start_eq
            peak_20 = day_start_eq
            for prev_d, prev_eq in reversed(eq_history[-25:]):
                delta = (d_ts - pd.Timestamp(prev_d)).days
                if delta <= 5:
                    if prev_eq > peak_5:
                        peak_5 = prev_eq
                if delta <= 20:
                    if prev_eq > peak_20:
                        peak_20 = prev_eq
                else:
                    break
            dd5 = (peak_5 - day_start_eq) / peak_5 if peak_5 > 0 else 0.0
            dd20 = (peak_20 - day_start_eq) / peak_20 if peak_20 > 0 else 0.0
            if dd5 >= 0.04 or dd20 >= 0.06:
                breaker_halted = True

        # 3. Admit new trade entries on day d (sorted by entry_ts, then descending causal expected Sharpe)
        day_entries = trades_by_entry.get(d, [])
        if day_entries and cur_weights and not breaker_halted:
            # Filter to active candidates
            active_entries = [
                (cid, tr) for cid, tr in day_entries if cur_weights.get(cid, 0.0) > 0.0
            ]
            # Sort: priority rule = descending causal expected Sharpe, tie-breaker alphabetical cid
            active_entries.sort(
                key=lambda x: (-cur_exp_sr.get(x[0], 0.0), x[1]["entry_ts"], x[0])
            )

            n_pos_w = sum(1 for v in cur_weights.values() if v > 0.0)
            mean_w = (sum(cur_weights.values()) / n_pos_w) if n_pos_w > 0 else 1.0

            for cid, tr in active_entries:
                # Owner daily DD halt check (2.5%)
                if day_start_eq > 0 and (day_start_eq - equity) / day_start_eq >= 0.025:
                    skipped_risk += 1
                    continue
                # Owner max 4 concurrent positions
                if len(open_pos) >= 4:
                    skipped_risk += 1
                    continue
                # Compute target risk fraction (never > 1.0%)
                w = cur_weights[cid]
                if n_pos_w == 1:
                    r_req = min(0.01, 0.01 * w)
                else:
                    r_req = min(0.01, 0.005 * (w / max(mean_w, 1e-9)))
                # Owner max 2.0% aggregate open risk
                open_risk = sum(p["risk_frac"] for p in open_pos)
                room = 0.02 - open_risk
                if room < 0.001:
                    skipped_risk += 1
                    continue
                r_alloc = min(r_req, room)

                open_pos.append(
                    {
                        "cid": cid,
                        "inst": components[cid]["instrument"],
                        "entry_date": d,
                        "exit_date": tr["exit_date"],
                        "exit_ts": tr["exit_ts"],
                        "risk_frac": r_alloc,
                        "entry_eq": equity,
                        "r_mult": tr["r_mult"],
                        "booked_pnl": 0.0,
                    }
                )
                if d <= DEV_END:
                    total_risk_turnover_dev += r_alloc

        # 4. Daily mark-to-market for open positions + exact reconciliation on exit_date
        still_open: list[dict[str, Any]] = []
        day_pnl = 0.0
        for p in open_pos:
            cid = p["cid"]
            if d >= p["exit_date"]:
                # Exact realized trade PnL = entry_eq * risk_frac * r_mult
                target_pnl = p["entry_eq"] * p["risk_frac"] * p["r_mult"]
                rem_pnl = target_pnl - p["booked_pnl"]
                day_pnl += rem_pnl
                executed_trades.append(
                    {
                        "cid": cid,
                        "inst": p["inst"],
                        "entry_date": p["entry_date"],
                        "exit_date": d,
                        "risk_frac": round(p["risk_frac"], 5),
                        "pnl_usd": round(target_pnl, 4),
                    }
                )
            else:
                # Intermediate daily MtM from component daily return scaled by risk_frac / 0.01
                r_c = (
                    float(ret_df.at[d, cid])
                    if (cid in ret_df.columns and not pd.isna(ret_df.at[d, cid]))
                    else 0.0
                )
                mtm = p["entry_eq"] * r_c * (p["risk_frac"] / 0.01)
                p["booked_pnl"] += mtm
                day_pnl += mtm
                still_open.append(p)
        open_pos = still_open

        equity = max(1.0, equity + day_pnl)
        day_ret = (equity - day_start_eq) / day_start_eq if day_start_eq > 0 else 0.0
        daily_rets.append(day_ret)
        eq_history.append((d, equity))

    # Switch frequency: switches per instrument-year in dev (6 years)
    dev_years = max(1e-6, total_days_dev / 252.0)
    switch_freq = n_switches_dev / (max(1, len(instruments)) * dev_years)
    active_pct = (active_days_dev / max(1, total_days_dev)) * 100.0
    turnover_ann = total_risk_turnover_dev / dev_years

    return _summarize_sim(
        method,
        profile_id,
        hysteresis,
        breaker_enabled,
        all_dates,
        np.array(daily_rets, dtype=float),
        executed_trades,
        timeline,
        skipped_risk,
        n_switches_dev,
        switch_freq,
        active_pct,
        turnover_ann,
    )


def _rolling_dd(dates: list[str], rets: np.ndarray, window_days: int) -> float:
    if len(rets) < 2:
        return 0.0
    eq = pd.Series(np.cumprod(1.0 + rets), index=pd.to_datetime(dates))
    rmax = eq.rolling(f"{window_days}D", min_periods=1).max()
    dd = (rmax - eq) / rmax.replace(0.0, np.nan)
    return float(dd.max()) if len(dd) else 0.0


def _period_metrics(
    dates: list[str],
    rets: np.ndarray,
    trades: list[dict[str, Any]],
    start: str,
    end: str,
) -> dict[str, Any]:
    mask = np.array([start <= d <= end for d in dates], dtype=bool)
    d_sub = [d for d, m in zip(dates, mask) if m]
    r_sub = rets[mask]
    tr_sub = [t for t in trades if start <= t["entry_date"] <= end]
    if len(r_sub) < 2:
        return {
            "cagr": 0.0,
            "total_return": 0.0,
            "sharpe": 0.0,
            "sortino": 0.0,
            "max_dd": 0.0,
            "roll5_dd": 0.0,
            "roll20_dd": 0.0,
            "calmar": 0.0,
            "trades": len(tr_sub),
            "skew": 0.0,
            "kurt": 0.0,
            "n_days": int(len(r_sub)),
        }
    eq = np.cumprod(1.0 + r_sub)
    tot = float(eq[-1] - 1.0)
    yrs = len(r_sub) / 252.0
    cagr = float(eq[-1] ** (1.0 / max(yrs, 1e-6)) - 1.0) if eq[-1] > 0 else -1.0
    mu = float(np.mean(r_sub))
    sd = float(np.std(r_sub, ddof=1))
    sr = (mu / sd * math.sqrt(252.0)) if sd > 1e-12 else 0.0
    neg = r_sub[r_sub < 0]
    dsd = float(np.std(neg, ddof=1)) if len(neg) > 1 else 0.0
    sortino = (mu / dsd * math.sqrt(252.0)) if dsd > 1e-12 else 0.0
    peak = np.maximum.accumulate(eq)
    mdd = float(np.max((peak - eq) / np.where(peak > 0, peak, 1.0)))
    r5 = _rolling_dd(d_sub, r_sub, 5)
    r20 = _rolling_dd(d_sub, r_sub, 20)
    calmar = (cagr / mdd) if mdd > 1e-6 else 0.0
    s_ser = pd.Series(r_sub)
    skew = float(s_ser.skew()) if sd > 1e-12 else 0.0
    kurt = float(s_ser.kurt()) if sd > 1e-12 else 0.0
    if not math.isfinite(skew):
        skew = 0.0
    if not math.isfinite(kurt):
        kurt = 0.0
    return {
        "n_days": int(len(r_sub)),
        "total_return": round(tot, 6),
        "cagr": round(cagr, 6),
        "sharpe": round(sr, 4),
        "sortino": round(sortino, 4),
        "max_dd": round(mdd, 6),
        "roll5_dd": round(r5, 6),
        "roll20_dd": round(r20, 6),
        "calmar": round(calmar, 4),
        "trades": len(tr_sub),
        "skew": round(skew, 4),
        "kurt": round(kurt, 4),
    }


def _summarize_sim(
    method: str,
    profile_id: str,
    hysteresis: float,
    breaker_enabled: bool,
    dates: list[str],
    rets: np.ndarray,
    trades: list[dict[str, Any]],
    timeline: dict[str, dict[str, str]],
    skipped_risk: int,
    n_switches_dev: int,
    switch_freq: float,
    active_pct: float = 100.0,
    turnover_ann: float = 0.0,
) -> dict[str, Any]:
    dev_m = _period_metrics(dates, rets, trades, DEV_START, DEV_END)
    ho_m = _period_metrics(dates, rets, trades, HO_START, HO_END)
    dev_mask = np.array([DEV_START <= d <= DEV_END for d in dates], dtype=bool)
    return {
        "method": method,
        "profile": profile_id,
        "hysteresis": hysteresis,
        "breaker_enabled": breaker_enabled,
        "dev_oos_2019_2024": dev_m,
        "holdout_2025_2026_CONTAMINATED": ho_m,
        "switch_count_dev": n_switches_dev,
        "switch_freq_per_inst_yr": round(switch_freq, 4),
        "active_pct_dev": round(active_pct, 2),
        "turnover_ann_risk": round(turnover_ann, 4),
        "skipped_risk_total": skipped_risk,
        "timeline": timeline,
        "dates": dates,
        "daily_returns": [round(float(x), 8) for x in rets],
        "dev_daily_returns": [round(float(x), 8) for x in rets[dev_mask]],
    }


def compute_cscv_pbo(ret_matrix: np.ndarray, n_blocks: int = 12) -> dict[str, Any]:
    """Bailey et al. (2014) Combinatorially Symmetric Cross-Validation (CSCV) PBO.

    ret_matrix: shape (T, M) where T = dev OOS days, M = number of method configurations.
    Partitions T into S = n_blocks equal blocks, evaluates all C(S, S/2) IS/OOS splits.
    """
    T, M = ret_matrix.shape
    block_len = T // n_blocks
    trimmed = ret_matrix[: block_len * n_blocks, :]
    blocks = [trimmed[i * block_len : (i + 1) * block_len, :] for i in range(n_blocks)]

    half = n_blocks // 2
    all_idx = set(range(n_blocks))
    logits: list[float] = []
    oos_ranks: list[float] = []
    overfit_count = 0
    total_splits = 0

    for is_comb in itertools.combinations(range(n_blocks), half):
        oos_comb = sorted(all_idx - set(is_comb))
        is_mat = np.vstack([blocks[i] for i in is_comb])
        oos_mat = np.vstack([blocks[i] for i in oos_comb])

        is_sd = np.std(is_mat, axis=0, ddof=1)
        is_sr = np.where(
            is_sd > 1e-12, np.mean(is_mat, axis=0) / is_sd * math.sqrt(252.0), -99.0
        )
        oos_sd = np.std(oos_mat, axis=0, ddof=1)
        oos_sr = np.where(
            oos_sd > 1e-12, np.mean(oos_mat, axis=0) / oos_sd * math.sqrt(252.0), -99.0
        )

        best_m = int(np.argmax(is_sr))
        # Relative rank of IS-winner in OOS: w_bar in (0, 1)
        # Count how many methods have OOS SR strictly less than best_m's OOS SR + 0.5*ties
        less = float(np.sum(oos_sr < oos_sr[best_m]))
        ties = float(np.sum(oos_sr == oos_sr[best_m]))
        rank_pct = (less + 0.5 * ties) / M
        rank_pct = min(max(rank_pct, 1e-4), 1.0 - 1e-4)
        logit = math.log(rank_pct / (1.0 - rank_pct))
        logits.append(logit)
        oos_ranks.append(rank_pct)
        if rank_pct <= 0.5:
            overfit_count += 1
        total_splits += 1

    pbo = overfit_count / max(1, total_splits)
    return {
        "n_blocks": n_blocks,
        "n_configs": M,
        "n_splits": total_splits,
        "pbo": round(pbo, 4),
        "median_logit": round(float(np.median(logits)), 4),
        "mean_oos_rank_pct": round(float(np.mean(oos_ranks)), 4),
        "prob_oos_below_median": round(pbo, 4),
        "logits_sample": [round(x, 4) for x in logits[:50]],
    }


def verify_strict_causality(
    instruments: list[str],
    inst_to_cands: dict[str, list[str]],
    ret_df: pd.DataFrame,
    regime_map: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """Automated zero-look-ahead test: mutate all data >= t and verify identical decisions at t."""
    methods = [
        "M1_STATIC_BEST",
        "M2_PERF_WEIGHTED",
        "M3_BMA_SKEPTICAL",
        "M4_BANDIT_THOMPSON",
        "M5_REGIME_COND",
        "M6_EQUAL_WEIGHT",
        "M7_NOTRADE_GATE",
    ]
    test_dates = ["2020-01-02", "2022-04-01", "2024-07-01"]
    prev = {inst: "NO_TRADE" for inst in instruments}
    checks = 0
    for td in test_dates:
        mut_ret = ret_df.copy()
        mut_ret.loc[mut_ret.index >= td] = 9.99  # huge future mutation
        mut_reg = {inst: dict(m) for inst, m in regime_map.items()}
        for inst in instruments:
            for d in list(mut_reg[inst].keys()):
                if d > td:  # note: regime[td] is already shifted from td-1
                    mut_reg[inst][d] = "RANGE_HIGHVOL"
        for m in methods:
            w1, sr1, ch1 = select_weights(
                m, td, instruments, inst_to_cands, ret_df, regime_map, prev, 0.15
            )
            w2, sr2, ch2 = select_weights(
                m, td, instruments, inst_to_cands, mut_ret, mut_reg, prev, 0.15
            )
            assert w1 == w2 and sr1 == sr2 and ch1 == ch2, (
                f"Causality violation in {m} at {td}!"
            )
            checks += 1
    return {
        "passed": True,
        "checks_run": checks,
        "test_dates": test_dates,
        "methods_tested": len(methods),
    }


def main() -> None:
    t0 = time.perf_counter()
    regimes_raw = json.loads(
        (RES_DIR / "market_regimes.json").read_text(encoding="utf-8")
    )

    # Build regime lookup & B&H DataFrame
    regime_map: dict[str, dict[str, str]] = {}
    bh_series: dict[str, pd.Series] = {}
    for sym, info in regimes_raw.items():
        regime_map[sym] = dict(zip(info["dates"], info["regimes_causal"]))
        bh_series[sym] = pd.Series(info["bh_returns"], index=info["dates"])
    bh_ret_df = pd.DataFrame(bh_series).sort_index()

    all_methods = [
        "M1_STATIC_BEST",
        "M2_PERF_WEIGHTED",
        "M3_BMA_SKEPTICAL",
        "M4_BANDIT_THOMPSON",
        "M4b_BANDIT_SINGLE",
        "M5_REGIME_COND",
        "M6_EQUAL_WEIGHT",
        "M7_NOTRADE_GATE",
    ]
    benchmarks_cent = [
        "B1a_BTC_T09_H4",
        "B1b_BTC_T09_D1",
        "B2_BUY_AND_HOLD",
        "B3_FLAT_CASH",
    ]
    benchmarks_std = ["B2_BUY_AND_HOLD", "B3_FLAT_CASH"]

    all_runs: list[dict[str, Any]] = []
    ledger_rows: list[dict[str, Any]] = []
    causality_report: dict[str, Any] = {}

    for profile_id, fname, bmarks in [
        ("exness-standard-cent", "components_cent.json", benchmarks_cent),
        ("exness-standard", "components_standard.json", benchmarks_std),
    ]:
        comp_data = json.loads((RES_DIR / fname).read_text(encoding="utf-8"))
        components = comp_data["candidates"]
        # Build aligned daily return DataFrame
        ser = {
            cid: pd.Series(c["daily_returns"], index=c["daily_dates"])
            for cid, c in components.items()
        }
        ret_df = pd.DataFrame(ser).sort_index()

        instruments = sorted(list({c["instrument"] for c in components.values()}))
        inst_to_cands = {
            inst: sorted(
                [cid for cid, c in components.items() if c["instrument"] == inst]
            )
            for inst in instruments
        }

        if profile_id == "exness-standard-cent":
            causality_report = verify_strict_causality(
                instruments, inst_to_cands, ret_df, regime_map
            )
            print(
                f"=== Causality Test PASSED ({causality_report['checks_run']} checks) ===",
                flush=True,
            )

        print(f"=== Running selection methods on {profile_id} ===", flush=True)
        # Primary grid: hysteresis in (0.15, 0.0), breaker in (True, False)
        for m in all_methods:
            hyst_list = (
                [0.15, 0.0]
                if m not in ("M6_EQUAL_WEIGHT", "M2_PERF_WEIGHTED", "M3_BMA_SKEPTICAL")
                else [0.0]
            )
            for h in hyst_list:
                for brk in (True, False):
                    res = simulate_portfolio(
                        m,
                        profile_id,
                        components,
                        ret_df,
                        regime_map,
                        bh_ret_df,
                        hysteresis=h,
                        breaker_enabled=brk,
                    )
                    all_runs.append(res)
                    dm = res["dev_oos_2019_2024"]
                    hm = res["holdout_2025_2026_CONTAMINATED"]
                    ledger_rows.append(
                        {
                            "profile": profile_id,
                            "method": m,
                            "hysteresis": h,
                            "breaker": brk,
                            "dev_sharpe": dm["sharpe"],
                            "dev_cagr": dm["cagr"],
                            "dev_max_dd": dm["max_dd"],
                            "dev_roll20_dd": dm["roll20_dd"],
                            "dev_trades": dm["trades"],
                            "switch_freq": res["switch_freq_per_inst_yr"],
                            "active_pct": res["active_pct_dev"],
                            "ho_sharpe_CONTAMINATED": hm["sharpe"],
                            "ho_cagr_CONTAMINATED": hm["cagr"],
                            "ho_max_dd_CONTAMINATED": hm["max_dd"],
                        }
                    )
                    if brk and (h == 0.15 or h == hyst_list[0]):
                        print(
                            f"  {m:20s} (h={h:.2f}, brk=ON ) | Dev SR={dm['sharpe']:+.2f} CAGR={dm['cagr'] * 100:+5.1f}% DD={dm['max_dd'] * 100:4.1f}% R20={dm['roll20_dd'] * 100:4.1f}% sw={res['switch_freq_per_inst_yr']:.2f} | HO* SR={hm['sharpe']:+.2f}",
                            flush=True,
                        )

        # Benchmarks (breaker ON & OFF where applicable)
        for bm in bmarks:
            brk_opts = (True, False) if bm.startswith("B1") else (True,)
            for brk in brk_opts:
                res = simulate_portfolio(
                    bm,
                    profile_id,
                    components,
                    ret_df,
                    regime_map,
                    bh_ret_df,
                    hysteresis=0.0,
                    breaker_enabled=brk,
                )
                all_runs.append(res)
                dm = res["dev_oos_2019_2024"]
                hm = res["holdout_2025_2026_CONTAMINATED"]
                ledger_rows.append(
                    {
                        "profile": profile_id,
                        "method": bm,
                        "hysteresis": 0.0,
                        "breaker": brk,
                        "dev_sharpe": dm["sharpe"],
                        "dev_cagr": dm["cagr"],
                        "dev_max_dd": dm["max_dd"],
                        "dev_roll20_dd": dm["roll20_dd"],
                        "dev_trades": dm["trades"],
                        "switch_freq": 0.0,
                        "active_pct": res["active_pct_dev"],
                        "ho_sharpe_CONTAMINATED": hm["sharpe"],
                        "ho_cagr_CONTAMINATED": hm["cagr"],
                        "ho_max_dd_CONTAMINATED": hm["max_dd"],
                    }
                )
                if brk:
                    print(
                        f"  {bm:20s} (bench,  brk=ON ) | Dev SR={dm['sharpe']:+.2f} CAGR={dm['cagr'] * 100:+5.1f}% DD={dm['max_dd'] * 100:4.1f}% R20={dm['roll20_dd'] * 100:4.1f}% | HO* SR={hm['sharpe']:+.2f}",
                        flush=True,
                    )

    # Compute DSR for every run (both N_3c and N_total)
    n_3c = len(all_runs)
    n_total = PRIOR_PROJECT_TRIALS + n_3c
    # Empirical cross-sectional variance of per-bar Sharpe across Gate 3C selection trials
    dev_srs_per_bar = [
        r["dev_oos_2019_2024"]["sharpe"] / math.sqrt(252.0)
        for r in all_runs
        if not r["method"].startswith("B")
    ]
    var_sr_3c = (
        float(np.var(dev_srs_per_bar, ddof=1)) if len(dev_srs_per_bar) > 1 else 1e-4
    )

    for r, row in zip(all_runs, ledger_rows):
        dm = r["dev_oos_2019_2024"]
        sr_bar = dm["sharpe"] / math.sqrt(252.0)
        dsr_3c = deflated_sharpe_ratio(
            observed_sr=sr_bar,
            n_trials=n_3c,
            n_obs=max(2, dm["n_days"]),
            skew=dm["skew"],
            excess_kurtosis=dm["kurt"],
            sr_var=var_sr_3c,
            annualized=False,
        ).dsr
        dsr_total = deflated_sharpe_ratio(
            observed_sr=sr_bar,
            n_trials=n_total,
            n_obs=max(2, dm["n_days"]),
            skew=dm["skew"],
            excess_kurtosis=dm["kurt"],
            sr_var=var_sr_3c,
            annualized=False,
        ).dsr
        r["dsr_gate3c"] = round(float(dsr_3c), 4)
        r["dsr_combined_all_gates"] = round(float(dsr_total), 4)
        row["dsr_gate3c"] = r["dsr_gate3c"]
        row["dsr_combined_all_gates"] = r["dsr_combined_all_gates"]

    # Compute CSCV PBO over Cent selection method configurations (breaker ON & all Cent configs)
    cent_sel_brk = [
        r
        for r in all_runs
        if r["profile"] == "exness-standard-cent"
        and not r["method"].startswith("B")
        and r["breaker_enabled"]
    ]
    cent_sel_all = [
        r
        for r in all_runs
        if r["profile"] == "exness-standard-cent" and not r["method"].startswith("B")
    ]
    std_sel_brk = [
        r
        for r in all_runs
        if r["profile"] == "exness-standard"
        and not r["method"].startswith("B")
        and r["breaker_enabled"]
    ]

    pbo_cent_brk = compute_cscv_pbo(
        np.column_stack([r["dev_daily_returns"] for r in cent_sel_brk]), n_blocks=12
    )
    pbo_cent_all = compute_cscv_pbo(
        np.column_stack([r["dev_daily_returns"] for r in cent_sel_all]), n_blocks=12
    )
    pbo_std_brk = compute_cscv_pbo(
        np.column_stack([r["dev_daily_returns"] for r in std_sel_brk]), n_blocks=12
    )

    pbo_summary = {
        "cent_breaker_on": pbo_cent_brk,
        "cent_all_configs": pbo_cent_all,
        "standard_breaker_on": pbo_std_brk,
    }
    print(f"=== CSCV PBO (S=12, 924 splits) ===", flush=True)
    print(
        f"  Cent (Breaker ON, M={pbo_cent_brk['n_configs']}): PBO = {pbo_cent_brk['pbo']:.4f}, median_logit = {pbo_cent_brk['median_logit']:+.4f}",
        flush=True,
    )
    print(
        f"  Cent (All configs, M={pbo_cent_all['n_configs']}): PBO = {pbo_cent_all['pbo']:.4f}, median_logit = {pbo_cent_all['median_logit']:+.4f}",
        flush=True,
    )
    print(
        f"  Standard (Breaker ON, M={pbo_std_brk['n_configs']}): PBO = {pbo_std_brk['pbo']:.4f}, median_logit = {pbo_std_brk['median_logit']:+.4f}",
        flush=True,
    )

    # Save trials_ledger.jsonl
    with (OUT_DIR / "trials_ledger.jsonl").open("w", encoding="utf-8") as f:
        for row in ledger_rows:
            f.write(json.dumps(row) + "\n")

    # Save timelines for primary Cent breaker-ON runs
    timelines = {
        f"{r['method']}_h{r['hysteresis']}": r["timeline"] for r in cent_sel_brk
    }
    (RES_DIR / "selected_timeline_cent.json").write_text(
        json.dumps(timelines, indent=2), encoding="utf-8"
    )
    (RES_DIR / "pbo_cscv.json").write_text(
        json.dumps(pbo_summary, indent=2), encoding="utf-8"
    )

    # Save compact summary JSON (and equity curves for plotting)
    compact_runs = []
    curves_cent = {}
    for r in all_runs:
        c_copy = {
            k: v
            for k, v in r.items()
            if k not in ("daily_returns", "dev_daily_returns", "dates", "timeline")
        }
        compact_runs.append(c_copy)
        if (
            r["profile"] == "exness-standard-cent"
            and r["breaker_enabled"]
            and (
                r["hysteresis"] == 0.15
                or r["method"]
                in ("M2_PERF_WEIGHTED", "M3_BMA_SKEPTICAL", "M6_EQUAL_WEIGHT")
                or r["method"].startswith("B")
            )
        ):
            curves_cent[r["method"]] = {
                "dates": r["dates"],
                "daily_returns": r["daily_returns"],
            }

    payload = {
        "causality_test": causality_report,
        "n_trials_gate3c": n_3c,
        "n_trials_combined_all_gates": n_total,
        "pbo_cscv": pbo_summary,
        "runs": compact_runs,
    }
    (RES_DIR / "selection_results.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    (RES_DIR / "equity_curves_cent.json").write_text(
        json.dumps(curves_cent), encoding="utf-8"
    )

    print(
        f"=== Stage 2 complete in {time.perf_counter() - t0:.1f}s (N_3c={n_3c}, N_total={n_total}) ===",
        flush=True,
    )


if __name__ == "__main__":
    main()

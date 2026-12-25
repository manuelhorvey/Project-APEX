"""Shared OOS stitching, benchmark alignment, and statistical validation utilities."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd
from apexbt import (
    BacktestConfig,
    BacktestEngine,
    BrokerProfile,
    BuyAndHoldStrategy,
    FlatCashStrategy,
    Strategy,
    T01TSMOMStrategy,
    T03HistoricalMeanStrategy,
    bootstrap_sharpe_ci,
    deflated_sharpe_ratio,
    equity_returns,
    hansens_spa_test,
    monte_carlo_trade_resampling,
    whites_reality_check,
)
from apexbt.validation import WalkForwardReport
from common import BARS_PER_YEAR


def stitch_wf_oos(
    wf: WalkForwardReport, initial_equity: float = 500.0, bars_per_year: float = 252.0
) -> dict[str, Any]:
    """Concatenate OOS fold equity returns, trades, and skipped orders across all walk-forward folds."""
    all_trades = []
    all_skipped = []
    oos_rets_list: list[np.ndarray] = []
    oos_ts_list: list[Any] = []
    fold_summaries: list[dict[str, Any]] = []

    comp_eq = initial_equity
    peak_eq = initial_equity
    max_dd = 0.0

    for f in wf.folds:
        res = f.oos_result
        all_trades.extend(res.trades)
        all_skipped.extend(res.skipped)
        rets = equity_returns(res.equity_curve)
        oos_rets_list.append(rets)
        if len(res.equity_curve) > 1:
            oos_ts_list.extend([pt.ts for pt in res.equity_curve[1:]])
        for r in rets:
            comp_eq *= 1.0 + float(r)
            if comp_eq > peak_eq:
                peak_eq = comp_eq
            dd = (peak_eq - comp_eq) / peak_eq if peak_eq > 0 else 0.0
            if dd > max_dd:
                max_dd = dd
        fold_summaries.append(
            {
                "fold": f.fold_idx,
                "oos_start": f.oos_start[:10],
                "oos_end": f.oos_end[:10],
                "selected_params": f.selected_params,
                "is_metric": round(float(f.is_metric), 4),
                "oos_sharpe": round(float(res.metrics.get("sharpe", 0.0)), 4),
                "oos_ret": round(float(res.metrics.get("total_return", 0.0)), 4),
                "oos_trades": int(res.metrics.get("trade_count", 0)),
            }
        )

    oos_rets = (
        np.concatenate(oos_rets_list)
        if oos_rets_list
        else np.array([], dtype=np.float64)
    )
    n_obs = len(oos_rets)
    if n_obs > 1:
        mean_r = float(np.mean(oos_rets))
        std_r = float(np.std(oos_rets, ddof=1))
        sharpe_bar = mean_r / std_r if std_r > 1e-12 else 0.0
        sharpe_ann = sharpe_bar * math.sqrt(bars_per_year)
        downside = oos_rets[oos_rets < 0.0]
        down_std = float(np.sqrt(np.mean(downside**2))) if len(downside) > 0 else 0.0
        sortino_ann = (
            (mean_r / down_std) * math.sqrt(bars_per_year) if down_std > 1e-12 else 0.0
        )
        years = n_obs / bars_per_year
        total_ret = (comp_eq / initial_equity) - 1.0
        cagr = (
            ((1.0 + total_ret) ** (1.0 / years) - 1.0)
            if (years > 0 and total_ret > -1.0)
            else -1.0
        )
        calmar = cagr / max_dd if max_dd > 1e-9 else 0.0
        centered = oos_rets - mean_r
        skew = float(np.mean(centered**3) / (std_r**3)) if std_r > 1e-12 else 0.0
        ex_kurt = (
            float(np.mean(centered**4) / (std_r**4) - 3.0) if std_r > 1e-12 else 0.0
        )
    else:
        sharpe_bar = sharpe_ann = sortino_ann = total_ret = cagr = calmar = skew = (
            ex_kurt
        ) = 0.0

    # Trade-level stats
    n_trades = len(all_trades)
    wins = [t.net_pnl_usd for t in all_trades if t.net_pnl_usd > 0]
    losses = [t.net_pnl_usd for t in all_trades if t.net_pnl_usd <= 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    pf = (
        (gross_profit / gross_loss)
        if gross_loss > 1e-9
        else (float("inf") if gross_profit > 0 else 0.0)
    )
    win_rate = len(wins) / n_trades if n_trades > 0 else 0.0
    expectancy = (
        sum(t.net_pnl_usd for t in all_trades) / n_trades if n_trades > 0 else 0.0
    )
    total_gross = sum(t.gross_pnl_usd for t in all_trades)
    total_cost = sum(t.spread_slippage_cost_usd + t.commission_usd for t in all_trades)
    total_swap = sum(t.swap_usd for t in all_trades)
    total_net = sum(t.net_pnl_usd for t in all_trades)

    # Exposure and turnover averaged across folds
    exposures = [float(f.oos_result.metrics.get("exposure_pct", 0.0)) for f in wf.folds]
    turnovers = [
        float(f.oos_result.metrics.get("turnover_lots", 0.0)) for f in wf.folds
    ]

    skip_counts: dict[str, int] = {}
    for sk in all_skipped:
        k = str(sk.reason.value)
        skip_counts[k] = skip_counts.get(k, 0) + 1

    # Monte Carlo and bootstrap Sharpe CI
    mc = monte_carlo_trade_resampling(
        all_trades, initial_equity=initial_equity, n_iter=1000, seed=42
    )
    bci = bootstrap_sharpe_ci(
        oos_rets, bars_per_year=bars_per_year, n_boot=1000, avg_block_len=10.0, seed=42
    )

    return {
        "n_folds": len(wf.folds),
        "n_is_trials": wf.n_is_trials,
        "holdout_locked_from": wf.holdout_locked_from,
        "holdout_bars_excluded": wf.holdout_bars_excluded,
        "n_oos_obs": n_obs,
        "oos_metrics": {
            "total_return": round(total_ret, 6),
            "cagr": round(cagr, 6),
            "sharpe": round(sharpe_ann, 4),
            "sharpe_per_bar": round(sharpe_bar, 6),
            "sortino": round(sortino_ann, 4),
            "calmar": round(calmar, 4),
            "max_drawdown": round(max_dd, 6),
            "profit_factor": round(pf, 4) if math.isfinite(pf) else 999.0,
            "expectancy_usd": round(expectancy, 4),
            "win_rate": round(win_rate, 4),
            "trade_count": n_trades,
            "turnover_lots": round(sum(turnovers), 4),
            "exposure_pct": round(float(np.mean(exposures)) if exposures else 0.0, 4),
            "gross_pnl_usd": round(total_gross, 4),
            "cost_usd": round(total_cost, 4),
            "swap_usd": round(total_swap, 4),
            "net_pnl_usd": round(total_net, 4),
            "skewness": round(skew, 4),
            "excess_kurtosis": round(ex_kurt, 4),
        },
        "skip_counts": skip_counts,
        "total_skipped": len(all_skipped),
        "monte_carlo": {
            "dd_p5": round(mc.max_dd_p5, 4),
            "dd_p50": round(mc.max_dd_p50, 4),
            "dd_p95": round(mc.max_dd_p95, 4),
            "final_eq_p5": round(mc.final_equity_p5, 2),
            "final_eq_p50": round(mc.final_equity_p50, 2),
            "final_eq_p95": round(mc.final_equity_p95, 2),
            "prob_loss": round(mc.prob_loss, 4),
        },
        "bootstrap_sharpe_ci": {
            "point": round(bci.point_estimate, 4),
            "ci_low": round(bci.ci_low, 4),
            "ci_high": round(bci.ci_high, 4),
        },
        "folds": fold_summaries,
        "_oos_rets": oos_rets,
        "_oos_ts": oos_ts_list,
    }


def eval_benchmarks_on_wf_folds(
    wf: WalkForwardReport,
    data: dict[str, pd.DataFrame],
    profile: BrokerProfile,
    bt_config: BacktestConfig,
    timeframe: str,
) -> dict[str, dict[str, Any]]:
    """Run T03, T01, BuyAndHold, FlatCash on the exact same OOS windows as wf.folds."""
    if timeframe == "D1":
        t01_lb, t01_reb, t03_min, t03_reb = 60, 21, 120, 21
    elif timeframe == "H4":
        t01_lb, t01_reb, t03_min, t03_reb = 120, 30, 250, 30
    elif timeframe == "H1":
        t01_lb, t01_reb, t03_min, t03_reb = 240, 24, 500, 24
    else:  # M15
        t01_lb, t01_reb, t03_min, t03_reb = 384, 96, 800, 96

    bench_factories: dict[str, Callable[[], Strategy]] = {
        "T03_HISTORICAL_MEAN": lambda: T03HistoricalMeanStrategy(
            min_history_bars=t03_min, rebalance_every_bars=t03_reb
        ),
        "T01_TSMOM": lambda: T01TSMOMStrategy(
            lookback_bars=t01_lb, rebalance_every_bars=t01_reb
        ),
        "BUY_AND_HOLD": lambda: BuyAndHoldStrategy(),
        "FLAT_CASH": lambda: FlatCashStrategy(),
    }

    # Pre-index timestamps per fold
    engine = BacktestEngine(profile, bt_config)
    results: dict[str, dict[str, Any]] = {}

    for bname, factory in bench_factories.items():
        rets_list: list[np.ndarray] = []
        n_trades = 0
        for f in wf.folds:
            # Slice data to exact fold OOS window (with warmup prefix for T01/T03 where needed)
            oos_start = pd.Timestamp(f.oos_start)
            oos_end = pd.Timestamp(f.oos_end)
            fold_data: dict[str, pd.DataFrame] = {}
            for sym, df in data.items():
                sub = df[(df["ts"] >= oos_start) & (df["ts"] <= oos_end)].reset_index(
                    drop=True
                )
                if len(sub) > 0:
                    fold_data[sym] = sub
            if not fold_data:
                continue
            res = engine.run(fold_data, factory())
            rets_list.append(equity_returns(res.equity_curve))
            n_trades += int(res.metrics.get("trade_count", 0))

        brets = (
            np.concatenate(rets_list) if rets_list else np.array([], dtype=np.float64)
        )
        bpy = BARS_PER_YEAR[timeframe]
        if len(brets) > 1:
            mr = float(np.mean(brets))
            sr = float(np.std(brets, ddof=1))
            sh = (mr / sr) * math.sqrt(bpy) if sr > 1e-12 else 0.0
            tot = float(np.prod(1.0 + brets) - 1.0)
        else:
            sh = 0.0
            tot = 0.0
        results[bname] = {
            "sharpe": round(sh, 4),
            "total_return": round(tot, 6),
            "trade_count": n_trades,
            "_rets": brets,
        }
    return results


def compute_stat_tests(
    strat_oos_rets: np.ndarray,
    bench_results: dict[str, dict[str, Any]],
    oos_metrics: dict[str, Any],
    n_trials_total: int,
    bars_per_year: float,
) -> dict[str, Any]:
    """Compute DSR, White's Reality Check, and Hansen's SPA vs each benchmark."""
    n_obs = len(strat_oos_rets)
    dsr_res = deflated_sharpe_ratio(
        observed_sr=float(oos_metrics["sharpe_per_bar"]),
        n_trials=max(1, n_trials_total),
        n_obs=max(2, n_obs),
        skew=float(oos_metrics.get("skewness", 0.0)),
        excess_kurtosis=float(oos_metrics.get("excess_kurtosis", 0.0)),
        annualized=False,
        bars_per_year=bars_per_year,
    )

    vs_bench: dict[str, Any] = {}
    for bname, binfo in bench_results.items():
        brets = binfo["_rets"]
        m = min(len(strat_oos_rets), len(brets))
        if m < 10:
            vs_bench[bname] = {"rc_p": 1.0, "spa_p_consistent": 1.0}
            continue
        s_mat = strat_oos_rets[:m].reshape(-1, 1)
        b_vec = brets[:m]
        rc = whites_reality_check(s_mat, b_vec, n_boot=500, avg_block_len=10.0, seed=42)
        spa = hansens_spa_test(s_mat, b_vec, n_boot=500, avg_block_len=10.0, seed=42)
        vs_bench[bname] = {
            "bench_sharpe": binfo["sharpe"],
            "bench_return": binfo["total_return"],
            "rc_p": round(rc.p_value, 4),
            "spa_p_lower": round(spa.p_lower, 4),
            "spa_p_consistent": round(spa.p_consistent, 4),
            "spa_p_upper": round(spa.p_upper, 4),
        }

    return {
        "dsr": {
            "dsr": round(dsr_res.dsr, 4),
            "observed_sr_bar": round(dsr_res.observed_sr, 6),
            "expected_max_sr_bar": round(dsr_res.expected_max_sr, 6),
            "n_trials": dsr_res.n_trials,
            "n_obs": dsr_res.n_obs,
        },
        "vs_benchmarks": vs_bench,
    }


def most_common_params(wf: WalkForwardReport) -> dict[str, Any]:
    """Return modal (most frequently selected IS) parameter dict across walk-forward folds."""
    counts: dict[str, tuple[int, dict[str, Any]]] = {}
    for f in wf.folds:
        key = str(sorted(f.selected_params.items()))
        cnt, p = counts.get(key, (0, f.selected_params))
        counts[key] = (cnt + 1, p)
    if not counts:
        return {}
    return max(counts.values(), key=lambda x: x[0])[1]

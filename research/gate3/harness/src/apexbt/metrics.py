"""Performance, risk, and execution metrics for Project APEX Gate 3."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any

import numpy as np
from scipy import stats

from apexbt.types import EquityPoint, SkippedOrder, Trade


def equity_returns(equity_curve: list[EquityPoint]) -> np.ndarray:
    """Compute simple bar-to-bar equity returns."""
    if len(equity_curve) < 2:
        return np.array([], dtype=np.float64)
    eq = np.array([p.equity_usd for p in equity_curve], dtype=np.float64)
    prev = eq[:-1]
    valid = prev > 0.0
    rets = np.zeros(len(prev), dtype=np.float64)
    rets[valid] = (eq[1:][valid] - prev[valid]) / prev[valid]
    return rets


def compute_metrics(
    equity_curve: list[EquityPoint],
    trades: list[Trade],
    skipped: list[SkippedOrder],
    initial_equity: float,
    bars_per_year: float = 252.0,
) -> dict[str, Any]:
    """Compute comprehensive backtest metrics required by Gate 3 validation."""
    n_bars = len(equity_curve)
    if n_bars == 0 or initial_equity <= 0.0:
        return _empty_metrics(skipped)

    eq = np.array([p.equity_usd for p in equity_curve], dtype=np.float64)
    final_equity = float(eq[-1])
    total_return = (final_equity - initial_equity) / initial_equity

    years = max(n_bars / bars_per_year, 1.0 / bars_per_year)
    cagr = (final_equity / initial_equity) ** (1.0 / years) - 1.0 if final_equity > 0 else -1.0

    rets = equity_returns(equity_curve)
    if len(rets) >= 2:
        ret_std = float(np.std(rets, ddof=1))
        ann_vol = ret_std * math.sqrt(bars_per_year)
        mean_ret = float(np.mean(rets))
        sharpe = (mean_ret / ret_std) * math.sqrt(bars_per_year) if ret_std > 1e-12 else 0.0
        downside = rets[rets < 0.0]
        down_std = float(np.sqrt(np.mean(downside**2))) if len(downside) > 0 else 0.0
        sortino = (mean_ret / down_std) * math.sqrt(bars_per_year) if down_std > 1e-12 else 0.0
        skew = float(stats.skew(rets, bias=False)) if ret_std > 1e-12 and len(rets) >= 3 else 0.0
        kurt = (
            float(stats.kurtosis(rets, fisher=True, bias=False))
            if ret_std > 1e-12 and len(rets) >= 4
            else 0.0
        )
    else:
        ann_vol = sharpe = sortino = skew = kurt = 0.0

    running_max = np.maximum.accumulate(eq)
    dd_series = np.where(running_max > 0.0, (running_max - eq) / running_max, 0.0)
    max_dd = float(np.max(dd_series)) if len(dd_series) > 0 else 0.0
    calmar = cagr / max_dd if max_dd > 1e-12 else 0.0
    recovery_factor = total_return / max_dd if max_dd > 1e-12 else 0.0

    # Exposure and daily halt count
    exposure = float(np.mean([1.0 if p.open_positions > 0 else 0.0 for p in equity_curve]))
    halt_bars = int(sum(1 for p in equity_curve if p.halted))

    # Trade statistics
    n_trades = len(trades)
    if n_trades > 0:
        pnls = np.array([t.net_pnl_usd for t in trades], dtype=np.float64)
        wins = pnls[pnls > 0.0]
        losses = pnls[pnls < 0.0]
        win_rate = float(len(wins) / n_trades)
        avg_win = float(np.mean(wins)) if len(wins) > 0 else 0.0
        avg_loss = float(np.mean(losses)) if len(losses) > 0 else 0.0
        gross_profit = float(np.sum(wins)) if len(wins) > 0 else 0.0
        gross_loss = float(abs(np.sum(losses))) if len(losses) > 0 else 0.0
        profit_factor = (
            gross_profit / gross_loss
            if gross_loss > 1e-12
            else (float("inf") if gross_profit > 0.0 else 0.0)
        )
        expectancy = float(np.mean(pnls))
        total_costs_usd = float(sum(t.spread_slippage_cost_usd + t.commission_usd for t in trades))
        total_swap_usd = float(sum(t.swap_usd for t in trades))
        turnover_trades_per_year = n_trades / years
    else:
        win_rate = avg_win = avg_loss = profit_factor = expectancy = 0.0
        total_costs_usd = total_swap_usd = turnover_trades_per_year = 0.0

    skip_counts = dict(Counter(s.reason.value for s in skipped))

    return {
        "n_bars": n_bars,
        "initial_equity_usd": initial_equity,
        "final_equity_usd": final_equity,
        "total_return": total_return,
        "cagr": cagr,
        "annual_vol": ann_vol,
        "sharpe": sharpe,
        "sortino": sortino,
        "calmar": calmar,
        "max_drawdown": max_dd,
        "recovery_factor": recovery_factor,
        "profit_factor": profit_factor,
        "expectancy_usd": expectancy,
        "win_rate": win_rate,
        "avg_win_usd": avg_win,
        "avg_loss_usd": avg_loss,
        "turnover_trades_per_year": turnover_trades_per_year,
        "exposure": exposure,
        "skewness": skew,
        "excess_kurtosis": kurt,
        "trade_count": n_trades,
        "total_costs_usd": total_costs_usd,
        "total_swap_usd": total_swap_usd,
        "halt_bars": halt_bars,
        "skipped_total": len(skipped),
        "skipped_by_reason": skip_counts,
    }


def _empty_metrics(skipped: list[SkippedOrder]) -> dict[str, Any]:
    return {
        "n_bars": 0,
        "initial_equity_usd": 0.0,
        "final_equity_usd": 0.0,
        "total_return": 0.0,
        "cagr": 0.0,
        "annual_vol": 0.0,
        "sharpe": 0.0,
        "sortino": 0.0,
        "calmar": 0.0,
        "max_drawdown": 0.0,
        "recovery_factor": 0.0,
        "profit_factor": 0.0,
        "expectancy_usd": 0.0,
        "win_rate": 0.0,
        "avg_win_usd": 0.0,
        "avg_loss_usd": 0.0,
        "turnover_trades_per_year": 0.0,
        "exposure": 0.0,
        "skewness": 0.0,
        "excess_kurtosis": 0.0,
        "trade_count": 0,
        "total_costs_usd": 0.0,
        "total_swap_usd": 0.0,
        "halt_bars": 0,
        "skipped_total": len(skipped),
        "skipped_by_reason": dict(Counter(s.reason.value for s in skipped)),
    }

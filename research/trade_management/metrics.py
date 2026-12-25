"""Per-run, walk-forward, and multiple-testing metrics."""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from research.trade_management.config import (
    INITIAL_EQUITY,
    MIN_GATE_TRADES,
    RISK_FRACTION,
)

EULER_MASCHERONI = 0.5772156649015329
DSR_PASS_BAR = 0.95
FAMILYWISE_ALPHA = 0.05


def empty_metrics() -> dict[str, Any]:
    """Return a zeroed metric block."""
    return {
        "trade_count": 0,
        "net_return_pct": 0.0,
        "gross_r_total": 0.0,
        "net_r_total": 0.0,
        "expectancy_r": 0.0,
        "win_rate": 0.0,
        "profit_factor": 0.0,
        "sharpe_ratio": 0.0,
        "sortino_ratio": 0.0,
        "max_drawdown_pct": 0.0,
        "avg_holding_bars": 0.0,
        "total_cost_r": 0.0,
    }


def compute_metrics(trades: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Compute the documented metric set from closed trades."""
    if not trades:
        return empty_metrics()
    net_rs = [float(trade["net_r"]) for trade in trades]
    gross_rs = [float(trade["gross_r"]) for trade in trades]
    cost_rs = [float(trade["cost_r"]) for trade in trades]
    holding = [float(trade["holding_bars"]) for trade in trades]
    wins = [value for value in net_rs if value > 0.0]
    losses = [value for value in net_rs if value < 0.0]
    equity = INITIAL_EQUITY
    peak = equity
    max_dd = 0.0
    returns: list[float] = []
    for net_r in net_rs:
        ret = RISK_FRACTION * net_r
        returns.append(ret)
        equity *= 1.0 + ret
        peak = max(peak, equity)
        if peak > 0:
            max_dd = max(max_dd, (peak - equity) / peak)
    profit_factor = _profit_factor(wins, losses)
    return {
        "trade_count": len(trades),
        "net_return_pct": _round((equity / INITIAL_EQUITY - 1.0) * 100.0),
        "gross_r_total": _round(sum(gross_rs)),
        "net_r_total": _round(sum(net_rs)),
        "expectancy_r": _round(sum(net_rs) / float(len(net_rs))),
        "win_rate": _round(len(wins) / float(len(net_rs))),
        "profit_factor": _round(profit_factor),
        "sharpe_ratio": _round(_sharpe(returns)),
        "sortino_ratio": _round(_sortino(returns)),
        "max_drawdown_pct": _round(max_dd * 100.0),
        "avg_holding_bars": _round(sum(holding) / float(len(holding))),
        "total_cost_r": _round(sum(cost_rs)),
    }


def split_walk_forward(
    trades: Sequence[dict[str, Any]],
    *,
    first_ts: datetime | None,
    last_ts: datetime | None,
    oos_start: datetime,
) -> dict[str, Any]:
    """Split trades into chronological in-sample and out-of-sample blocks."""
    if first_ts is None or last_ts is None:
        method = "empty"
        split_ts = oos_start
    elif last_ts >= oos_start and first_ts < oos_start:
        method = "calendar_2025_oos"
        split_ts = oos_start
    else:
        method = "chronological_80_20"
        span = last_ts - first_ts
        split_ts = first_ts + span * 0.8
    in_sample = [
        trade for trade in trades if _parse_ts(str(trade["entry_ts"])) < split_ts
    ]
    out_sample = [
        trade for trade in trades if _parse_ts(str(trade["entry_ts"])) >= split_ts
    ]
    return {
        "method": method,
        "split_ts": split_ts.isoformat(),
        "oos_start": oos_start.isoformat(),
        "in_sample": compute_metrics(in_sample),
        "out_of_sample": compute_metrics(out_sample),
    }


def deflated_sharpe_ratio(
    observed_sr: float,
    *,
    n_trials: int,
    n_obs: int,
    skew: float = 0.0,
    excess_kurtosis: float = 0.0,
) -> dict[str, float]:
    """Bailey & Lopez de Prado (2014) deflated Sharpe ratio."""
    if n_obs < 3:
        return {
            "dsr": 0.0,
            "expected_max_sr": 0.0,
            "observed_sr": observed_sr,
            "n_trials": float(max(1, n_trials)),
            "n_obs": float(n_obs),
        }
    sr_var = 1.0 / max(1, n_obs - 1)
    sr_star = _expected_max_sharpe(max(1, n_trials), sr_var)
    raw_kurt = 3.0 + excess_kurtosis
    denom_inner = 1.0 - skew * observed_sr + ((raw_kurt - 1.0) / 4.0) * (observed_sr**2)
    if denom_inner <= 1e-12:
        denom_inner = 1e-12
    z = (observed_sr - sr_star) * math.sqrt(n_obs - 1) / math.sqrt(denom_inner)
    return {
        "dsr": _round(_norm_cdf(z)),
        "expected_max_sr": _round(sr_star),
        "observed_sr": _round(observed_sr),
        "n_trials": float(max(1, n_trials)),
        "n_obs": float(n_obs),
    }


def mean_pvalue(values: Sequence[float]) -> float:
    """Two-sided normal-approximation p-value for a zero-mean test."""
    n = len(values)
    if n < 3:
        return 1.0
    mean = sum(values) / float(n)
    var = sum((value - mean) ** 2 for value in values) / float(n - 1)
    if var <= 1e-18:
        return 0.0 if mean != 0.0 else 1.0
    z = mean / math.sqrt(var / float(n))
    return _round(2.0 * (1.0 - _norm_cdf(abs(z))))


def bonferroni_reject(p_value: float, n_tests: int) -> bool:
    """Return True when `p_value` survives Bonferroni correction."""
    if n_tests <= 0:
        return False
    return p_value <= (FAMILYWISE_ALPHA / float(n_tests))


def benjamini_hochberg(
    p_values: Sequence[tuple[str, float]],
    *,
    alpha: float = FAMILYWISE_ALPHA,
) -> dict[str, bool]:
    """Return BH discoveries keyed by test id."""
    ranked = sorted(p_values, key=lambda item: item[1])
    m = len(ranked)
    cutoff_rank = 0
    for rank, (_key, p_value) in enumerate(ranked, start=1):
        if p_value <= (alpha * rank / float(m)):
            cutoff_rank = rank
    discovered = {key: False for key, _p in ranked}
    for rank, (key, _p) in enumerate(ranked, start=1):
        if rank <= cutoff_rank:
            discovered[key] = True
    return discovered


def evaluate_gate(
    *,
    variant_id: str,
    oos_metrics: dict[str, Any],
    baseline_oos: dict[str, Any] | None,
    dsr: dict[str, float],
    p_value: float,
    n_tests: int,
    bh_discovery: bool,
) -> str:
    """Return PASS, FAIL, INSUFFICIENT_TRADES, or BASELINE."""
    if variant_id == "baseline_off":
        return "BASELINE"
    oos_trades = int(oos_metrics.get("trade_count") or 0)
    if oos_trades < MIN_GATE_TRADES:
        return "INSUFFICIENT_TRADES"
    if baseline_oos is None:
        return "FAIL"
    better_return = float(oos_metrics["net_r_total"]) > float(
        baseline_oos["net_r_total"]
    )
    better_sharpe = float(oos_metrics["sharpe_ratio"]) > float(
        baseline_oos["sharpe_ratio"]
    )
    dsr_ok = float(dsr["dsr"]) >= DSR_PASS_BAR
    multi_ok = bonferroni_reject(p_value, n_tests) or bh_discovery
    if better_return and better_sharpe and dsr_ok and multi_ok:
        return "PASS"
    return "FAIL"


def _profit_factor(wins: Sequence[float], losses: Sequence[float]) -> float:
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))
    if gross_loss <= 1e-18:
        return 0.0 if gross_win <= 1e-18 else 999.0
    return gross_win / gross_loss


def _sharpe(returns: Sequence[float]) -> float:
    if len(returns) < 2:
        return 0.0
    mean = sum(returns) / float(len(returns))
    var = sum((value - mean) ** 2 for value in returns) / float(len(returns) - 1)
    if var <= 1e-18:
        return 0.0
    return mean / math.sqrt(var)


def _sortino(returns: Sequence[float]) -> float:
    if len(returns) < 2:
        return 0.0
    mean = sum(returns) / float(len(returns))
    downside = [value for value in returns if value < 0.0]
    if len(downside) < 1:
        return 0.0 if mean <= 0.0 else 999.0
    var = sum(value**2 for value in downside) / float(len(returns))
    if var <= 1e-18:
        return 0.0
    return mean / math.sqrt(var)


def _expected_max_sharpe(n_trials: int, sr_var: float) -> float:
    if n_trials <= 1 or sr_var <= 0.0:
        return 0.0
    z1 = _norm_ppf(1.0 - 1.0 / n_trials)
    z2 = _norm_ppf(1.0 - 1.0 / (n_trials * math.e))
    return math.sqrt(sr_var) * ((1.0 - EULER_MASCHERONI) * z1 + EULER_MASCHERONI * z2)


def _norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    """Acklam inverse-normal approximation, adequate for DSR ranking."""
    if p <= 0.0:
        return -1e9
    if p >= 1.0:
        return 1e9
    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    if p > phigh:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -(
            (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5])
            / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
        )
    q = p - 0.5
    r = q * q
    return (
        (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q
    ) / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)


def _parse_ts(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed


def _round(value: float) -> float:
    return round(float(value), 10)

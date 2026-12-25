"""Deterministic metrics reconstructed from recorded trades. No invented figures."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from visual_analytics.constants import (
    DSR_PASS_BAR,
    HARNESS_INITIAL_EQUITY,
    HARNESS_RISK_FRACTION,
    MIN_GATE_TRADES,
)
from visual_analytics.types import TradeRecord

EULER_MASCHERONI = 0.5772156649015329


def parse_ts(value: str) -> datetime | None:
    """Parse an ISO timestamp; return None when the value is missing or invalid."""
    text = value.strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def trade_date_bounds(trades: Sequence[TradeRecord]) -> tuple[str, str]:
    """Return inclusive min entry and max exit timestamps, or empty strings."""
    stamps: list[str] = []
    for trade in trades:
        if trade.entry_ts:
            stamps.append(trade.entry_ts)
        if trade.exit_ts:
            stamps.append(trade.exit_ts)
    if not stamps:
        return "", ""
    return min(stamps), max(stamps)


def cumulative_net_r(trades: Sequence[TradeRecord]) -> list[tuple[str, float]]:
    """Return (exit_ts, cumulative net R) without smoothing."""
    total = 0.0
    series: list[tuple[str, float]] = []
    for trade in trades:
        total += trade.net_r
        series.append((trade.exit_ts or trade.entry_ts, total))
    return series


def cumulative_gross_r(trades: Sequence[TradeRecord]) -> list[tuple[str, float]]:
    """Return (exit_ts, cumulative gross R) without smoothing."""
    total = 0.0
    series: list[tuple[str, float]] = []
    for trade in trades:
        total += trade.gross_r
        series.append((trade.exit_ts or trade.entry_ts, total))
    return series


def equity_curve(
    trades: Sequence[TradeRecord],
    *,
    initial_equity: float = HARNESS_INITIAL_EQUITY,
    risk_fraction: float = HARNESS_RISK_FRACTION,
) -> list[tuple[str, float]]:
    """Compound recorded net R at the documented harness risk fraction."""
    equity = initial_equity
    series: list[tuple[str, float]] = [("", equity)]
    for trade in trades:
        equity *= 1.0 + risk_fraction * trade.net_r
        series.append((trade.exit_ts or trade.entry_ts, equity))
    return series


def underwater_curve(
    trades: Sequence[TradeRecord],
    *,
    initial_equity: float = HARNESS_INITIAL_EQUITY,
    risk_fraction: float = HARNESS_RISK_FRACTION,
) -> list[tuple[str, float]]:
    """Return unsmoothed drawdown from peak equity as a negative percentage."""
    peak = initial_equity
    series: list[tuple[str, float]] = []
    equity = initial_equity
    for trade in trades:
        equity *= 1.0 + risk_fraction * trade.net_r
        peak = max(peak, equity)
        dd_pct = 0.0 if peak <= 0.0 else -((peak - equity) / peak) * 100.0
        series.append((trade.exit_ts or trade.entry_ts, dd_pct))
    return series


def max_drawdown_pct(
    trades: Sequence[TradeRecord],
    *,
    initial_equity: float = HARNESS_INITIAL_EQUITY,
    risk_fraction: float = HARNESS_RISK_FRACTION,
) -> float:
    """Return maximum peak-to-trough drawdown in percent."""
    underwater = underwater_curve(
        trades, initial_equity=initial_equity, risk_fraction=risk_fraction
    )
    if not underwater:
        return 0.0
    return abs(min(point[1] for point in underwater))


def compute_trade_metrics(trades: Sequence[TradeRecord]) -> dict[str, float]:
    """Compute the documented metric set from closed trades."""
    if not trades:
        return {
            "trade_count": 0.0,
            "gross_r_total": 0.0,
            "net_r_total": 0.0,
            "expectancy_r": 0.0,
            "win_rate": 0.0,
            "profit_factor": 0.0,
            "sharpe_ratio": 0.0,
            "sortino_ratio": 0.0,
            "max_drawdown_pct": 0.0,
            "total_cost_r": 0.0,
            "net_return_pct": 0.0,
        }
    net_rs = [trade.net_r for trade in trades]
    gross_rs = [trade.gross_r for trade in trades]
    cost_rs = [trade.cost_r for trade in trades]
    wins = [value for value in net_rs if value > 0.0]
    losses = [value for value in net_rs if value < 0.0]
    equity = HARNESS_INITIAL_EQUITY
    returns: list[float] = []
    for net_r in net_rs:
        ret = HARNESS_RISK_FRACTION * net_r
        returns.append(ret)
        equity *= 1.0 + ret
    return {
        "trade_count": float(len(trades)),
        "gross_r_total": _round(sum(gross_rs)),
        "net_r_total": _round(sum(net_rs)),
        "expectancy_r": _round(sum(net_rs) / float(len(net_rs))),
        "win_rate": _round(len(wins) / float(len(net_rs))),
        "profit_factor": _round(_profit_factor(wins, losses)),
        "sharpe_ratio": _round(_sharpe(returns)),
        "sortino_ratio": _round(_sortino(returns)),
        "max_drawdown_pct": _round(max_drawdown_pct(trades)),
        "total_cost_r": _round(sum(cost_rs)),
        "net_return_pct": _round((equity / HARNESS_INITIAL_EQUITY - 1.0) * 100.0),
    }


def metric_or_recorded(
    recorded: Mapping[str, Any] | None,
    trades: Sequence[TradeRecord],
    key: str,
) -> float | None:
    """Prefer a recorded metric; otherwise compute from trades. Never invent."""
    if recorded is not None and key in recorded and recorded[key] is not None:
        try:
            return float(recorded[key])
        except (TypeError, ValueError):
            return None
    if not trades:
        return None
    computed = compute_trade_metrics(trades)
    if key not in computed:
        return None
    return float(computed[key])


def deflated_sharpe_ratio(
    observed_sr: float,
    *,
    n_trials: int,
    n_obs: int,
    skew: float = 0.0,
    excess_kurtosis: float = 0.0,
) -> float:
    """Bailey & Lopez de Prado (2014) deflated Sharpe ratio probability."""
    if n_obs < 3:
        return 0.0
    sr_var = 1.0 / max(1, n_obs - 1)
    sr_star = _expected_max_sharpe(max(1, n_trials), sr_var)
    raw_kurt = 3.0 + excess_kurtosis
    denom_inner = 1.0 - skew * observed_sr + ((raw_kurt - 1.0) / 4.0) * (observed_sr**2)
    if denom_inner <= 1e-12:
        denom_inner = 1e-12
    z = (observed_sr - sr_star) * math.sqrt(n_obs - 1) / math.sqrt(denom_inner)
    return _round(_norm_cdf(z))


def evaluate_gate_label(
    *,
    variant_id: str,
    oos_trade_count: int,
    oos_net_r: float | None,
    oos_sharpe: float | None,
    baseline_oos_net_r: float | None,
    baseline_oos_sharpe: float | None,
    dsr: float | None,
    recorded_gate: str | None = None,
) -> str:
    """Return a gate label. Recorded labels are preserved when present."""
    if recorded_gate in {"PASS", "FAIL", "BASELINE", "INSUFFICIENT_TRADES"}:
        return recorded_gate
    if variant_id == "baseline_off":
        return "BASELINE"
    if oos_trade_count < MIN_GATE_TRADES:
        return "INSUFFICIENT_TRADES"
    if (
        oos_net_r is None
        or oos_sharpe is None
        or baseline_oos_net_r is None
        or baseline_oos_sharpe is None
        or dsr is None
    ):
        return "FAIL"
    if (
        oos_net_r > baseline_oos_net_r
        and oos_sharpe > baseline_oos_sharpe
        and dsr >= DSR_PASS_BAR
    ):
        # Multiple-testing discovery is required by the harness. Without a
        # recorded p-value / BH flag this visual pipeline does not upgrade FAIL
        # to PASS; it only preserves a recorded PASS.
        return "FAIL"
    return "FAIL"


def pearson_corr(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    """Return Pearson correlation, or None when undefined."""
    n = min(len(xs), len(ys))
    if n < 2:
        return None
    x = list(xs[:n])
    y = list(ys[:n])
    mean_x = sum(x) / float(n)
    mean_y = sum(y) / float(n)
    var_x = sum((value - mean_x) ** 2 for value in x)
    var_y = sum((value - mean_y) ** 2 for value in y)
    if var_x <= 1e-18 or var_y <= 1e-18:
        return None
    cov = sum((x[i] - mean_x) * (y[i] - mean_y) for i in range(n))
    return _round(cov / math.sqrt(var_x * var_y))


def sample_std(values: Sequence[float]) -> float | None:
    """Return sample standard deviation, or None when undefined."""
    if len(values) < 2:
        return None
    mean = sum(values) / float(len(values))
    var = sum((value - mean) ** 2 for value in values) / float(len(values) - 1)
    if var <= 1e-18:
        return 0.0
    return math.sqrt(var)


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
    if not downside:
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


def _round(value: float) -> float:
    return round(float(value), 10)

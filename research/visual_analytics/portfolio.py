"""Portfolio overlays from recorded strategy returns under charter constraints."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from visual_analytics.constants import (
    DAILY_DD_CEILING,
    MAX_CONCURRENT_POSITIONS,
    MAX_OPEN_RISK,
    PORTFOLIO_METHODS,
    REFERENCE_EQUITY_USD,
    RISK_PER_TRADE,
)
from visual_analytics.metrics import pearson_corr, sample_std
from visual_analytics.types import RunRecord, StudyBundle


def daily_net_r_by_strategy(runs: Sequence[RunRecord]) -> dict[str, dict[str, float]]:
    """Aggregate recorded net R by strategy and exit date (YYYY-MM-DD)."""
    series: dict[str, dict[str, float]] = {}
    for run in runs:
        bucket = series.setdefault(run.strategy_id, {})
        if run.missing:
            continue
        for trade in run.trades:
            stamp = (trade.exit_ts or trade.entry_ts)[:10]
            if not stamp:
                continue
            bucket[stamp] = bucket.get(stamp, 0.0) + trade.net_r
    return series


def aligned_return_matrix(
    series: dict[str, dict[str, float]],
    strategy_ids: Sequence[str],
) -> tuple[list[str], dict[str, list[float]]]:
    """Align strategy daily net R on the union of dates. Missing days are 0."""
    dates = sorted(
        {day for strategy_id in strategy_ids for day in series.get(strategy_id, {})}
    )
    matrix = {
        strategy_id: [float(series.get(strategy_id, {}).get(day, 0.0)) for day in dates]
        for strategy_id in strategy_ids
    }
    return dates, matrix


def correlation_table(
    strategy_ids: Sequence[str],
    matrix: dict[str, list[float]],
) -> list[dict[str, Any]]:
    """Return a long-form correlation table covering every strategy pair."""
    rows: list[dict[str, Any]] = []
    for left in strategy_ids:
        for right in strategy_ids:
            corr = pearson_corr(matrix.get(left, []), matrix.get(right, []))
            rows.append(
                {
                    "strategy_a": left,
                    "strategy_b": right,
                    "correlation": "" if corr is None else corr,
                    "missing": corr is None,
                }
            )
    return rows


def select_portfolio_members(strategy_ids: Sequence[str]) -> tuple[str, ...]:
    """Keep every strategy in tables; allocation uses at most four members."""
    ordered = tuple(strategy_ids)
    if len(ordered) <= MAX_CONCURRENT_POSITIONS:
        return ordered
    return ordered[:MAX_CONCURRENT_POSITIONS]


def build_portfolio_comparison(
    bundle: StudyBundle,
    baseline: Sequence[RunRecord],
) -> dict[str, Any]:
    """Construct equal-weight, vol-target, risk-parity, and drawdown-aware books."""
    strategy_ids = tuple(run.strategy_id for run in baseline)
    series = daily_net_r_by_strategy(baseline)
    dates, matrix = aligned_return_matrix(series, strategy_ids)
    members = select_portfolio_members(strategy_ids)
    missing_members = [
        run.strategy_id for run in baseline if run.missing or not run.trades
    ]
    methods: dict[str, Any] = {}
    for method in PORTFOLIO_METHODS:
        methods[method] = _run_method(method, dates, matrix, members)
    return {
        "reference_equity_usd": REFERENCE_EQUITY_USD,
        "risk_per_trade": RISK_PER_TRADE,
        "max_concurrent_positions": MAX_CONCURRENT_POSITIONS,
        "max_open_risk": MAX_OPEN_RISK,
        "daily_dd_ceiling": DAILY_DD_CEILING,
        "strategy_ids": list(strategy_ids),
        "allocation_members": list(members),
        "members_excluded_by_position_cap": [
            strategy_id for strategy_id in strategy_ids if strategy_id not in members
        ],
        "missing_members": missing_members,
        "dates": dates,
        "methods": methods,
        "correlation": correlation_table(strategy_ids, matrix),
        "constraint_note": (
            f"Overlay uses ${REFERENCE_EQUITY_USD:.0f} reference equity, "
            f"{RISK_PER_TRADE:.0%} risk per trade, max {MAX_CONCURRENT_POSITIONS} "
            f"positions, {MAX_OPEN_RISK:.0%} open risk, and "
            f"{DAILY_DD_CEILING:.1%} daily drawdown ceiling. "
            "This is a visualisation of recorded returns, not a live allocator."
        ),
        "optional_portfolio_input_present": bundle.portfolio_input is not None,
    }


def portfolio_equity_rows(comparison: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten method equity curves into CSV rows."""
    rows: list[dict[str, Any]] = []
    methods = comparison.get("methods") or {}
    for method, payload in methods.items():
        curve = payload.get("equity_curve") or []
        for point in curve:
            rows.append(
                {
                    "method": method,
                    "date": point.get("date"),
                    "equity_usd": point.get("equity_usd"),
                    "daily_return": point.get("daily_return"),
                    "drawdown_pct": point.get("drawdown_pct"),
                    "halted": point.get("halted"),
                }
            )
    return rows


def _run_method(
    method: str,
    dates: list[str],
    matrix: dict[str, list[float]],
    members: Sequence[str],
) -> dict[str, Any]:
    weights = _weights_for(method, matrix, members)
    equity = REFERENCE_EQUITY_USD
    peak = equity
    day_start = equity
    halted = False
    curve: list[dict[str, Any]] = []
    for index, day in enumerate(dates):
        if index == 0 or (dates[index - 1][:10] != day[:10]):
            day_start = equity
            halted = False
        daily_r = 0.0
        if not halted:
            for strategy_id, weight in weights.items():
                series = matrix.get(strategy_id) or []
                value = series[index] if index < len(series) else 0.0
                daily_r += weight * value
        daily_return = RISK_PER_TRADE * daily_r
        # Cap aggregate open risk: weights already sum to at most MAX_OPEN_RISK
        # / RISK_PER_TRADE because weights are risk-budget fractions of 1% slots.
        equity *= 1.0 + daily_return
        peak = max(peak, equity)
        dd = 0.0 if peak <= 0.0 else (peak - equity) / peak
        day_dd = 0.0 if day_start <= 0.0 else (day_start - equity) / day_start
        if day_dd >= DAILY_DD_CEILING:
            halted = True
        curve.append(
            {
                "date": day,
                "equity_usd": round(equity, 10),
                "daily_return": round(daily_return, 10),
                "drawdown_pct": round(dd * 100.0, 10),
                "halted": halted,
            }
        )
    final_equity = curve[-1]["equity_usd"] if curve else REFERENCE_EQUITY_USD
    max_dd = max((point["drawdown_pct"] for point in curve), default=0.0)
    return {
        "method": method,
        "weights": {key: round(value, 10) for key, value in weights.items()},
        "equity_curve": curve,
        "final_equity_usd": final_equity,
        "net_return_pct": round(
            (float(final_equity) / REFERENCE_EQUITY_USD - 1.0) * 100.0, 10
        ),
        "max_drawdown_pct": max_dd,
        "n_days": len(dates),
        "missing": len(dates) == 0,
    }


def _weights_for(
    method: str,
    matrix: dict[str, list[float]],
    members: Sequence[str],
) -> dict[str, float]:
    if not members:
        return {}
    raw: dict[str, float]
    if method == "equal_weight":
        raw = dict.fromkeys(members, 1.0)
    elif method == "volatility_targeted":
        raw = {}
        target = None
        vols: dict[str, float] = {}
        for strategy_id in members:
            vol = sample_std(matrix.get(strategy_id) or [])
            vols[strategy_id] = 0.0 if vol is None else vol
        positive = [vol for vol in vols.values() if vol > 0.0]
        target = min(positive) if positive else 0.0
        for strategy_id, vol in vols.items():
            raw[strategy_id] = 0.0 if vol <= 0.0 or target is None else target / vol
    elif method == "inverse_vol_risk_parity":
        raw = {}
        for strategy_id in members:
            vol = sample_std(matrix.get(strategy_id) or [])
            raw[strategy_id] = 0.0 if vol is None or vol <= 0.0 else 1.0 / vol
    elif method == "drawdown_aware":
        raw = {}
        for strategy_id in members:
            series = matrix.get(strategy_id) or []
            dd = _series_max_dd(series)
            raw[strategy_id] = 1.0 / (1.0 + dd)
    else:
        raw = dict.fromkeys(members, 1.0)
    return _scale_weights(raw)


def _scale_weights(raw: dict[str, float]) -> dict[str, float]:
    """Scale weights so each slot is <= 1% risk and aggregate <= 2% open risk."""
    total = sum(max(value, 0.0) for value in raw.values())
    if total <= 0.0:
        n = max(len(raw), 1)
        equal = min(1.0, (MAX_OPEN_RISK / RISK_PER_TRADE) / float(n))
        return dict.fromkeys(raw, equal)
    scaled = {key: max(value, 0.0) / total for key, value in raw.items()}
    # Convert to slot-risk units where 1.0 means one 1% risk slot.
    budget_slots = MAX_OPEN_RISK / RISK_PER_TRADE  # 2.0 slots of 1%
    allocated = {key: value * budget_slots for key, value in scaled.items()}
    capped = {key: min(value, 1.0) for key, value in allocated.items()}
    cap_total = sum(capped.values())
    if cap_total > budget_slots and cap_total > 0.0:
        scale = budget_slots / cap_total
        capped = {key: value * scale for key, value in capped.items()}
    return capped


def _series_max_dd(series: Sequence[float]) -> float:
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    for value in series:
        equity *= 1.0 + RISK_PER_TRADE * value
        peak = max(peak, equity)
        if peak > 0.0:
            max_dd = max(max_dd, (peak - equity) / peak)
    return max_dd

"""Machine-readable CSV backing tables for every chart."""

from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from visual_analytics.constants import DSR_PASS_BAR
from visual_analytics.hashes import sha256_file
from visual_analytics.ingest import baseline_runs
from visual_analytics.metrics import (
    compute_trade_metrics,
    cumulative_gross_r,
    cumulative_net_r,
    equity_curve,
    underwater_curve,
)
from visual_analytics.portfolio import build_portfolio_comparison, portfolio_equity_rows
from visual_analytics.types import RunRecord, StudyBundle


def write_csv(
    path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]
) -> str:
    """Write a CSV with a stable column order and return its SHA-256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=list(fieldnames), extrasaction="ignore"
        )
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _cell(row.get(key)) for key in fieldnames})
    tmp.replace(path)
    return sha256_file(path)


def build_all_tables(
    bundle: StudyBundle,
) -> dict[str, tuple[list[dict[str, Any]], tuple[str, ...]]]:
    """Return every backing table keyed by CSV stem."""
    baseline = baseline_runs(bundle)
    comparison = build_portfolio_comparison(bundle, baseline)
    tables: dict[str, tuple[list[dict[str, Any]], tuple[str, ...]]] = {
        "strategy_summary": (
            strategy_summary_rows(bundle, baseline),
            (
                "strategy_id",
                "symbol",
                "timeframe",
                "variant_id",
                "missing",
                "losing",
                "trade_count",
                "gross_r_total",
                "net_r_total",
                "total_cost_r",
                "net_return_pct",
                "max_drawdown_pct",
                "sharpe_ratio",
                "sortino_ratio",
                "profit_factor",
                "expectancy_r",
                "dsr",
                "gate",
                "date_start",
                "date_end",
            ),
        ),
        "equity_curves": (
            equity_curve_rows(baseline),
            (
                "strategy_id",
                "symbol",
                "timeframe",
                "timestamp",
                "cumulative_net_r",
                "cumulative_gross_r",
                "equity",
                "missing",
            ),
        ),
        "gross_vs_net": (
            gross_vs_net_rows(baseline),
            (
                "strategy_id",
                "symbol",
                "timeframe",
                "gross_r_total",
                "net_r_total",
                "total_cost_r",
                "losing",
                "missing",
            ),
        ),
        "baseline_vs_cost": (
            baseline_vs_cost_rows(baseline),
            (
                "strategy_id",
                "baseline_net_r",
                "cost_impacted_net_r",
                "gross_r",
                "cost_r",
                "missing",
            ),
        ),
        "return_distribution": (
            return_distribution_rows(baseline),
            (
                "strategy_id",
                "trade_index",
                "net_r",
                "gross_r",
                "losing_trade",
                "missing",
            ),
        ),
        "underwater": (
            underwater_rows(baseline),
            ("strategy_id", "timestamp", "drawdown_pct", "missing"),
        ),
        "max_drawdown": (
            max_drawdown_rows(bundle),
            (
                "strategy_id",
                "variant_id",
                "max_drawdown_pct",
                "max_dd_delta_vs_baseline",
                "missing",
            ),
        ),
        "loss_vs_initial_risk": (
            loss_vs_risk_rows(baseline),
            ("strategy_id", "trade_index", "net_r", "loss_r", "missing"),
        ),
        "risk_adjusted": (
            risk_adjusted_rows(baseline),
            (
                "strategy_id",
                "sharpe_ratio",
                "sortino_ratio",
                "profit_factor",
                "expectancy_r",
                "dsr",
                "dsr_pass_bar",
                "dsr_gate",
                "missing",
            ),
        ),
        "execution_friction": (
            friction_rows(bundle),
            (
                "strategy_id",
                "instrument",
                "timeframe",
                "variant_id",
                "gross_r_total",
                "net_r_total",
                "total_cost_r",
                "missing",
            ),
        ),
        "tm162_heatmap": (
            tm162_heatmap_rows(bundle),
            (
                "strategy_id",
                "variant_id",
                "oos_net_r_delta",
                "dsr",
                "max_dd_delta",
                "gate",
                "missing",
            ),
        ),
        "correlation": (
            list(comparison["correlation"]),
            ("strategy_a", "strategy_b", "correlation", "missing"),
        ),
        "portfolio_comparison": (
            portfolio_summary_rows(comparison),
            (
                "method",
                "final_equity_usd",
                "net_return_pct",
                "max_drawdown_pct",
                "n_days",
                "missing",
                "reference_equity_usd",
                "risk_per_trade",
                "max_concurrent_positions",
                "max_open_risk",
                "daily_dd_ceiling",
            ),
        ),
        "portfolio_equity": (
            portfolio_equity_rows(comparison),
            ("method", "date", "equity_usd", "daily_return", "drawdown_pct", "halted"),
        ),
        "losing_strategies": (
            losing_strategy_rows(baseline),
            ("strategy_id", "net_r_total", "losing", "missing"),
        ),
    }
    return tables


def write_all_tables(output_dir: Path, bundle: StudyBundle) -> dict[str, str]:
    """Write every CSV under ``output_dir/data`` and return stem -> sha256."""
    hashes: dict[str, str] = {}
    tables = build_all_tables(bundle)
    for stem, (rows, fields) in tables.items():
        hashes[stem] = write_csv(output_dir / f"{stem}.csv", rows, fields)
    return hashes


def strategy_summary_rows(
    bundle: StudyBundle, baseline: Sequence[RunRecord]
) -> list[dict[str, Any]]:
    """One summary row per strategy baseline, including losers and missing cells."""
    rows: list[dict[str, Any]] = []
    for run in baseline:
        metrics = _metrics_for(run)
        net_r = metrics.get("net_r_total")
        rows.append(
            {
                "strategy_id": run.strategy_id,
                "symbol": run.symbol,
                "timeframe": run.timeframe,
                "variant_id": run.variant_id,
                "missing": run.missing,
                "losing": (net_r is not None and float(net_r) < 0.0),
                "trade_count": metrics.get("trade_count"),
                "gross_r_total": metrics.get("gross_r_total"),
                "net_r_total": net_r,
                "total_cost_r": metrics.get("total_cost_r"),
                "net_return_pct": metrics.get("net_return_pct"),
                "max_drawdown_pct": metrics.get("max_drawdown_pct"),
                "sharpe_ratio": metrics.get("sharpe_ratio"),
                "sortino_ratio": metrics.get("sortino_ratio"),
                "profit_factor": metrics.get("profit_factor"),
                "expectancy_r": metrics.get("expectancy_r"),
                "dsr": run.dsr,
                "gate": run.gate,
                "date_start": run.date_start or bundle.date_start,
                "date_end": run.date_end or bundle.date_end,
            }
        )
    return rows


def equity_curve_rows(baseline: Sequence[RunRecord]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for run in baseline:
        if run.missing or not run.trades:
            rows.append(
                {
                    "strategy_id": run.strategy_id,
                    "symbol": run.symbol,
                    "timeframe": run.timeframe,
                    "timestamp": "",
                    "cumulative_net_r": "",
                    "cumulative_gross_r": "",
                    "equity": "",
                    "missing": True,
                }
            )
            continue
        net_series = cumulative_net_r(run.trades)
        gross_series = cumulative_gross_r(run.trades)
        equity_series = equity_curve(run.trades)[1:]
        for index, (stamp, net_r) in enumerate(net_series):
            gross_r = gross_series[index][1] if index < len(gross_series) else ""
            equity = equity_series[index][1] if index < len(equity_series) else ""
            rows.append(
                {
                    "strategy_id": run.strategy_id,
                    "symbol": run.symbol,
                    "timeframe": run.timeframe,
                    "timestamp": stamp,
                    "cumulative_net_r": net_r,
                    "cumulative_gross_r": gross_r,
                    "equity": equity,
                    "missing": False,
                }
            )
    return rows


def gross_vs_net_rows(baseline: Sequence[RunRecord]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for run in baseline:
        metrics = _metrics_for(run)
        net_r = metrics.get("net_r_total")
        rows.append(
            {
                "strategy_id": run.strategy_id,
                "symbol": run.symbol,
                "timeframe": run.timeframe,
                "gross_r_total": metrics.get("gross_r_total"),
                "net_r_total": net_r,
                "total_cost_r": metrics.get("total_cost_r"),
                "losing": (net_r is not None and float(net_r) < 0.0),
                "missing": run.missing,
            }
        )
    return rows


def baseline_vs_cost_rows(baseline: Sequence[RunRecord]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for run in baseline:
        metrics = _metrics_for(run)
        rows.append(
            {
                "strategy_id": run.strategy_id,
                "baseline_net_r": metrics.get("gross_r_total"),
                "cost_impacted_net_r": metrics.get("net_r_total"),
                "gross_r": metrics.get("gross_r_total"),
                "cost_r": metrics.get("total_cost_r"),
                "missing": run.missing,
            }
        )
    return rows


def return_distribution_rows(baseline: Sequence[RunRecord]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for run in baseline:
        if run.missing or not run.trades:
            rows.append(
                {
                    "strategy_id": run.strategy_id,
                    "trade_index": "",
                    "net_r": "",
                    "gross_r": "",
                    "losing_trade": "",
                    "missing": True,
                }
            )
            continue
        for index, trade in enumerate(run.trades, start=1):
            rows.append(
                {
                    "strategy_id": run.strategy_id,
                    "trade_index": index,
                    "net_r": trade.net_r,
                    "gross_r": trade.gross_r,
                    "losing_trade": trade.net_r < 0.0,
                    "missing": False,
                }
            )
    return rows


def underwater_rows(baseline: Sequence[RunRecord]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for run in baseline:
        if run.missing or not run.trades:
            rows.append(
                {
                    "strategy_id": run.strategy_id,
                    "timestamp": "",
                    "drawdown_pct": "",
                    "missing": True,
                }
            )
            continue
        for stamp, dd in underwater_curve(run.trades):
            rows.append(
                {
                    "strategy_id": run.strategy_id,
                    "timestamp": stamp,
                    "drawdown_pct": dd,
                    "missing": False,
                }
            )
    return rows


def max_drawdown_rows(bundle: StudyBundle) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for strategy in bundle.strategies:
        for variant_id in bundle.variant_ids:
            run = _find_run(bundle, strategy.strategy_id, variant_id)
            metrics = _metrics_for(run) if run is not None else {}
            rows.append(
                {
                    "strategy_id": strategy.strategy_id,
                    "variant_id": variant_id,
                    "max_drawdown_pct": metrics.get("max_drawdown_pct"),
                    "max_dd_delta_vs_baseline": (
                        None if run is None else run.max_dd_delta
                    ),
                    "missing": run is None or run.missing,
                }
            )
    return rows


def loss_vs_risk_rows(baseline: Sequence[RunRecord]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for run in baseline:
        if run.missing or not run.trades:
            rows.append(
                {
                    "strategy_id": run.strategy_id,
                    "trade_index": "",
                    "net_r": "",
                    "loss_r": "",
                    "missing": True,
                }
            )
            continue
        losing_index = 0
        for trade in run.trades:
            if trade.net_r >= 0.0:
                continue
            losing_index += 1
            rows.append(
                {
                    "strategy_id": run.strategy_id,
                    "trade_index": losing_index,
                    "net_r": trade.net_r,
                    "loss_r": abs(trade.net_r),
                    "missing": False,
                }
            )
        if losing_index == 0:
            rows.append(
                {
                    "strategy_id": run.strategy_id,
                    "trade_index": 0,
                    "net_r": "",
                    "loss_r": "",
                    "missing": False,
                }
            )
    return rows


def risk_adjusted_rows(baseline: Sequence[RunRecord]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for run in baseline:
        metrics = _metrics_for(run)
        dsr = run.dsr
        gate = "missing"
        if dsr is not None:
            gate = "PASS" if dsr >= DSR_PASS_BAR else "FAIL"
        rows.append(
            {
                "strategy_id": run.strategy_id,
                "sharpe_ratio": metrics.get("sharpe_ratio"),
                "sortino_ratio": metrics.get("sortino_ratio"),
                "profit_factor": metrics.get("profit_factor"),
                "expectancy_r": metrics.get("expectancy_r"),
                "dsr": dsr,
                "dsr_pass_bar": DSR_PASS_BAR,
                "dsr_gate": gate,
                "missing": run.missing,
            }
        )
    return rows


def friction_rows(bundle: StudyBundle) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for run in sorted(bundle.runs.values(), key=lambda item: item.run_id):
        metrics = _metrics_for(run)
        rows.append(
            {
                "strategy_id": run.strategy_id,
                "instrument": run.symbol,
                "timeframe": run.timeframe,
                "variant_id": run.variant_id,
                "gross_r_total": metrics.get("gross_r_total"),
                "net_r_total": metrics.get("net_r_total"),
                "total_cost_r": metrics.get("total_cost_r"),
                "missing": run.missing,
            }
        )
    return rows


def tm162_heatmap_rows(bundle: StudyBundle) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for strategy in bundle.strategies:
        for variant_id in bundle.variant_ids:
            run = _find_run(bundle, strategy.strategy_id, variant_id)
            rows.append(
                {
                    "strategy_id": strategy.strategy_id,
                    "variant_id": variant_id,
                    "oos_net_r_delta": None if run is None else run.oos_net_r_delta,
                    "dsr": None if run is None else run.dsr,
                    "max_dd_delta": None if run is None else run.max_dd_delta,
                    "gate": "INSUFFICIENT_TRADES" if run is None else run.gate,
                    "missing": run is None or run.missing,
                }
            )
    return rows


def portfolio_summary_rows(comparison: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    methods = comparison.get("methods") or {}
    for method, payload in methods.items():
        rows.append(
            {
                "method": method,
                "final_equity_usd": payload.get("final_equity_usd"),
                "net_return_pct": payload.get("net_return_pct"),
                "max_drawdown_pct": payload.get("max_drawdown_pct"),
                "n_days": payload.get("n_days"),
                "missing": payload.get("missing"),
                "reference_equity_usd": comparison.get("reference_equity_usd"),
                "risk_per_trade": comparison.get("risk_per_trade"),
                "max_concurrent_positions": comparison.get("max_concurrent_positions"),
                "max_open_risk": comparison.get("max_open_risk"),
                "daily_dd_ceiling": comparison.get("daily_dd_ceiling"),
            }
        )
    return rows


def losing_strategy_rows(baseline: Sequence[RunRecord]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for run in baseline:
        metrics = _metrics_for(run)
        net_r = metrics.get("net_r_total")
        losing = bool(net_r is not None and float(net_r) < 0.0)
        rows.append(
            {
                "strategy_id": run.strategy_id,
                "net_r_total": net_r,
                "losing": losing,
                "missing": run.missing,
            }
        )
    return rows


def _metrics_for(run: RunRecord) -> dict[str, Any]:
    if run.missing:
        return {}
    if run.metrics:
        merged = dict(run.metrics)
        computed = compute_trade_metrics(run.trades) if run.trades else {}
        for key, value in computed.items():
            merged.setdefault(key, value)
        return merged
    if run.trades:
        return compute_trade_metrics(run.trades)
    return {}


def _find_run(
    bundle: StudyBundle, strategy_id: str, variant_id: str
) -> RunRecord | None:
    for run in bundle.runs.values():
        if run.strategy_id == strategy_id and run.variant_id == variant_id:
            return run
    return None


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def iter_csv_stems() -> Iterable[str]:
    """Return the canonical CSV stems written by the pipeline."""
    return (
        "strategy_summary",
        "equity_curves",
        "gross_vs_net",
        "baseline_vs_cost",
        "return_distribution",
        "underwater",
        "max_drawdown",
        "loss_vs_initial_risk",
        "risk_adjusted",
        "execution_friction",
        "tm162_heatmap",
        "correlation",
        "portfolio_comparison",
        "portfolio_equity",
        "losing_strategies",
    )

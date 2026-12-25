"""Render Part II / Part VIII charts with Part III quality enforcement."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from visual_analytics.backend import get_pyplot, matplotlib_available, matplotlib_status
from visual_analytics.constants import DSR_PASS_BAR
from visual_analytics.hashes import sha256_file
from visual_analytics.ingest import baseline_runs
from visual_analytics.metrics import cumulative_net_r, underwater_curve
from visual_analytics.portfolio import build_portfolio_comparison
from visual_analytics.quality import (
    annotate_missing_series,
    apply_chart_quality,
    include_zero_limits,
)
from visual_analytics.tables import (
    _metrics_for,
    gross_vs_net_rows,
    max_drawdown_rows,
    risk_adjusted_rows,
    tm162_heatmap_rows,
)
from visual_analytics.types import ChartSpec, RunRecord, StudyBundle

FIGURE_SIZE = (11.0, 6.5)
FIGURE_DPI = 140
GATE_COLORS = {
    "PASS": "#1b7f3a",
    "FAIL": "#b42318",
    "BASELINE": "#175cd3",
    "INSUFFICIENT_TRADES": "#b54708",
}


def generate_all_charts(output_dir: Path, bundle: StudyBundle) -> dict[str, str]:
    """Write PNG+SVG charts. Return relative path -> sha256. Skip if no matplotlib."""
    output_dir.mkdir(parents=True, exist_ok=True)
    if not matplotlib_available():
        note = output_dir / "MATPLOTLIB_UNAVAILABLE.txt"
        note.write_text(matplotlib_status() + "\n", encoding="utf-8")
        return {note.name: sha256_file(note)}

    hashes: dict[str, str] = {}
    baseline = baseline_runs(bundle)
    comparison = build_portfolio_comparison(bundle, baseline)
    jobs: list[tuple[str, object]] = [
        ("equity_cumulative_net_r", lambda: _chart_equity(bundle, baseline)),
        ("gross_vs_net_returns", lambda: _chart_gross_vs_net(bundle, baseline)),
        (
            "baseline_vs_cost_impacted",
            lambda: _chart_baseline_vs_cost(bundle, baseline),
        ),
        ("return_distribution", lambda: _chart_return_distribution(bundle, baseline)),
        ("underwater_equity", lambda: _chart_underwater(bundle, baseline)),
        ("max_drawdown_comparison", lambda: _chart_max_drawdown(bundle)),
        ("loss_vs_initial_risk", lambda: _chart_loss_vs_risk(bundle, baseline)),
        ("risk_adjusted_metrics", lambda: _chart_risk_adjusted(bundle, baseline)),
        ("dsr_gate_comparison", lambda: _chart_dsr_gate(bundle, baseline)),
        ("execution_friction", lambda: _chart_friction(bundle, baseline)),
        ("tm162_oos_net_r_delta", lambda: _chart_heatmap(bundle, "oos_net_r_delta")),
        ("tm162_dsr", lambda: _chart_heatmap(bundle, "dsr")),
        ("tm162_max_dd_delta", lambda: _chart_heatmap(bundle, "max_dd_delta")),
        ("tm162_gate_labels", lambda: _chart_gate_heatmap(bundle)),
        ("strategy_correlation", lambda: _chart_correlation(bundle, comparison)),
        ("portfolio_comparison", lambda: _chart_portfolio(bundle, comparison)),
    ]
    for chart_id, factory in jobs:
        fig = factory()
        hashes.update(_save_figure(fig, output_dir, chart_id))
        get_pyplot().close(fig)
    return hashes


def _save_figure(fig: object, output_dir: Path, chart_id: str) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for suffix in ("png", "svg"):
        path = output_dir / f"{chart_id}.{suffix}"
        fig.savefig(path, dpi=FIGURE_DPI, format=suffix, metadata=_metadata(suffix))
        if suffix == "svg":
            _normalize_svg(path)
        hashes[path.name] = sha256_file(path)
    return hashes


def _metadata(suffix: str) -> dict[str, str]:
    if suffix == "svg":
        return {"Date": None}  # type: ignore[dict-item]
    return {"Software": "apex-visual-analytics"}


def _normalize_svg(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    lines = []
    for line in text.splitlines():
        if "<dc:date>" in line:
            continue
        lines.append(line)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _date_range(bundle: StudyBundle) -> str:
    if bundle.date_start and bundle.date_end:
        return f"{bundle.date_start} to {bundle.date_end}"
    return "date range unavailable (no recorded trades)"


def _identifier(bundle: StudyBundle) -> str:
    labels = [strategy.label() for strategy in bundle.strategies]
    if not labels:
        return "no strategies in manifest"
    return "; ".join(labels)


def _missing_note(bundle: StudyBundle, extra: str = "") -> str:
    parts: list[str] = []
    if bundle.missing_run_ids:
        parts.append(
            f"missing data: {len(bundle.missing_run_ids)} checkpoint(s) absent"
        )
    else:
        parts.append("missing data: none recorded")
    if extra:
        parts.append(extra)
    return "; ".join(parts)


def _spec(
    bundle: StudyBundle,
    *,
    chart_id: str,
    title: str,
    xlabel: str,
    ylabel: str,
    gross_vs_net: str,
    extra_missing: str = "",
    legend: bool = True,
) -> ChartSpec:
    return ChartSpec(
        chart_id=chart_id,
        title=title,
        xlabel=xlabel,
        ylabel=ylabel,
        date_range=_date_range(bundle),
        identifier=_identifier(bundle),
        cost_assumption=bundle.cost_assumption,
        gross_vs_net=gross_vs_net,
        missing_note=_missing_note(bundle, extra_missing),
        legend=legend,
    )


def _new_axes() -> tuple[object, object]:
    pyplot = get_pyplot()
    fig, axes = pyplot.subplots(figsize=FIGURE_SIZE, dpi=FIGURE_DPI)
    return fig, axes


def _chart_equity(bundle: StudyBundle, baseline: Sequence[RunRecord]) -> object:
    fig, axes = _new_axes()
    plotted = False
    values: list[float] = []
    missing_names: list[str] = []
    for run in baseline:
        if run.missing or not run.trades:
            missing_names.append(run.strategy_id)
            continue
        series = cumulative_net_r(run.trades)
        xs = list(range(len(series)))
        ys = [point[1] for point in series]
        axes.plot(xs, ys, label=run.strategy_id, linewidth=1.4)
        values.extend(ys)
        plotted = True
    if not plotted:
        annotate_missing_series(axes, "No recorded baseline trades to plot")
    else:
        limits = include_zero_limits(values)
        if limits is not None:
            axes.set_ylim(*limits)
        axes.axhline(0.0, color="#667085", linewidth=0.8)
    extra = ""
    if missing_names:
        extra = "strategies without trades: " + ", ".join(missing_names)
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id="equity_cumulative_net_r",
            title="Strategy cumulative net R (baseline, costs included)",
            xlabel="Closed-trade index",
            ylabel="Cumulative net R (R-multiples)",
            gross_vs_net="Net R after recorded execution costs",
            extra_missing=extra,
        ),
    )
    return fig


def _chart_gross_vs_net(bundle: StudyBundle, baseline: Sequence[RunRecord]) -> object:
    fig, axes = _new_axes()
    rows = gross_vs_net_rows(baseline)
    labels = [str(row["strategy_id"]) for row in rows]
    gross = [_num(row.get("gross_r_total")) for row in rows]
    net = [_num(row.get("net_r_total")) for row in rows]
    xs = list(range(len(labels)))
    width = 0.38
    axes.bar([x - width / 2 for x in xs], gross, width=width, label="Gross R")
    axes.bar([x + width / 2 for x in xs], net, width=width, label="Net R")
    axes.set_xticks(xs)
    axes.set_xticklabels(labels, rotation=30, ha="right", fontsize=8)
    axes.axhline(0.0, color="#667085", linewidth=0.8)
    limits = include_zero_limits(gross + net)
    if limits is not None:
        axes.set_ylim(*limits)
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id="gross_vs_net_returns",
            title="Gross vs net return by strategy (losing strategies retained)",
            xlabel="Strategy",
            ylabel="Total R (R-multiples)",
            gross_vs_net="Gross R vs net R shown as paired bars",
        ),
    )
    return fig


def _chart_baseline_vs_cost(
    bundle: StudyBundle, baseline: Sequence[RunRecord]
) -> object:
    fig, axes = _new_axes()
    labels = [run.strategy_id for run in baseline]
    gross = []
    net = []
    for run in baseline:
        metrics = _metrics_for(run)
        gross.append(_num(metrics.get("gross_r_total")))
        net.append(_num(metrics.get("net_r_total")))
    xs = list(range(len(labels)))
    axes.plot(xs, gross, marker="o", label="Gross / pre-cost R")
    axes.plot(xs, net, marker="s", label="Cost-impacted net R")
    axes.set_xticks(xs)
    axes.set_xticklabels(labels, rotation=30, ha="right", fontsize=8)
    axes.axhline(0.0, color="#667085", linewidth=0.8)
    limits = include_zero_limits(gross + net)
    if limits is not None:
        axes.set_ylim(*limits)
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id="baseline_vs_cost_impacted",
            title="Baseline gross R versus cost-impacted net R",
            xlabel="Strategy",
            ylabel="Total R (R-multiples)",
            gross_vs_net="Gross (pre-cost) compared with net (cost-impacted)",
        ),
    )
    return fig


def _chart_return_distribution(
    bundle: StudyBundle, baseline: Sequence[RunRecord]
) -> object:
    fig, axes = _new_axes()
    plotted = False
    for run in baseline:
        if run.missing or not run.trades:
            continue
        values = [trade.net_r for trade in run.trades]
        axes.hist(
            values,
            bins=min(20, max(5, len(values))),
            alpha=0.45,
            label=run.strategy_id,
        )
        plotted = True
    if not plotted:
        annotate_missing_series(axes, "No recorded trade returns to plot")
    axes.axvline(0.0, color="#667085", linewidth=0.8)
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id="return_distribution",
            title="Net R return distribution by strategy",
            xlabel="Trade net R (R-multiples)",
            ylabel="Trade count",
            gross_vs_net="Distribution uses net R after costs",
        ),
    )
    return fig


def _chart_underwater(bundle: StudyBundle, baseline: Sequence[RunRecord]) -> object:
    fig, axes = _new_axes()
    plotted = False
    values: list[float] = []
    for run in baseline:
        if run.missing or not run.trades:
            continue
        series = underwater_curve(run.trades)
        xs = list(range(len(series)))
        ys = [point[1] for point in series]
        axes.plot(xs, ys, label=run.strategy_id, linewidth=1.3)
        values.extend(ys)
        plotted = True
    if not plotted:
        annotate_missing_series(axes, "No recorded equity path for underwater curve")
    else:
        floor = min([*values, 0.0]) * 1.05 if values else -1.0
        axes.set_ylim(floor, 1.0)
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id="underwater_equity",
            title="Underwater equity curves (unsmoothed drawdown from peak)",
            xlabel="Closed-trade index",
            ylabel="Drawdown from peak (%)",
            gross_vs_net="Drawdown computed from cost-impacted net R equity",
        ),
    )
    return fig


def _chart_max_drawdown(bundle: StudyBundle) -> object:
    fig, axes = _new_axes()
    rows = [
        row for row in max_drawdown_rows(bundle) if row["variant_id"] == "baseline_off"
    ]
    labels = [str(row["strategy_id"]) for row in rows]
    values = [_num(row.get("max_drawdown_pct")) for row in rows]
    axes.bar(labels, values, color="#b42318", label="Max drawdown %")
    axes.tick_params(axis="x", labelrotation=30)
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id="max_drawdown_comparison",
            title="Maximum drawdown by strategy (baseline, unsmoothed)",
            xlabel="Strategy",
            ylabel="Max drawdown (%)",
            gross_vs_net="Drawdown from net-of-cost equity",
        ),
    )
    return fig


def _chart_loss_vs_risk(bundle: StudyBundle, baseline: Sequence[RunRecord]) -> object:
    fig, axes = _new_axes()
    plotted = False
    for run in baseline:
        losses = [abs(trade.net_r) for trade in run.trades if trade.net_r < 0.0]
        if not losses:
            continue
        axes.hist(
            losses,
            bins=min(15, max(4, len(losses))),
            alpha=0.45,
            label=run.strategy_id,
        )
        plotted = True
    if not plotted:
        annotate_missing_series(
            axes, "No losing trades recorded; losing strategies remain listed in tables"
        )
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id="loss_vs_initial_risk",
            title="Losing-trade magnitude versus initial risk (R-multiples)",
            xlabel="Loss / initial risk (R)",
            ylabel="Losing-trade count",
            gross_vs_net="Losses measured in net R after costs",
        ),
    )
    return fig


def _chart_risk_adjusted(bundle: StudyBundle, baseline: Sequence[RunRecord]) -> object:
    fig, axes = _new_axes()
    rows = risk_adjusted_rows(baseline)
    labels = [str(row["strategy_id"]) for row in rows]
    xs = list(range(len(labels)))
    width = 0.18
    series = (
        ("sharpe_ratio", "Sharpe"),
        ("sortino_ratio", "Sortino"),
        ("profit_factor", "Profit factor"),
        ("expectancy_r", "Expectancy R"),
    )
    for offset, (key, label) in enumerate(series):
        values = [_num(row.get(key)) for row in rows]
        axes.bar(
            [x + (offset - 1.5) * width for x in xs],
            values,
            width=width,
            label=label,
        )
    axes.set_xticks(xs)
    axes.set_xticklabels(labels, rotation=30, ha="right", fontsize=8)
    axes.axhline(0.0, color="#667085", linewidth=0.8)
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id="risk_adjusted_metrics",
            title="Risk-adjusted metrics (Sharpe is never used alone)",
            xlabel="Strategy",
            ylabel="Metric value (Sharpe/Sortino unitless; PF unitless; expectancy R)",
            gross_vs_net="Metrics computed from net R after costs",
        ),
    )
    return fig


def _chart_dsr_gate(bundle: StudyBundle, baseline: Sequence[RunRecord]) -> object:
    fig, axes = _new_axes()
    rows = risk_adjusted_rows(baseline)
    labels = [str(row["strategy_id"]) for row in rows]
    values = [_num(row.get("dsr")) for row in rows]
    colors = ["#1b7f3a" if value >= DSR_PASS_BAR else "#b42318" for value in values]
    axes.bar(labels, values, color=colors, label="Deflated Sharpe ratio")
    axes.axhline(
        DSR_PASS_BAR,
        color="#175cd3",
        linestyle="--",
        linewidth=1.4,
        label=f"DSR gate {DSR_PASS_BAR:.2f}",
    )
    axes.set_ylim(0.0, 1.05)
    axes.tick_params(axis="x", labelrotation=30)
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id="dsr_gate_comparison",
            title="Deflated Sharpe ratio versus the 0.95 DSR gate",
            xlabel="Strategy",
            ylabel="DSR probability",
            gross_vs_net="DSR uses net-of-cost Sharpe; Sharpe alone is insufficient",
        ),
    )
    return fig


def _chart_friction(bundle: StudyBundle, baseline: Sequence[RunRecord]) -> object:
    fig, axes = _new_axes()
    labels = [f"{run.strategy_id}\n{run.symbol} {run.timeframe}" for run in baseline]
    gross = [_num(_metrics_for(run).get("gross_r_total")) for run in baseline]
    net = [_num(_metrics_for(run).get("net_r_total")) for run in baseline]
    cost = [_num(_metrics_for(run).get("total_cost_r")) for run in baseline]
    xs = list(range(len(labels)))
    width = 0.25
    axes.bar([x - width for x in xs], gross, width=width, label="Gross R")
    axes.bar(xs, net, width=width, label="Net R")
    axes.bar([x + width for x in xs], cost, width=width, label="Total cost R")
    axes.set_xticks(xs)
    axes.set_xticklabels(labels, fontsize=7)
    axes.axhline(0.0, color="#667085", linewidth=0.8)
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id="execution_friction",
            title="Execution friction: gross R, net R, and total cost R",
            xlabel="Strategy / instrument / timeframe",
            ylabel="R-multiples",
            gross_vs_net="Gross R, net R, and cost R shown separately",
        ),
    )
    return fig


def _chart_heatmap(bundle: StudyBundle, field: str) -> object:
    fig, axes = _new_axes()
    rows = tm162_heatmap_rows(bundle)
    strategies = [strategy.strategy_id for strategy in bundle.strategies]
    variants = list(bundle.variant_ids)
    grid: list[list[float]] = []
    missing_cells = 0
    for strategy_id in strategies:
        line: list[float] = []
        for variant_id in variants:
            match = next(
                (
                    row
                    for row in rows
                    if row["strategy_id"] == strategy_id
                    and row["variant_id"] == variant_id
                ),
                None,
            )
            if match is None or match.get("missing") or match.get(field) is None:
                line.append(float("nan"))
                missing_cells += 1
            else:
                line.append(float(match[field]))
        grid.append(line)
    image = axes.imshow(grid, aspect="auto", interpolation="nearest")
    fig.colorbar(image, ax=axes, fraction=0.046, pad=0.04)
    axes.set_xticks(list(range(len(variants))))
    axes.set_xticklabels(variants, rotation=60, ha="right", fontsize=7)
    axes.set_yticks(list(range(len(strategies))))
    axes.set_yticklabels(strategies, fontsize=8)
    titles = {
        "oos_net_r_delta": "OOS net R delta versus baseline",
        "dsr": "Deflated Sharpe ratio by strategy and variant",
        "max_dd_delta": "Max drawdown delta versus baseline (percentage points)",
    }
    ylabels = {
        "oos_net_r_delta": "OOS net R delta (R)",
        "dsr": "DSR probability",
        "max_dd_delta": "Max DD delta (pct points)",
    }
    extra = f"heatmap missing cells: {missing_cells}" if missing_cells else ""
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id=f"tm162_{field}",
            title=f"162-run evaluation heatmap: {titles[field]}",
            xlabel="Trade-management variant",
            ylabel="Strategy",
            gross_vs_net=ylabels[field] + "; net-of-cost where R is shown",
            extra_missing=extra,
            legend=False,
        ),
    )
    return fig


def _chart_gate_heatmap(bundle: StudyBundle) -> object:
    fig, axes = _new_axes()
    rows = tm162_heatmap_rows(bundle)
    strategies = [strategy.strategy_id for strategy in bundle.strategies]
    variants = list(bundle.variant_ids)
    order = ["PASS", "FAIL", "BASELINE", "INSUFFICIENT_TRADES"]
    grid: list[list[float]] = []
    for strategy_id in strategies:
        line: list[float] = []
        for variant_id in variants:
            match = next(
                (
                    row
                    for row in rows
                    if row["strategy_id"] == strategy_id
                    and row["variant_id"] == variant_id
                ),
                None,
            )
            label = "INSUFFICIENT_TRADES" if match is None else str(match.get("gate"))
            line.append(float(order.index(label) if label in order else 3))
        grid.append(line)
    axes.imshow(grid, aspect="auto", interpolation="nearest", vmin=0, vmax=3)
    axes.set_xticks(list(range(len(variants))))
    axes.set_xticklabels(variants, rotation=60, ha="right", fontsize=7)
    axes.set_yticks(list(range(len(strategies))))
    axes.set_yticklabels(strategies, fontsize=8)
    for y, strategy_id in enumerate(strategies):
        for x, variant_id in enumerate(variants):
            match = next(
                (
                    row
                    for row in rows
                    if row["strategy_id"] == strategy_id
                    and row["variant_id"] == variant_id
                ),
                None,
            )
            label = "INSUFFICIENT_TRADES" if match is None else str(match.get("gate"))
            axes.text(
                x,
                y,
                label[:4],
                ha="center",
                va="center",
                fontsize=5,
                color="white",
            )
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id="tm162_gate_labels",
            title="162-run gate labels: PASS / FAIL / BASELINE / INSUFFICIENT_TRADES",
            xlabel="Trade-management variant",
            ylabel="Strategy",
            gross_vs_net="Gate uses net-of-cost OOS metrics and the 0.95 DSR bar",
            legend=False,
        ),
    )
    _ = GATE_COLORS
    return fig


def _chart_correlation(bundle: StudyBundle, comparison: dict[str, Any]) -> object:
    fig, axes = _new_axes()
    strategies = list(comparison.get("strategy_ids") or [])
    lookup = {
        (row["strategy_a"], row["strategy_b"]): row
        for row in comparison.get("correlation") or []
    }
    grid: list[list[float]] = []
    missing_cells = 0
    for left in strategies:
        line: list[float] = []
        for right in strategies:
            row = lookup.get((left, right))
            if row is None or row.get("missing") or row.get("correlation") == "":
                line.append(float("nan"))
                missing_cells += 1
            else:
                line.append(float(row["correlation"]))
        grid.append(line)
    image = axes.imshow(grid, aspect="auto", interpolation="nearest", vmin=-1, vmax=1)
    fig.colorbar(image, ax=axes, fraction=0.046, pad=0.04)
    axes.set_xticks(list(range(len(strategies))))
    axes.set_xticklabels(strategies, rotation=40, ha="right", fontsize=7)
    axes.set_yticks(list(range(len(strategies))))
    axes.set_yticklabels(strategies, fontsize=7)
    extra = f"undefined correlations: {missing_cells}" if missing_cells else ""
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id="strategy_correlation",
            title="Strategy return correlation (baseline daily net R)",
            xlabel="Strategy",
            ylabel="Strategy",
            gross_vs_net="Correlation of net-of-cost daily R",
            extra_missing=extra,
            legend=False,
        ),
    )
    return fig


def _chart_portfolio(bundle: StudyBundle, comparison: dict[str, Any]) -> object:
    fig, axes = _new_axes()
    plotted = False
    methods = comparison.get("methods") or {}
    values: list[float] = []
    for method, payload in methods.items():
        curve = payload.get("equity_curve") or []
        if not curve:
            continue
        ys = [float(point["equity_usd"]) for point in curve]
        axes.plot(list(range(len(ys))), ys, label=method, linewidth=1.4)
        values.extend(ys)
        plotted = True
    if not plotted:
        annotate_missing_series(
            axes, "No aligned strategy returns for portfolio overlay"
        )
    else:
        axes.axhline(
            float(comparison.get("reference_equity_usd") or 500.0),
            color="#667085",
            linewidth=0.8,
            label="USD 500 reference",
        )
    extra = str(comparison.get("constraint_note") or "")
    apply_chart_quality(
        fig,
        axes,
        _spec(
            bundle,
            chart_id="portfolio_comparison",
            title=(
                "Portfolio comparison: equal-weight, vol-target, "
                "inverse-vol / risk-parity, drawdown-aware"
            ),
            xlabel="Aligned trading day index",
            ylabel="Portfolio equity (USD)",
            gross_vs_net="Equity compounds net-of-cost strategy R under charter caps",
            extra_missing=extra,
        ),
    )
    return fig


def _num(value: object) -> float:
    if value is None or value == "":
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0

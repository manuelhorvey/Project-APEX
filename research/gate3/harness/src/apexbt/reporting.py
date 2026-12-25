"""Per-run JSON, Markdown summary, and equity curve PNG reporting."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from apexbt.types import BacktestResult


def save_run_report(
    result: BacktestResult,
    output_dir: str | Path,
    prefix: str | None = None,
    extra_sections: dict[str, Any] | None = None,
) -> dict[str, Path]:
    """Write JSON report, Markdown summary, and equity/drawdown PNG to output_dir."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = prefix or f"{result.strategy_name}_{result.profile_id}_{result.run_id}"

    json_path = out / f"{stem}.json"
    md_path = out / f"{stem}.md"
    png_path = out / f"{stem}_equity.png"

    payload: dict[str, Any] = {
        "run_id": result.run_id,
        "strategy_name": result.strategy_name,
        "profile_id": result.profile_id,
        "timeframe": result.timeframe,
        "symbols": result.symbols,
        "params": result.params,
        "metrics": result.metrics,
        "metadata": result.metadata,
        "trades": [
            {
                **asdict(t),
                "side": t.side.value,
                "entry_ts": t.entry_ts.isoformat(),
                "exit_ts": t.exit_ts.isoformat(),
            }
            for t in result.trades
        ],
        "skipped_sample": [
            {
                "ts": s.ts.isoformat(),
                "symbol": s.symbol,
                "direction": s.direction,
                "reason": s.reason.value,
                "detail": s.detail,
            }
            for s in result.skipped[:100]
        ],
    }
    if extra_sections:
        payload["extra"] = extra_sections

    json_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    md_path.write_text(_render_markdown(result, extra_sections), encoding="utf-8")
    _plot_equity_curve(result, png_path)

    return {"json": json_path, "markdown": md_path, "equity_png": png_path}


def _render_markdown(
    result: BacktestResult,
    extra_sections: dict[str, Any] | None = None,
) -> str:
    m = result.metrics
    syms = ", ".join(result.symbols)
    lines = [
        f"# Backtest Report: {result.strategy_name} ({result.profile_id})",
        "",
        f"- **Run ID:** {result.run_id}",
        f"- **Timeframe:** {result.timeframe}",
        f"- **Symbols:** {len(result.symbols)} ({syms})",
        f"- **Params:** {json.dumps(result.params)}",
        "",
        "## Core Metrics",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Initial Equity (USD) | {m.get('initial_equity_usd', 0.0):.2f} |",
        f"| Final Equity (USD) | {m.get('final_equity_usd', 0.0):.2f} |",
        f"| Total Return | {100.0 * m.get('total_return', 0.0):.2f}% |",
        f"| CAGR | {100.0 * m.get('cagr', 0.0):.2f}% |",
        f"| Annual Volatility | {100.0 * m.get('annual_vol', 0.0):.2f}% |",
        f"| Sharpe Ratio | {m.get('sharpe', 0.0):.3f} |",
        f"| Sortino Ratio | {m.get('sortino', 0.0):.3f} |",
        f"| Calmar Ratio | {m.get('calmar', 0.0):.3f} |",
        f"| Max Drawdown | {100.0 * m.get('max_drawdown', 0.0):.2f}% |",
        f"| Recovery Factor | {m.get('recovery_factor', 0.0):.2f} |",
        f"| Profit Factor | {m.get('profit_factor', 0.0):.2f} |",
        f"| Expectancy (USD) | {m.get('expectancy_usd', 0.0):.2f} |",
        f"| Win Rate | {100.0 * m.get('win_rate', 0.0):.1f}% |",
        f"| Avg Win (USD) | {m.get('avg_win_usd', 0.0):.2f} |",
        f"| Avg Loss (USD) | {m.get('avg_loss_usd', 0.0):.2f} |",
        f"| Trades | {m.get('trade_count', 0)} |",
        f"| Turnover (trades/yr) | {m.get('turnover_trades_per_year', 0.0):.1f} |",
        f"| Exposure | {100.0 * m.get('exposure', 0.0):.1f}% |",
        f"| Skewness | {m.get('skewness', 0.0):.2f} |",
        f"| Excess Kurtosis | {m.get('excess_kurtosis', 0.0):.2f} |",
        f"| Total Costs (USD) | {m.get('total_costs_usd', 0.0):.2f} |",
        f"| Total Swaps (USD) | {m.get('total_swap_usd', 0.0):.2f} |",
        f"| Daily DD Halt Bars | {m.get('halt_bars', 0)} |",
        f"| Skipped Orders | {m.get('skipped_total', 0)} |",
        "",
        "## Skipped Orders by Reason",
        "",
    ]
    skips: dict[str, int] = m.get("skipped_by_reason", {})
    if skips:
        lines.append("| Reason | Count |")
        lines.append("| --- | ---: |")
        for k, v in sorted(skips.items()):
            lines.append(f"| {k} | {v} |")
    else:
        lines.append("None.")

    if extra_sections:
        lines.append("")
        lines.append("## Additional Validation")
        lines.append("")
        lines.append(json.dumps(extra_sections, indent=2, default=str))
    return "\n".join(lines) + "\n"


def _plot_equity_curve(result: BacktestResult, png_path: Path) -> None:
    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(10, 6), sharex=True, gridspec_kw={"height_ratios": [3, 1]}
    )
    if result.equity_curve:
        xs = [p.ts for p in result.equity_curve]
        eq = np.array([p.equity_usd for p in result.equity_curve], dtype=np.float64)
        peak = np.maximum.accumulate(eq)
        dd = np.where(peak > 0.0, -100.0 * (peak - eq) / peak, 0.0)
        ax1.plot(xs, eq, linewidth=1.4, color="#1f77b4", label="Equity (USD)")
        ax1.set_ylabel("Equity (USD)")
        ax1.set_title(f"{result.strategy_name} | {result.profile_id} | {result.timeframe}")
        ax1.grid(True, alpha=0.3)
        ax1.legend(loc="upper left")
        ax2.fill_between(xs, dd, 0.0, color="#d62728", alpha=0.35)
        ax2.set_ylabel("Drawdown (%)")
        ax2.grid(True, alpha=0.3)
    else:
        ax1.set_title(f"{result.strategy_name} (no bars)")
    fig.tight_layout()
    fig.savefig(png_path, dpi=130)
    plt.close(fig)

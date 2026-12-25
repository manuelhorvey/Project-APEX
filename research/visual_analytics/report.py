"""Markdown performance summary linking charts and backing tables."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from visual_analytics.constants import (
    DSR_PASS_BAR,
    NO_PERFORMANCE_CLAIM,
    REPORT_FILENAME,
)
from visual_analytics.hashes import atomic_write_text
from visual_analytics.ingest import baseline_runs
from visual_analytics.tables import losing_strategy_rows, strategy_summary_rows
from visual_analytics.types import StudyBundle


def write_report(
    output_dir: Path,
    *,
    bundle: StudyBundle,
    chart_ids: list[str],
    csv_stems: list[str],
    provenance: dict[str, Any],
    matplotlib_note: str,
) -> Path:
    """Write ``performance/SUMMARY.md``."""
    output_dir.mkdir(parents=True, exist_ok=True)
    baseline = baseline_runs(bundle)
    summary = strategy_summary_rows(bundle, baseline)
    losing = [row for row in losing_strategy_rows(baseline) if row.get("losing")]
    lines = [
        "# APEX visual analytics summary",
        "",
        NO_PERFORMANCE_CLAIM,
        "",
        "## Provenance",
        "",
        f"- Source label: `{bundle.source_label}`",
        f"- Manifest: `{bundle.manifest_path}`",
        f"- Manifest SHA-256: `{bundle.manifest_sha256}`",
        f"- Git commit: `{provenance.get('git_commit')}`",
        f"- Command: `{provenance.get('command')}`",
        f"- Timestamp: `{provenance.get('timestamp')}`",
        f"- Date range: `{bundle.date_start or 'unavailable'}` to "
        f"`{bundle.date_end or 'unavailable'}`",
        f"- Cost assumption: {bundle.cost_assumption}",
        f"- Matplotlib: {matplotlib_note}",
        f"- DSR pass bar: `{DSR_PASS_BAR}` (Sharpe is never used alone)",
        "",
        "## Missing data",
        "",
    ]
    if bundle.missing_run_ids:
        lines.append(
            f"{len(bundle.missing_run_ids)} manifest runs had no readable checkpoint."
        )
        for run_id in bundle.missing_run_ids:
            lines.append(f"- `{run_id}`")
    else:
        lines.append("No missing checkpoints were recorded.")
    lines.extend(["", "## Strategy summary (losing strategies retained)", ""])
    lines.append(
        "| Strategy | Symbol | TF | Trades | Gross R | Net R | Max DD % | "
        "Sharpe | Sortino | PF | Expectancy R | DSR | Gate | Losing |"
    )
    lines.append(
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | "
        "| ---: | ---: | ---: | ---: | --- | --- |"
    )
    for row in summary:
        lines.append(
            "| {strategy_id} | {symbol} | {timeframe} | {trade_count} | "
            "{gross_r_total} | {net_r_total} | {max_drawdown_pct} | "
            "{sharpe_ratio} | {sortino_ratio} | {profit_factor} | "
            "{expectancy_r} | {dsr} | {gate} | {losing} |".format(
                **{key: _md(row.get(key)) for key in row}
            )
        )
    lines.extend(["", "## Losing strategies", ""])
    if losing:
        for row in losing:
            lines.append(f"- `{row['strategy_id']}` net R `{row.get('net_r_total')}`")
    else:
        lines.append(
            "No baseline strategy in the supplied artefacts has negative net R. "
            "The losing-strategy table is still written and is never filtered out."
        )
    lines.extend(["", "## Charts", ""])
    if chart_ids:
        for chart_id in chart_ids:
            lines.append(
                f"- [{chart_id}](../visualizations/{chart_id}.png) / "
                f"[SVG](../visualizations/{chart_id}.svg)"
            )
    else:
        lines.append("PNG/SVG charts were not generated.")
    lines.extend(["", "## Backing tables", ""])
    for stem in csv_stems:
        lines.append(f"- [{stem}.csv](../data/{stem}.csv)")
    lines.extend(
        [
            "",
            "## Dashboard",
            "",
            "- [Interactive dashboard](../dashboards/index.html)",
            "",
            "## Notes",
            "",
        ]
    )
    for note in bundle.notes:
        lines.append(f"- {note}")
    if bundle.dual_run is not None:
        lines.append("- Optional dual-run artefacts were ingested.")
    if bundle.portfolio_input is not None:
        lines.append("- Optional portfolio JSON/CSV was ingested.")
    lines.append("")
    path = output_dir / REPORT_FILENAME
    atomic_write_text(path, "\n".join(lines))
    return path


def _md(value: object) -> str:
    if value is None:
        return ""
    return str(value)

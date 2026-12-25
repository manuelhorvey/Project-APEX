"""Self-contained interactive HTML dashboard with provenance and filters."""

from __future__ import annotations

import csv
import html
from pathlib import Path
from typing import Any

from visual_analytics.constants import (
    DASHBOARD_FILENAME,
    DSR_PASS_BAR,
    NO_PERFORMANCE_CLAIM,
)
from visual_analytics.hashes import atomic_write_text
from visual_analytics.types import StudyBundle


def write_dashboard(
    output_dir: Path,
    *,
    bundle: StudyBundle,
    chart_files: list[str],
    csv_dir: Path,
    provenance: dict[str, Any],
) -> Path:
    """Write ``dashboards/index.html`` and return its path."""
    output_dir.mkdir(parents=True, exist_ok=True)
    tables = _load_tables(csv_dir)
    body = _render_html(
        bundle=bundle,
        chart_files=chart_files,
        tables=tables,
        provenance=provenance,
        charts_dir=output_dir.parent / "visualizations",
        dashboard_dir=output_dir,
    )
    path = output_dir / DASHBOARD_FILENAME
    atomic_write_text(path, body)
    return path


def _load_tables(csv_dir: Path) -> dict[str, list[dict[str, str]]]:
    tables: dict[str, list[dict[str, str]]] = {}
    if not csv_dir.is_dir():
        return tables
    for path in sorted(csv_dir.glob("*.csv")):
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            tables[path.stem] = [
                {str(key): str(value) for key, value in row.items()} for row in reader
            ]
    return tables


def _render_html(
    *,
    bundle: StudyBundle,
    chart_files: list[str],
    tables: dict[str, list[dict[str, str]]],
    provenance: dict[str, Any],
    charts_dir: Path,
    dashboard_dir: Path,
) -> str:
    chart_blocks = []
    for name in chart_files:
        if not name.endswith(".png"):
            continue
        rel = Path("..") / "visualizations" / name
        chart_blocks.append(
            "<figure>"
            f"<img src='{html.escape(rel.as_posix())}' alt='{html.escape(name)}'/>"
            f"<figcaption>{html.escape(name)}</figcaption>"
            "</figure>"
        )
        _ = charts_dir, dashboard_dir
    summary_rows = tables.get("strategy_summary") or []
    heatmap_rows = tables.get("tm162_heatmap") or []
    losing_rows = tables.get("losing_strategies") or []
    portfolio_rows = tables.get("portfolio_comparison") or []
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <title>APEX visual analytics dashboard</title>
  <style>
    body {{ font-family: sans-serif; margin: 1.5rem; color: #101828; }}
    .banner {{ background: #f2f4f7; border: 1px solid #d0d5dd; padding: 1rem; }}
    .warn {{ color: #8a1c1c; }}
    table {{
      border-collapse: collapse; width: 100%;
      margin: 1rem 0; font-size: 0.9rem;
    }}
    th, td {{ border: 1px solid #d0d5dd; padding: 0.35rem 0.5rem; text-align: left; }}
    th {{ background: #f9fafb; }}
    img {{ max-width: 100%; height: auto; border: 1px solid #eaecf0; }}
    .filters {{ display: flex; gap: 1rem; flex-wrap: wrap; margin: 1rem 0; }}
    .losing {{ background: #fef3f2; }}
  </style>
</head>
<body>
  <h1>APEX visual quantitative analytics</h1>
  <section class="banner">
    <strong>Provenance</strong>
    <ul>
      <li>Source label: <code>{html.escape(bundle.source_label)}</code></li>
      <li>Manifest SHA-256: <code>{html.escape(bundle.manifest_sha256)}</code></li>
      <li>Git commit: <code>{
        html.escape(str(provenance.get("git_commit") or "unknown"))
    }</code></li>
      <li>Command: <code>{html.escape(str(provenance.get("command") or ""))}</code></li>
      <li>Timestamp: <code>{
        html.escape(str(provenance.get("timestamp") or ""))
    }</code></li>
      <li>DSR gate: <code>{DSR_PASS_BAR:.2f}</code> (Sharpe is never used alone)</li>
    </ul>
    <p class="warn">{html.escape(NO_PERFORMANCE_CLAIM)}</p>
    <p>Losing strategies are retained in every table and chart. Missing checkpoints
    are annotated; scales are not distorted to hide gaps.</p>
  </section>
  <div class="filters">
    <label>Strategy filter
      <input id="strategyFilter" type="text" placeholder="strategy id"/>
    </label>
    <label>Gate filter
      <select id="gateFilter">
        <option value="">all</option>
        <option>PASS</option>
        <option>FAIL</option>
        <option>BASELINE</option>
        <option>INSUFFICIENT_TRADES</option>
      </select>
    </label>
    <label>Show losing only
      <input id="losingOnly" type="checkbox"/>
    </label>
  </div>
  <h2>Strategy summary (includes losing strategies)</h2>
  {_table_html("strategy_summary", summary_rows, losing_key="losing")}
  <h2>Losing strategies retained</h2>
  {_table_html("losing_strategies", losing_rows, losing_key="losing")}
  <h2>162-run heatmap table</h2>
  {_table_html("tm162_heatmap", heatmap_rows)}
  <h2>Portfolio comparison</h2>
  {_table_html("portfolio_comparison", portfolio_rows)}
  <h2>Charts</h2>
  {
        "".join(chart_blocks)
        if chart_blocks
        else "<p class='warn'>PNG charts were not generated.</p>"
    }
  <script>
    function applyFilters() {{
      const strategy = document.getElementById("strategyFilter").value.toLowerCase();
      const gate = document.getElementById("gateFilter").value;
      const losingOnly = document.getElementById("losingOnly").checked;
      document.querySelectorAll("table.data tbody tr").forEach((row) => {{
        const text = row.textContent.toLowerCase();
        const rowGate = row.getAttribute("data-gate") || "";
        const losing = row.getAttribute("data-losing") === "true";
        const strategyOk = !strategy || text.includes(strategy);
        const gateOk = !gate || rowGate === gate || rowGate === "";
        const losingOk = !losingOnly || losing;
        row.style.display = strategyOk && gateOk && losingOk ? "" : "none";
      }});
    }}
    document.getElementById("strategyFilter").addEventListener("input", applyFilters);
    document.getElementById("gateFilter").addEventListener("change", applyFilters);
    document.getElementById("losingOnly").addEventListener("change", applyFilters);
  </script>
</body>
</html>
"""


def _table_html(
    table_id: str,
    rows: list[dict[str, str]],
    *,
    losing_key: str | None = None,
) -> str:
    if not rows:
        return f"<p class='warn'>Table {html.escape(table_id)} has no rows.</p>"
    headers = list(rows[0].keys())
    head = "".join(f"<th>{html.escape(name)}</th>" for name in headers)
    body_rows = []
    for row in rows:
        losing = losing_key is not None and row.get(losing_key) == "true"
        gate = row.get("gate", "")
        klass = "losing" if losing else ""
        cells = "".join(
            f"<td>{html.escape(row.get(name, ''))}</td>" for name in headers
        )
        body_rows.append(
            f"<tr class='{klass}' data-gate='{html.escape(gate)}' "
            f"data-losing='{'true' if losing else 'false'}'>{cells}</tr>"
        )
    return (
        f"<table class='data' id='{html.escape(table_id)}'>"
        f"<thead><tr>{head}</tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody></table>"
    )

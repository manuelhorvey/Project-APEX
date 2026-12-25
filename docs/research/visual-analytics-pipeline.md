# Visual quantitative analytics pipeline

This note documents `research/visual_analytics/`. The pipeline reads **recorded**
APEX experiment outputs and writes reproducible charts, tables, a dashboard, and
a hashed manifest. It does **not** authorise live execution, does **not** set
`performance_claim`, and does **not** invent performance figures.

## Scope

Inputs:

- Trade-management 162-run `preregistered_manifest.json` plus per-run
  checkpoints under `--tm-dir/checkpoints/`
- Optional `study_summary.json` from the same harness output directory
- Optional dual-run JSON/CSV (`--dual-run-dir`)
- Optional portfolio JSON/CSV (`--portfolio`)

Outputs under `--output-dir`:

| Path | Contents |
| --- | --- |
| `visualizations/` | High-resolution PNG and SVG charts (`matplotlib` Agg) |
| `dashboards/index.html` | Self-contained dashboard with provenance banner, filters, losing strategies |
| `performance/SUMMARY.md` | Markdown report linking every chart and table |
| `data/*.csv` | Machine-readable backing table for every chart |
| `visual_manifest.json` | Source manifest SHA-256, git commit, command, timestamp, artefact hashes |

If `matplotlib` is not installed, CSV, HTML, Markdown, and the manifest are
still written. PNG/SVG generation is skipped and the gap is recorded. Install
charts with the optional extra `visual` (`matplotlib`).

## CLI

`research/` must be on `PYTHONPATH`:

```bash
PYTHONPATH=research uv run --extra visual python -m visual_analytics \
  --tm-dir /path/to/tm162-output \
  --manifest research/trade_management/preregistered_manifest.json \
  --output-dir /path/to/visual-output
```

Optional flags: `--dual-run-dir`, `--portfolio`, `--timestamp` (fixed UTC stamp
for reproducible manifests).

The committed 162-run tree in Git is the pre-registration only. Recorded
checkpoints are produced by the harness and are not stored as binary chart
artefacts in this repository.

## Chart coverage

- Equity and profitability: cumulative net R, gross vs net bars, baseline vs
  cost-impacted comparison, return distribution
- Drawdown: unsmoothed underwater curves, max drawdown comparison, loss vs
  initial risk
- Risk-adjusted: Sharpe, Sortino, profit factor, expectancy, and DSR with the
  **0.95** gate drawn explicitly (Sharpe is never used alone)
- Execution friction: gross R, net R, and total cost R by strategy / instrument
  / timeframe
- 162-run heatmaps: OOS net R delta vs baseline, DSR, max DD delta, gate labels
  `PASS` / `FAIL` / `BASELINE` / `INSUFFICIENT_TRADES`
- Portfolio: strategy correlation plus equal-weight, volatility-targeted,
  inverse-vol / risk-parity, and drawdown-aware overlays under the charter
  constraints (USD 500 reference, 1% risk, max 4 positions, 2% open risk,
  2.5% daily drawdown ceiling)

## Chart quality (Part III)

Every chart includes an informative title, labelled axes and units, date range,
strategy/instrument/timeframe identifier, execution-cost assumption, gross vs
net distinction, a legend where needed, and an explicit missing-data
annotation. Drawdowns are not smoothed. Scales are not clipped to hide losses.
Losing strategies are never omitted from tables, dashboards, or comparison
charts.

## Integrity

- Unit tests use fixtures labelled `synthetic_test_fixture`. Those fixtures are
  not market results.
- Missing checkpoints remain visible as missing cells.
- `visual_manifest.json` records SHA-256 hashes of every generated chart, CSV,
  HTML, and Markdown file.
- Live and demo broker execution stay hard-locked. This package never places
  orders.

## Tests

```bash
# Default CI environment: tables, HTML, and manifest; charts skip cleanly
uv run pytest tests/research/test_visual_analytics.py

# Chart generation path
uv run --extra visual pytest tests/research/test_visual_analytics.py
```

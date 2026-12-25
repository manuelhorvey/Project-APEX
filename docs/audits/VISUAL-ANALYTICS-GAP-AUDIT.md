# Visual Analytics Gap Audit (Part I)

| Field | Value |
| --- | --- |
| Programme | Project APEX Visual Analytics Gap Audit |
| Deliverable | Part I — Visual Analytics Gap Audit |
| Audit pin | `origin/develop` at `fb6e8707c11cb2064d917b7de422c0822bb8d1d8` |
| Pin subject | `docs(audit): add Deliverables A and B independent system audit and readiness scorecard (#33)` |
| Audit date | 2026-12-25 (UTC) |
| Scope | Read-only inspection of `src/apex/`, `research/`, `docs/`, `pyproject.toml`, `research/live/pyproject.toml`, and `research/gate3/` |
| Companion | [`docs/research/PART4-STRATEGY-LEAD-VERIFICATION.md`](../research/PART4-STRATEGY-LEAD-VERIFICATION.md) |

This audit records what the pinned tree actually contains. It does not generate new charts, does not re-run Gate 3/3B/3C backtests, and does not treat an installed plotting library as evidence that charts exist. Historical parquet and derived equity parquet files are gitignored; this VM had no Exness parquet tree, so plot scripts that require those files were not re-executed.

No strategy is validated by this audit. Live and demo broker execution remain hard-locked.

---

## 1. Executive findings

| Question | Finding |
| --- | --- |
| Do charts already exist? | Yes. **23** PNG files are tracked in Git, all under `research/gate3/`, `research/gate3b/`, and `research/gate3c/`. |
| Are those charts wired into later APEX programme reports? | No. `docs/` contains **zero** Markdown image embeds and **zero** `.png` references. |
| Do later programme reports contain only numerical summaries / tables? | Yes for `docs/audits/`, `docs/research/DELIVERABLE-*.md`, `docs/engineering/streams/exec-simulation-report.md`, `docs/status/`, `HANDOVER.md`, and `README.md`. |
| Is chart generation implemented in production `src/apex/`? | No. Root `pyproject.toml` does not depend on matplotlib, plotly, seaborn, altair, or bokeh. |
| Do `tm-162`, dual-run, and Gate 3 outputs contain Part II inputs? | Gate 3/3C committed JSON includes some equity, trade, cost, and regime fields. `tm-162` committed state is a 0/162 manifest with no results. Dual-run committed state is harness code only. |
| Do dashboards exist? | No. Zero `.ipynb` and zero `.html` files are tracked. |
| Why did prior APEX reports lack graphs? | Production and later programme reporting never implemented a visualization layer. Gate 3 research charts stayed inside specialist folders and were not carried into `docs/`. |

---

## 2. Charts that already exist

`git ls-files '*.png'` returns **23** files. All are research artefacts. None live under `src/apex/`, `docs/`, `research/trade_management/`, `research/dual_run/`, or `research/live/`.

| Path | Bytes | Producing script |
| --- | ---: | --- |
| `research/gate3/strategies/A-trend/fig1_t02_d1_equity_and_dr04.png` | 312370 | `research/gate3/strategies/A-trend/make_plots.py` |
| `research/gate3/strategies/A-trend/fig2_t02_single_instrument_contrib.png` | 95441 | same |
| `research/gate3/strategies/A-trend/fig3_t09_btc_donchian_equity.png` | 265077 | same |
| `research/gate3/strategies/D-regime/plots/equity_d1_swing.png` | 511781 | `research/gate3/strategies/D-regime/generate_plots.py` |
| `research/gate3/strategies/D-regime/plots/equity_h4_h1_cent.png` | 521199 | same |
| `research/gate3/strategies/D-regime/plots/regime_comparison_summary.png` | 153711 | same |
| `research/gate3b/btc/fig1_btc_nominated_equity.png` | 174199 | `research/gate3b/btc/make_plots.py` |
| `research/gate3b/btc/fig2_btc_family_sharpe_cent.png` | 63623 | same |
| `research/gate3b/energy/fig1_energy_oos_heatmap.png` | 276922 | `research/gate3b/energy/make_plots.py` |
| `research/gate3b/energy/fig2_energy_equity_curves.png` | 365758 | same |
| `research/gate3b/energy/fig3_energy_feasibility_and_costs.png` | 102722 | same |
| `research/gate3b/fx-crosses/charts/fxx_oos_sharpe_heatmap.png` | 162495 | `research/gate3b/fx-crosses/make_charts.py` |
| `research/gate3b/fx-crosses/charts/fxx_cost_stress_decay.png` | 214746 | same |
| `research/gate3b/fx-crosses/charts/fxx_oos_vs_holdout.png` | 122999 | same |
| `research/gate3b/fx-majors/charts/cell_oos_vs_holdout.png` | 263908 | `research/gate3b/fx-majors/code/make_charts.py` |
| `research/gate3b/fx-majors/charts/nominated_oos_vs_holdout_scatter.png` | 93975 | same |
| `research/gate3b/fx-majors/charts/cost_sensitivity.png` | 167863 | same |
| `research/gate3b/metals/plots/metals_feasibility_and_sharpe_heatmap.png` | 176829 | `research/gate3b/metals/make_plots.py` |
| `research/gate3b/metals/plots/metals_gsr_filter_impact.png` | 127563 | same |
| `research/gate3b/metals/plots/metals_holdout_equity_curves.png` | 308641 | same |
| `research/gate3c/selection/plots/01_equity_curves_cent.png` | 581837 | `research/gate3c/selection/stage3_make_plots.py` |
| `research/gate3c/selection/plots/02_method_comparison_and_pbo.png` | 159614 | same |
| `research/gate3c/selection/plots/03_selected_timeline_cent.png` | 468205 | same |

These files are versioned research outputs. They are not a production reporting surface.

---

## 3. Charts generated by scripts but not displayed or not wired into reports

### 3.1 Research reports that mention PNG files without embedding them

Only `research/gate3b/fx-crosses/report.md` embeds images with Markdown `![...](...)` syntax:

```108:110:research/gate3b/fx-crosses/report.md
![OOS Sharpe Heatmap](charts/fxx_oos_sharpe_heatmap.png)
![Cost Stress Decay 1.0x to 2.5x](charts/fxx_cost_stress_decay.png)
![OOS vs Locked Holdout 2025-2026](charts/fxx_oos_vs_holdout.png)
```

The following reports list chart filenames as artefacts and do **not** embed the images:

| Report | How charts are referenced |
| --- | --- |
| `research/gate3/strategies/A-trend/report.md` §6 | Filename list: `fig1_...png`, `fig2_...png`, `fig3_...png` |
| `research/gate3/strategies/D-regime/report.md` | Filename list under plots |
| `research/gate3b/btc/report.md` §11 | `fig1_btc_nominated_equity.png`, `fig2_btc_family_sharpe_cent.png` |
| `research/gate3b/energy/report.md` | Filename list |
| `research/gate3b/fx-majors/report.md` | Filename list under `charts/` |
| `research/gate3b/metals/report.md` §6 | Filename list under `plots/` |
| `research/gate3c/selection/report.md` §8 | Filename list; body text also names `plots/03_selected_timeline_cent.png` |

A reader of those Markdown files sees tables and prose. The PNG files exist beside the reports, but they are not displayed unless the reader opens the image files separately.

### 3.2 Harness reporting that writes PNGs at run time, with no committed run outputs

`research/gate3/harness/src/apexbt/reporting.py` implements `save_run_report()`, which writes JSON, Markdown, and `{stem}_equity.png` (equity curve plus underwater drawdown). Callers include:

- `research/gate3/harness/scripts/run_t01_demo.py`
- `research/gate3/harness/tests/test_validation.py` (asserts the PNG exists and is larger than 1000 bytes)

No `*_equity.png` produced by `save_run_report()` is tracked in Git. The capability exists in the frozen Gate 3 harness; committed Gate 3 specialist reports used separate specialist plot scripts instead.

### 3.3 Plot scripts whose required inputs are not in Git

`research/gate3b/btc/make_plots.py` loads `results/eq_*.parquet` equity series. `.gitignore` excludes `*.parquet` except three harness fixtures. `git ls-files '*.parquet'` returns only:

- `research/gate3/harness/tests/fixtures/EURUSD_D1.parquet`
- `research/gate3/harness/tests/fixtures/USDJPY_D1.parquet`
- `research/gate3/harness/tests/fixtures/XAUUSD_D1.parquet`

The BTC equity parquet files named in `research/gate3b/btc/report.md` §11 are therefore **not reproducible from Git alone**. The committed PNG files remain as historical renders.

### 3.4 Later programme reports with no chart wiring

`docs/` Markdown files contain no `![...](...)` image embeds. That includes:

- `docs/audits/DELIVERABLE-A-INDEPENDENT-SYSTEM-AUDIT.md`
- `docs/audits/DELIVERABLE-B-READINESS-SCORECARD.md`
- `docs/audits/PHASE8-SECURITY-RISK-RELIABILITY-AUDIT.md`
- `docs/research/DELIVERABLE-C-STRATEGY-CATALOGUE.md`
- `docs/research/DELIVERABLE-D-INSTRUMENT-SUITABILITY-MATRIX.md`
- `docs/research/DELIVERABLE-E-ADAPTIVE-SELECTION-ARCHITECTURE.md`
- `docs/research/trade-management-162-runner.md`
- `docs/engineering/streams/exec-simulation-report.md`
- `docs/engineering/dual-run-harness.md`
- `docs/status/AUDIT-2026-12-25.md`
- `HANDOVER.md`, `README.md`, `CHANGELOG.md`

---

## 4. Reports that contain only numerical summaries / Markdown tables

The following reports are numerical / tabular. They contain no embedded charts.

| Report | Content form |
| --- | --- |
| `research/gate3/strategies/B-carry/REPORT.md` | Markdown tables and prose; no `.png` references |
| `research/gate3/strategies/C-meanrev/REPORT.md` | Markdown tables and prose; no `.png` references |
| `research/gate3b/Z-audit/audit.md` | Audit tables; no `.png` references |
| `research/gate3b/fixes/REPORT.md` | Re-run tables; no `.png` references |
| `research/exness-crosscheck/REPORT.md` | Cross-check tables; no `.png` references |
| `research/live/forecasts/*.md` | Forecast-band tables |
| `research/live/reports/shadow_p1_p3_replay_parity.json` | JSON parity metrics |
| `docs/engineering/streams/exec-simulation-report.md` | WP-10 Sharpe / return / drawdown tables |
| `docs/audits/*.md` | Status tables |
| `docs/research/DELIVERABLE-C/D/E` | Catalogue and matrix tables |
| `research/registry/strategy_registry.md` | Lifecycle tables |

Gate 2 specialist reports under `research/reports/` are literature / evidence documents. They contain no chart generation and no PNG files.

`research/trade_management/summary.py` writes `STUDY_SUMMARY.md` and `study_summary.json`. Those files are not committed. The committed study state is `research/trade_management/preregistered_manifest.json` with `"completed_runs": 0` and `"status": "0/162"`.

`research/dual_run/artefacts.py` writes `DUAL_RUN_REPORT.md` as Markdown tables of parity metrics. No dual-run output directory is committed.

---

## 5. Where chart generation is implemented

Installed libraries are recorded separately from actual chart generation.

| Location | Plotting library declared? | Chart generation implemented? | Evidence |
| --- | --- | --- | --- |
| Root `pyproject.toml` / `src/apex/` | No matplotlib / plotly / seaborn / altair / bokeh | **No** | `pyproject.toml` dependencies are pydantic, pydantic-settings, pyyaml. Grep of `src/apex/**/*.py` finds no plotting imports. Root `uv.lock` has no `name = "matplotlib"` package. |
| `research/trade_management/` | No | **No** | Package writes JSON checkpoints and Markdown summaries only. |
| `research/dual_run/` | No | **No** | Harness writes JSON + Markdown parity artefacts. |
| `research/gate3/harness/` | **Yes.** `research/gate3/harness/pyproject.toml` requires `matplotlib>=3.8,<4.0` | **Yes, run-time only** | `apexbt.reporting.save_run_report()` writes equity/drawdown PNGs. No committed `*_equity.png` outputs. |
| `research/gate3/strategies/` | Uses matplotlib in specialist scripts | **Yes** | `A-trend/make_plots.py`, `D-regime/generate_plots.py`. B-carry and C-meanrev have no plot scripts and no PNGs. |
| `research/gate3b/` | Specialist scripts import matplotlib | **Yes** for btc, metals, fx-majors, fx-crosses, energy | Plot scripts listed in §2. `research/gate3b/fixes/` and `Z-audit/` have no charts. |
| `research/gate3c/selection/` | `stage3_make_plots.py` imports matplotlib | **Yes** | Three committed PNGs. |
| `research/live/` (`apexlive`) | Direct dependencies do **not** include matplotlib. `research/live/pyproject.toml` has a mypy override for `matplotlib.*`. matplotlib appears in `research/live/uv.lock` because `apexlive` depends on editable `apexbt`. | **No** live-engine chart generation | Grep of `research/live/**/*.py` finds no `savefig` / `pyplot` usage. |
| `research/live/pyproject.toml` | matplotlib is **not** a declared direct dependency | n/a | Installed only transitively via `apexbt`. |

Conclusion: matplotlib is installed in the Gate 3 harness environment and, transitively, in the live-engine environment. That fact does not create charts in `src/apex/`, `research/trade_management/`, `research/dual_run/`, or `research/live/`.

---

## 6. Experiment outputs versus Part II visualization inputs

Part II visualizations need time-series, trade-level, cost, and regime fields. This section records what is present versus missing on the pin. No missing field is invented.

### 6.1 `tm-162` (`research/trade_management/`)

Committed state:

- `research/trade_management/preregistered_manifest.json`: 162 pre-registered runs, `"completed_runs": 0`, `"performance_claim": null`.
- No `checkpoints/`, `study_summary.json`, or `STUDY_SUMMARY.md` in Git.

Schema that a completed run **would** write (`research/trade_management/engine.py`, `metrics.py`, `docs/research/trade-management-162-runner.md`):

| Part II need | Present in harness schema? | Committed empirical values? |
| --- | --- | --- |
| Time series / equity curve | **Missing.** Metrics compound trade `net_r` internally; checkpoints do not store a bar-level or daily equity series. | No results committed |
| Trade-level | **Present in schema:** `trades[]` with `entry_ts`, `exit_ts`, `side`, `gross_r`, `net_r`, `cost_r`, `holding_bars`, `exit_reason`, `swap_usd`, `commission_usd`, `fills` | No results committed |
| Cost | **Present in schema:** `cost_profile`, `total_cost_r`, per-trade `cost_r` / `swap_usd` / `commission_usd` | No results committed |
| Regime | **Missing.** No regime label is written on trades or bars | n/a |

A box-run of 162/162 is cited in `docs/audits/DELIVERABLE-A-INDEPENDENT-SYSTEM-AUDIT.md` as evidence outside CI. Those checkpoint files are not in this tree and were not re-verified on this VM.

### 6.2 Dual-run (`research/dual_run/`)

Committed state: harness source only (`git ls-files research/dual_run`). `docs/engineering/dual-run-harness.md` states that the change delivers the harness, not 2025-to-present Exness dual-run results.

Schema (`research/dual_run/types.py`, `metrics.py`, `artefacts.py`):

| Part II need | Present in harness schema? | Committed empirical values? |
| --- | --- | --- |
| Time series | **Partial:** `BarCycle.equity_usd` per timestamp, plus signals / positions / fills | No dual-run output committed |
| Trade-level | **Partial:** `FillSnapshot` and `trade_count`; not a full closed-trade blotter with MAE/MFE | No |
| Cost | **Missing as a dedicated series.** Input bars may carry `spread`; parity metrics compare equity / fills / signals | No |
| Regime | **Missing** | n/a |

`research/live/reports/shadow_p1_p3_replay_parity.json` is a different Engine 02 comparison. It stores match rates, not plottable equity series.

### 6.3 Gate 3 / 3B / 3C

| Source | Time series | Trade-level | Cost | Regime |
| --- | --- | --- | --- | --- |
| `research/gate3/strategies/A-trend/results/t09_equity_curves.json` | **Present:** lists of `{ts, equity}` for T09 D1/H4 OOS and holdout | Not in this file | Not in this file | Not in this file |
| `research/gate3/strategies/A-trend/results/t09_btc.json` | Summary metrics by horizon | Trade counts in metrics | Costs appear in specialist tables | Not a regime series |
| `research/gate3b/btc/results/holdout_results.json` | Summary only | `trades` counts | `costs_usd`, `swaps_usd`, `cost1.5x` / `cost2.0x` | Not in this file |
| `research/gate3b/btc/results/regimes_dev.json` | No equity curve | No | No | **Present:** per-family development regime blocks |
| `research/gate3b/btc/results/eq_*.parquet` | Required by `make_plots.py` | n/a | n/a | n/a | **Not in Git** (parquet ignored) |
| `research/gate3c/selection/results/equity_curves_cent.json` | **Present:** `dates` + `daily_returns` per method | No | No | No |
| `research/gate3c/selection/results/components_cent.json` and `components_standard.json` | **Present:** `daily_dates`, `daily_returns` | **Present:** `trades[]` with `entry_ts`, `exit_ts`, `side`, `net_pnl_usd`, `costs_usd`, `swap_usd` | Per-trade `costs_usd` / `swap_usd` | No |
| `research/gate3c/selection/results/market_regimes.json` | Dates + buy-and-hold returns | No | No | **Present:** `regimes_causal` per instrument |
| Gate 3B metals / energy / FX JSON | Summary metrics; some files include `cost_stress` | Trade counts | Cost-stress Sharpe | Metals/BTC reports discuss regimes in prose; series availability varies by folder |
| WP-10 `docs/engineering/streams/exec-simulation-report.md` | Window-level Sharpe / return / DD | Trade counts and reject counts | Base vs stressed execution | No |

Part II can reuse committed Gate 3C component series and Gate 3 T09 equity JSON immediately. It cannot reconstruct BTC nominated equity curves from Git because those parquet inputs are absent. It cannot visualize `tm-162` or dual-run until those studies write committed, hashed outputs.

---

## 7. Dashboards, saved graphs, and reproducibility from run manifests

| Question | Finding | Evidence |
| --- | --- | --- |
| Do dashboards exist? | **No** | `git ls-files '*.html'` = 0; `git ls-files '*.ipynb'` = 0; no Streamlit/Dash/Gradio app in the tree |
| Are graph files saved and versioned? | **Partially.** 23 research PNGs are tracked. Harness `*_equity.png` outputs are not tracked. Later `docs/` reports save no graphs. |
| Are visualizations reproducible from stored run manifests? | **Partially, and only for some Gate 3/3C figures.** |

Reproducibility notes:

1. Gate 3C plots can be regenerated from committed JSON (`equity_curves_cent.json`, `selection_results.json`, `selected_timeline_cent.json`, `pbo_cscv.json`) by `research/gate3c/selection/stage3_make_plots.py`, provided matplotlib is installed in that research environment.
2. Gate 3 A-trend plots load committed JSON equity curves (`results/t09_equity_curves.json`, `results/d1_equity_curves.json`).
3. Gate 3B BTC plots require gitignored equity parquet files. The PNGs are stored; the inputs are not.
4. `apexbt.save_run_report()` is reproducible only when a caller supplies a `BacktestResult` from a live harness run. No such run directory is committed.
5. `tm-162` has a committed pre-registration manifest and SHA-256, but `"completed_runs": 0`. There is no result manifest from which to regenerate study charts.
6. Dual-run defines `dual_run_manifest.json` with input-file hashes, but no completed 2025-to-present run is committed.
7. Market parquet required to re-execute Gate 3/WP-10 studies is gitignored (`research/gate3/data/parquet/`, `*.parquet`). This VM had no `/workspace/apex-research/exness-data` tree.

---

## 8. Root cause: why prior APEX reports lacked graphs

The absence of graphs in later APEX programme reports is an implementation and wiring gap, not a missing plotting library in the research harness.

1. **Production never acquired a visualization layer.** Wave 2 `src/apex/` implements data, risk, execution simulation, runtime, and monitoring. Root `pyproject.toml` has no plotting dependency. No production module writes equity curves, trade blotters, or regime charts.

2. **Research visualization stayed inside Gate 3 specialist folders.** Matplotlib scripts and 23 PNGs were produced for Gate 3/3B/3C. Those artefacts were not imported into `docs/`, README status tables, handover, or the later independent audits.

3. **Most research reports treated charts as sidecar files.** Only the FX-crosses report embeds PNGs. Other specialist reports list filenames. A Markdown-only reading of the repository therefore looks graph-free even where PNGs exist on disk.

4. **Later programme deliverables were specified as numerical audits.** WP-10, Deliverables A–E, Phase 8, and the 2026-12-25 status audit report Sharpe, drawdown, DSR, and readiness tables. None of those documents include a chart requirement or a plotting step.

5. **The new experiment harnesses emit tables, not figures.** `research/trade_management/summary.py` and `research/dual_run/artefacts.py` write JSON and Markdown. Neither imports matplotlib. `tm-162` is still `0/162` in Git; dual-run has no committed empirical output.

6. **Some historical plot inputs are not in Git.** Equity parquet and market parquet are gitignored. Even a reader who finds `make_plots.py` cannot regenerate every committed PNG from the pinned tree alone.

7. **Library presence was never converted into a reporting contract.** `apexbt` depends on matplotlib and can write equity PNGs, and `apexlive` inherits matplotlib transitively. No CI job, CLI command, or `docs/` report requires those PNGs to be generated, hashed, or displayed.

The practical consequence for Part II: visualization work must add a reporting path that reads stored manifests and series, writes versioned figures, and embeds or links those figures from the programme reports. Reusing the existing Gate 3 PNGs is possible for historical research, but it does not cover `tm-162`, dual-run, WP-10 execution friction, or production runtime.

---

## 9. Out of scope for this deliverable

- No new charts were generated.
- `research/visual_analytics/` does not exist on this pin and was not created.
- `research/dual_run/` was inspected and not modified.
- `HANDOVER.md` and `docs/governance/task-registry.json` were not modified.
- No backtest was re-run; parquet required for WP-10 / Gate 3 reproduction is absent from this VM.

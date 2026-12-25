# Project APEX — Gate 3 Specialist C Report (Mean Reversion & Levels)

- **Task**: `APEX-G3-C` | **Folder**: `research/gate3/strategies/C-meanrev/`
- **Candidates Evaluated**: **R04** (FX cointegration pairs), **R09** (Bollinger / z-score FX reversion), **S01/S02** (Osler 2000 round-number S/R filter — FILTER ONLY)
- **Profiles Tested Side-by-Side**: `exness-standard` ($500 USD, 100k contract) & `exness-standard-cent` (50,000 USC = $500 USD, 1k contract), both with `ResearchOverrides(volume_step_fallback=0.01)` and fixed owner risk limits (1% risk/trade rounded down, min 1:2.5 net R:R where targets are used, max 4 positions, 2% aggregate open risk, 2.5% daily DD halt).
- **Development Period**: 2015-01-01 → 2024-12-31 (D1/H4), 2018-01-01 → 2024-12-31 (H1), 2022-01-01 → 2024-12-31 (M15 focused 7 majors).
- **Locked Holdout**: 2025-01-01 → 2026-11-13, evaluated **strictly ONCE** per nominated final configuration (max 3 per candidate) after all development work finished.
- **Total Trials Logged**: **5,694** (`trials_all.jsonl`: 3,472 R04/R09 dev + 2,204 S01/S02 dev + 18 one-shot holdout).

---

## 1. Executive Verdicts

| Candidate | Verdict | Primary Quantitative Evidence (OOS Walk-Forward + One-Shot Holdout) |
|---|---|---|
| **R04 — FX Cointegration Pairs** | **FAIL** | **Exness Standard**: untradeable on D1/H4 (0 trades, min-lot exceeds $2.50 leg risk budget); H1 OOS Sharpe **-0.624**, 27/174 orphan single-leg trades, 44.1% median hedge-ratio tracking error, holdout **-0.552**. **Exness Standard Cent**: fixes H1 orphans, but 0.01-lot rounding still causes **36.8%–91.7% median (261%–782% p95)** hedge-ratio tracking error; OOS Sharpe **+0.086** (H4, collapses to **-0.096** at 1.5x spread) and **+0.245** (H1, DSR **0.003**, swaps **-$8.19**), and **H1 holdout collapsed to -1.180 (-7.25%, PF 0.32)**. |
| **R09 — Bollinger / Z-Score FX Reversion** | **FAIL** | **Negative across every compliant 1:2.5 net R:R geometry (`mean_target`, `ext_1p5`, `atr_stop`), both profiles, and all horizons**: OOS Sharpe **-0.108** (D1 Std), **+0.083** (D1 Cent, PF 0.87, DSR 0.001, swaps -$42.78), **-0.743 / -0.991** (H4), **-2.825 / -2.083** (H1), **-3.298 / -3.074** (M15). **Holdout negative in all 6 cells**: D1 **-0.455 / -0.892**, H4 **-1.129 / -0.692**, H1 **-2.499 / -2.380**. Non-compliant `z=0` ablation proves intraday reversion is already negative *before* 1:2.5 R:R (H4 Cent net -$290.9, H1 Cent net -$499.0), while D1 Cent has only a weak unconstrained edge (+0.209 Sharpe) that 1:2.5 R:R compresses to noise (+0.083). |
| **S01/S02 — Round-Number S/R Filter (Osler 2000)** | **FAIL** | **No positive alpha added to either R09 or T01.** On deeply losing base runs (H4/H1/M15 R09), rejecting 68%–98% of trades mechanically slows the bleed (yielding a spurious positive `dSh` vs a -3.7 Sharpe base), yet every filtered equity curve remains deeply negative (H1 **-1.88 / -1.71**, M15 **-2.70 / -2.41**). On the one slightly positive dev base (**D1 Cent R09**: +0.146), S01/S02 **degraded** OOS Sharpe to **-0.076** (`SPA=1.000`). On **T01 TSMOM**, S01/S02 produced no significant gain on any horizon (H4/H1 often worse) and **degraded** profitable D1 Cent T01 holdout from **+0.630 to +0.351**. |

---

## 2. Data, Spread Joins, Swaps & Harness Audit

- **Universe & Broker Fail-Closed Coverage**: Both Exness profiles define **15 FX pairs** (`AUDCAD, AUDJPY, AUDUSD, CHFJPY, EURGBP, EURJPY, EURUSD, GBPCHF, GBPJPY, GBPUSD, NZDJPY, NZDUSD, USDCAD, USDCHF, USDJPY`). The remaining 13 of the 28 HistData FX crosses (`AUDCHF, AUDNZD, CADCHF, CADJPY, EURAUD, EURCAD, EURCHF, EURNZD, GBPAUD, GBPCAD, GBPNZD, NZDCAD, NZDCHF`) are `NOT_OFFERED` in the Exness profiles and fail closed.
- **Spread Files Joined on `ts`**:
  - **7 FX Majors** (`AUDUSD, EURUSD, GBPUSD, NZDUSD, USDCAD, USDCHF, USDJPY`): **100.0% coverage** from separate tick-derived spread Parquet files (`research/gate3/data/parquet/spreads/`, `spread_mean` column) on M15, H1, and D1; for H4 (no standalone H4 spread file), H1 `spread_mean` was aggregated to 4-hour UTC buckets (`ts.dt.floor("4h")`) with 100.0% coverage. Median D1 tick spreads: EURUSD 0.35 pips, USDJPY 0.55 pips, GBPUSD 0.92 pips, AUDUSD 0.95 pips, USDCHF 0.99 pips, NZDUSD 1.06 pips, USDCAD 1.12 pips.
  - **8 Offered Crosses** (`AUDCAD, AUDJPY, CHFJPY, EURGBP, EURJPY, GBPCHF, GBPJPY, NZDJPY`): no separate spread sidecar files exist; fell back to `CostConfig.default_spread_price_units` (Gate 2 Specialist E table).
- **Swaps**: Modeled for all 15 FX pairs using `SwapRateConfig(mode="rate_diff", broker_markup_annual=0.015)` with strictly causal 2015–2024 development-period mean rates from `CARRY_3M_DIFF.parquet` and Wednesday triple swap.
- **Causality & Harness Timestamp Bug Audit** (see `HARNESS_ISSUES.md`):
  - All 6 strategy configurations passed `verify_no_lookahead()` (`ok=True`).
  - Audited the known `_SymbolArrays` `datetime64[us, UTC]` vs `datetime64[ns, UTC]` bug: raw spread sidecars are `datetime64[us, UTC]` while HistData OHLC is `datetime64[ns, UTC]`. Because `common.py` merges `spread_mean` onto the `ns` HistData frame and explicitly enforces `.dt.as_unit("ns")`, **zero 1970 timestamp corruption occurred** in any Specialist C run (verified: `int64[0] = 1420149600000000000` = 2015-01-01 22:00 UTC).

---

## 3. Candidate 1: R04 — FX Cointegration Pairs

### 3.1 Setup & Pairs
- **6 Offered Economically Linked Pairs**: `AUDUSD/NZDUSD`, `EURUSD/GBPUSD`, `AUDJPY/NZDJPY`, `EURJPY/GBPJPY`, `EURUSD/USDCHF` (inverse), `AUDCAD/USDCAD`.
- **Unoffered Pairs Diagnostic** (HistData D1 2015–2024, 2,350 rolling 250d windows): `AUDCAD/NZDCAD` and `EURCHF/USDCHF` are `NOT_OFFERED` on Exness profiles (fail-closed) and pass the 5% Engle-Granger cointegration screen in only **2.89%** and **7.62%** of windows respectively.
- **Note on JPY Cross Skips**: Because `USDJPY` was not in the 11-symbol `PAIR_SYMS` subset, JPY-quoted legs triggered `MISSING_FX_RATE` skips in the harness (86–120 skips on H4/H1); all non-JPY pairs executed cleanly and fully exposed the structural lot-granularity failure.

### 3.2 Walk-Forward OOS Results (Development 2015–2024)

| Horizon | Profile | OOS Sharpe | Sortino | Calmar | CAGR | Max DD | PF | Expectancy | Win Rate | Trades | Swap ($) | MC DD p95 | Boot 95% CI | DSR | SPA vs Flat | SPA vs T03 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|
| **D1** | Standard | 0.000 | 0.000 | 0.000 | 0.00% | 0.00% | 0.00 | $0.00 | 0.0% | 0 | $0.00 | 0.0% | [0.00, 0.00] | 0.004 | 1.000 | 0.298 |
| **D1** | Cent | 0.000 | 0.000 | 0.000 | 0.00% | 0.00% | 0.00 | $0.00 | 0.0% | 0 | $0.00 | 0.0% | [0.00, 0.00] | 0.002 | 1.000 | 0.044 |
| **H4** | Standard | 0.000 | 0.000 | 0.000 | 0.00% | 0.00% | 0.00 | $0.00 | 0.0% | 0 | $0.00 | 0.0% | [0.00, 0.00] | 0.001 | 1.000 | 0.040 |
| **H4** | Cent | +0.086 | +0.023 | +0.054 | +0.13% | 2.44% | 1.01 | +$0.02 | 41.4% | 58 | -$4.77 | 7.2% | [-0.55, +0.68] | 0.002 | 0.372 | 0.010 |
| **H1** | Standard | -0.624 | -0.116 | -0.161 | -1.27% | 7.88% | 0.58 | -$0.62 | 23.3% | 73 | -$3.02 | 13.1% | [-1.40, +0.11] | 0.000 | 1.000 | 0.022 |
| **H1** | Cent | +0.245 | +0.081 | +0.136 | +0.85% | 6.23% | 0.92 | -$0.13 | 29.9% | 157 | -$8.19 | 16.2% | [-0.50, +1.00] | 0.003 | 0.270 | 0.022 |

*(D1 OOS had 0 trades because `run_walk_forward` passes 126-bar OOS slices without warmup prefix when `coint_window=250` is selected IS; full 10y D1 dev `param_sensitivity` produced only 8 trades max on Cent, +2.50% total over 10 years, and 0 trades on Standard.)*

### 3.3 Hedge-Ratio Rounding Tracking Error, Orphan Legs & Cost Stress

| Horizon | Profile | Pair Signals | Orphan Single-Leg | Median Hedge-Ratio Error | p95 Hedge-Ratio Error | Dev Sharpe (1.0x / 1.5x / 2.0x) |
|---|---|---:|---:|---:|---:|---|
| **D1** | Standard | 25 | 0 (all skipped) | N/A | N/A | 0.00 / 0.00 / 0.00 |
| **D1** | Cent | 7 | 0 | **91.73%** | **261.26%** | +0.44 / +0.44 / +0.44 (tiny n=7) |
| **H4** | Standard | 215 | 1 (214 skipped) | N/A | N/A | 0.00 / 0.00 / 0.00 |
| **H4** | Cent | 131 | 1 | **36.78%** | **782.38%** | +0.05 / **-0.10** / -0.21 |
| **H1** | Standard | 174 | **27 (15.5%)** | **44.08%** | **238.92%** | -0.30 / -0.33 / -0.36 |
| **H1** | Cent | 111 | 0 | **41.33%** | **324.61%** | +0.34 / +0.33 / +0.32 |

### 3.4 One-Shot Locked Holdout (2025-01-01 → 2026-11-13)
- **R04_D1**: Standard 0 trades; Cent 0 trades.
- **R04_H4**: Standard 0 trades; Cent Sharpe **+0.338** (+1.85% total, DD 2.59%, 32 trades, PF 1.19, swap -$3.64 — <1% annualized, non-viable after dev H4 failed 1.5x cost stress).
- **R04_H1**: Standard Sharpe **-0.552** (-2.27%, PF 0.37, 11 trades); Cent Sharpe **-1.180** (-7.25%, DD 7.56%, PF 0.32, 28 trades, swap -$1.69).

**Verdict: FAIL.** Even on a Cent account, 0.01-lot rounding introduces 37%–92% median hedge-ratio tracking error, Standard accounts suffer 15.5% orphan unhedged legs, swap drag eats tiny spread-reversion profits, DSR is ≤ 0.003, and the best dev horizon (H1 Cent) collapsed to -1.18 Sharpe in holdout.

---

## 4. Candidate 2: R09 — Bollinger / Z-Score Single-Pair FX Reversion

### 4.1 Walk-Forward OOS Results (1:2.5 Net R:R Compliant Geometries)

| Horizon | Profile | Modal Config | OOS Sharpe | Sortino | Calmar | CAGR | Max DD | PF | Expectancy | Win Rate | Trades | Cost ($) | Swap ($) | MC DD p95 | Boot 95% CI | DSR | SPA vs Flat |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| **D1** | Standard | bw40, z2.0, mean | -0.108 | -0.037 | -0.041 | -0.50% | 12.03% | 0.83 | -$0.56 | 24.6% | 69 | $11.79 | -$12.15 | 19.9% | [-0.73, +0.56] | 0.000 | 1.000 |
| **D1** | Cent | bw40, z2.0, ext_1p5 | +0.083 | +0.069 | +0.021 | +0.35% | 16.77% | 0.87 | -$0.29 | 27.2% | 309 | $20.81 | -$42.78 | 38.7% | [-0.52, +0.67] | 0.001 | 0.418 |
| **H4** | Standard | bw40, z2.0, ext_1p5 | -0.743 | -0.657 | -0.179 | -14.85% | 82.81% | 0.88 | -$0.31 | 25.9% | 2,129 | $472.81 | -$215.13 | >100% | [-1.39, -0.04] | 0.000 | 1.000 |
| **H4** | Cent | bw40, z2.0, ext_1p5 | -0.991 | -0.925 | -0.233 | -21.48% | 92.04% | 0.83 | -$0.36 | 25.5% | 2,831 | $480.69 | -$222.28 | >100% | [-1.67, -0.39] | 0.000 | 1.000 |
| **H1** | Standard | bw40, z2.5, ext_1p5 | -2.825 | -2.535 | -0.656 | -65.45% | 99.83% | 0.79 | -$0.43 | 23.6% | 5,964 | $1,960.59 | -$210.31 | >100% | [-3.58, -1.98] | 0.000 | 1.000 |
| **H1** | Cent | bw40, z2.5, ext_1p5 | -2.083 | -1.921 | -0.561 | -55.68% | 99.32% | 0.81 | -$0.36 | 24.5% | 5,453 | $1,558.05 | -$214.15 | >100% | [-2.88, -1.29] | 0.000 | 1.000 |
| **M15*** | Standard | bw40, z2.5, atr_stop | -3.298 | — | — | — | 99.80% | — | — | — | 5,725 | — | — | — | — | 0.000 | 1.000 |
| **M15*** | Cent | bw40, z2.5, atr_stop | -3.074 | — | — | — | 99.80% | — | — | — | 5,647 | — | — | — | — | 0.000 | 1.000 |

*(*M15 on 7 majors with 100% tick-derived M15 spreads, from `results_s01s02_dev.json` unfiltered baseline on identical rolling WF folds.)*

**Skipped Orders Summary**: On Standard D1, **1,402** signals were skipped for `MIN_LOT_EXCEEDS_BUDGET`; on Standard H4/H1, 5,502 / 3,994 were skipped for `MIN_LOT_EXCEEDS_BUDGET` plus thousands for `AGGREGATE_RISK_CAP` and `DAILY_DD_HALT`. On Cent, zero `MIN_LOT_EXCEEDS_BUDGET` skips occurred (skips were strictly `MAX_POSITIONS_REACHED`, `AGGREGATE_RISK_CAP`, and `DAILY_DD_HALT`).

### 4.2 Geometry Comparison & Unconstrained `z=0` Diagnostic Ablation (Dev 2015–2024)

| Horizon | Profile | Best `mean_target` Sh | Best `ext_1p5` Sh | Best `atr_stop` Sh | Best Non-Compliant `z=0` Ablation (Gross / Net / Sh) |
|---|---|---:|---:|---:|---|
| **D1** | Standard | +0.02 | -0.18 | +0.32 | 0.00 ($0 / $0; 1.5×ATR stop exceeds $5 min-lot budget) |
| **D1** | Cent | +0.12 | +0.31 | -0.00 | **+0.209** (Gross **+$283.3**, Net **+$97.6**) |
| **H4** | Standard | -0.69 | -0.64 | -0.83 | **-0.929** (Gross -$180.6, Net -$292.7) |
| **H4** | Cent | -0.67 | -0.24 | -0.72 | **-0.290** (Gross +$107.1, Net **-$290.9**) |
| **H1** | Standard | -1.69 | -1.40 | -1.32 | **-1.160** (Gross -$122.4, Net -$398.9) |
| **H1** | Cent | -2.54 | -1.82 | -2.31 | **-2.210** (Gross -$154.0, Net **-$499.0**) |

**Key Structural Answer**: No target/stop geometry achieves 1:2.5 net R:R with a positive OOS edge. Even *without* the 1:2.5 R:R rule, intraday H4 and H1 FX Bollinger reversion is already deeply negative after tick spreads and swaps (spreads + swaps turn H4 Cent gross +$107 into -$291 net; H1 is negative even gross). On D1 Cent, unconstrained `z=0` reversion has a tiny +0.21 Sharpe (+$97.6 over 10 years), and enforcing 1:2.5 R:R forces either stops too tight for FX noise (`mean_target`/`ext_1p5`) or targets too far past the mean (`atr_stop`), collapsing OOS Sharpe to +0.083 (PF 0.87, DSR 0.001).

### 4.3 One-Shot Locked Holdout (2025-01-01 → 2026-11-13)
- **R09_D1**: Standard **-0.455** (-2.68%, DD 4.97%, PF 0.66); Cent **-0.892** (-13.00%, DD 17.83%, PF 0.64, swap -$18.06).
- **R09_H4**: Standard **-1.129** (-34.98%, DD 44.55%, PF 0.84); Cent **-0.692** (-25.27%, DD 37.28%, PF 0.88).
- **R09_H1**: Standard **-2.499** (-76.25%, DD 77.33%, PF 0.78); Cent **-2.380** (-79.75%, DD 81.09%, PF 0.74).

**Verdict: FAIL.**

---

## 5. Candidate 3: S01/S02 — Round-Number S/R Filter (Osler 2000) — FILTER ONLY

### 5.1 Controlled OOS Walk-Forward A/B Comparison (Filtered vs Unfiltered Base)

| Horizon | Profile | Base Strategy | Modal Filter | Pass Rate | Unfiltered OOS Sh (Trades) | Filtered OOS Sh (Trades) | Delta Sharpe | SPA vs Unfiltered | Filtered DSR |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| **D1** | Standard | R09 | `00_only`, 0.15 ATR | 21.3% | -0.892 (23) | -0.469 (9) | +0.424 | 0.010* | 0.000 |
| **D1** | Cent | R09 | `00_50`, 0.15 ATR | 42.6% | **+0.146** (245) | **-0.076** (183) | **-0.223** | **1.000** | 0.001 |
| **D1** | Standard | T01 | `00_only`, 0.15 ATR | 13.5% | -0.300 (33) | +0.258 (7) | +0.558 | 0.154 | 0.016 |
| **D1** | Cent | T01 | `00_50`, 0.30 ATR | 53.5% | -0.840 (106) | -0.741 (97) | +0.099 | 0.340 | 0.000 |
| **H4** | Standard | R09 | `00_only`, 0.15 ATR | 8.1% | -0.521 (1,811) | -0.084 (654) | +0.437 | 0.082* | 0.000 |
| **H4** | Cent | R09 | `00_50`, 0.30 ATR | 32.0% | -0.081 (2,473) | +0.110 (1,421) | +0.191 | 0.302 | 0.002 |
| **H4** | Standard | T01 | `00_only`, 0.15 ATR | 4.8% | -0.537 (616) | -0.556 (235) | **-0.019** | 0.328 | 0.000 |
| **H4** | Cent | T01 | `00_only`, 0.15 ATR | 4.8% | -0.541 (687) | -0.596 (299) | **-0.055** | 0.418 | 0.000 |
| **H1** | Standard | R09 | `00_only`, 0.15 ATR | 3.7% | -3.631 (8,686) | -1.879 (2,317) | +1.751 | 0.000* | 0.000 |
| **H1** | Cent | R09 | `00_only`, 0.15 ATR | 3.7% | -3.752 (9,470) | -1.710 (2,890) | +2.042 | 0.000* | 0.000 |
| **H1** | Standard | T01 | `00_only`, 0.15 ATR | 2.3% | -0.764 (1,846) | -0.861 (613) | **-0.097** | 0.284 | 0.000 |
| **H1** | Cent | T01 | `00_only`, 0.15 ATR | 2.3% | -0.608 (1,855) | -0.569 (610) | +0.040 | 0.302 | 0.000 |
| **M15** | Standard | R09 | `00_only`, 0.15 ATR | 1.9% | -3.298 (5,725) | -2.703 (687) | +0.595 | 0.000* | 0.000 |
| **M15** | Cent | R09 | `00_50`, 0.15 ATR | 3.8% | -3.074 (5,647) | -2.414 (766) | +0.660 | 0.000* | 0.000 |
| **M15** | Standard | T01 | `00_only`, 0.15 ATR | 0.9% | -1.535 (1,278) | -1.435 (67) | +0.100 | 0.008* | 0.000 |
| **M15** | Cent | T01 | `00_only`, 0.15 ATR | 0.9% | -1.588 (1,155) | -1.118 (65) | +0.470 | 0.006* | 0.000 |

*(*Artifact note: When a base strategy has strongly negative expectancy, ANY random filter that blocks 70%–99% of entries trivially loses money slower and produces a low SPA p-value vs the bleeding base, while the filtered strategy remains deeply negative. On the only positive dev base [D1 Cent R09, +0.146], S01/S02 hurt performance [-0.076].)*

### 5.2 One-Shot Locked Holdout (2025-01-01 → 2026-11-13)
- **S01_R09_D1**: Standard `-0.455 → -0.826` (**worse**); Cent `-0.892 → -0.751` (still -0.751).
- **S01_R09_H4**: Standard `-1.129 → +0.019` (flat noise); Cent `-0.692 → -0.595` (still -0.595).
- **S01_T01_D1**: Standard `+0.033 → +0.137` (11 trades); Cent `+0.630 → +0.351` (**degraded profitable T01 by -0.279 Sharpe**).

**Verdict: FAIL.** Round-number proximity does not provide a replicable OOS filtering edge on FX reversion or momentum under Exness spreads, swaps, and APEX risk rules.

---

## 6. Artifacts Saved in `research/gate3/strategies/C-meanrev/`
- `PLAN.md` — Pre-declared grids, pairs, walk-forward windows, and holdout rules.
- `HARNESS_ISSUES.md` — Timestamp resolution audit (`us` vs `ns`) and walk-forward OOS warmup note.
- `common.py`, `eval_utils.py`, `strategies.py`, `verify_setup.py` — Clean, causal plug-ins and helpers.
- `run_r04.py`, `run_r09.py`, `run_s01s02.py`, `run_holdout.py` — Reproducible runners.
- `results_r04_dev.json`, `results_r09_dev.json`, `results_s01s02_dev.json`, `results_holdout_oneshot.json` — Complete machine-readable results.
- `trials_all.jsonl` (`trials.jsonl` + `trials_s01s02.jsonl` + `trials_holdout.jsonl`) — All 5,694 trials logged.
- `REPORT.md` — This report.

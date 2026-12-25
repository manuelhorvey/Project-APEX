# Project APEX Gate 3 — Specialist B (Carry) Research Report

**Task:** APEX-G3-B (Carry)  
**Date:** 2026-12-25  
**Folder:** `research/gate3/strategies/B-carry/`  
**Trials Logged:** 878 (M03 FX, incl. holdout) + 362 (M09 Oil) = **1240 total runs**

---

## 1. Executive Summary & Verdicts

| Candidate | Horizon | Exness Standard Cent ($500) | Exness Standard ($500) | Verdict | Primary Reason |
|---|---|---|---|---|---|
| **M03(a) FX Carry Tilt on T01** | Swing D1 | OOS Sharpe `-0.421`, CAGR `-2.27%`, DSR `0.000` | **0 trades** (1,042 skipped) | **FAIL** | Negative 12-yr OOS return & Sharpe even at 0% swap markup; loses to Flat Cash and T03. Beats losing T01 (`SPA=0.020`) and had strong 2025–2026 holdout (`+0.940` Sharpe), so carry filtering reduces trend losses in high-rate regimes, but has no standalone edge here. |
| **M03(a) FX Carry Filter** | Intraday H1 | OOS Sharpe `0.109`, CAGR `-1.04%`, MaxDD `63.43%` | OOS Sharpe `0.138`, CAGR `0.43%`, MaxDD `50.87%` | **FAIL** | 51–63% dev drawdown, insignificant SPA (`p=0.13–0.19`), DSR `0.000`, and `-18%` CAGR / `50–59%` DD collapse in holdout. |
| **M03(b) Concentrated FX Carry Book** | Swing D1 | OOS Sharpe `-0.296`, CAGR `-1.23%`, DSR `0.000` | **0 trades** (118 skipped) | **FAIL** | Retail swap markup (1.5–3.5% p.a.) consumes 60–130% of G10 3M carry; even at 0% markup Sharpe is `+0.009`. Loses to Flat Cash and T03. |
| **M09 Commodity Carry / Basis (WTI & Brent)** | Swing D1 | OOS Sharpe `-0.270`, CAGR `-2.09%`, DSR `0.000` | **0 trades** (251 skipped) | **FAIL** | Loses decisively to T01 (`+0.332`), T03 (`+0.288`), and Flat Cash (`0.00%`). Retail no-expiry CFDs do not collect physical roll yield. Holdout untestable (EIA C1–C4 ended 2024-04-05). |
| **M07 Crash Stress Test** | Swing D1 | Diagnostic complete across 2008, 2015, 2020, 2022 | N/A (0 trades) | **DIAGNOSTIC** | Concentrated carry is negatively skewed (`-0.354` full-dev; `-2.38` in 2022). 2.5% daily DD halt rarely fires under 1%/2% risk caps and does not stop grinding multi-week carry drawdowns (`-8%` to `-14%`) or gap-through losses (`-5.29%` on T01 in 2008). |

---

## 2. Methodology & Data Limitations

- **Strict Causality**: All strategies passed `apexbt.verify_no_lookahead` with `TimeVaryingSwapBacktestEngine`.
  - `CARRY_3M_DIFF.parquet` (FRED OECD 3M interbank rate differentials, monthly, % p.a.) is strictly **lagged by 1 full calendar month** for both signal generation and overnight swap accrual.
  - `WTI_CURVE_EIA.parquet` (EIA NYMEX WTI C1–C4 daily settlements) is strictly **lagged by 1 trading day** (`curve_date < ts.date()`).
- **Time-Varying Swap Model** (see `HARNESS_ISSUES.md`): Core `apexbt` files were untouched. Local subclass `TimeVaryingSwapBacktestEngine` injects causal 1-month-lagged `CARRY_3M_DIFF` into `apexbt`'s exact `rate_diff` formula: `notional_usd * ((signed_rate - abs(broker_markup_annual)) / 365.0) * mult`, with Wednesday triple-swap rollover (Friday for oil). Baseline markup = `1.5%` p.a. (harness default); sensitivity tested at `0.0%`, `1.5%`, `2.5%`, and `3.5%`.
- **Owner Risk Limits (Fixed)**: `$500` initial equity, `1.0%` fixed-fractional ATR risk/trade rounded down to lot step (skip below min lot), max 4 positions, `2.0%` aggregate open risk cap, `2.5%` daily DD halt.
- **Data Coverage Caveats**:
  1. In `CARRY_3M_DIFF.parquet`, EUR and GBP pairs end `2026-01-01` while USD/JPY/CHF/AUD/NZD/CAD run through `2026-11-01`. Development (`2008-01-01..2024-12-31`) has 100% overlap; during `2026-02..2026-11` holdout, EUR/GBP lagged rates are forward-filled from `2026-01-01`.
  2. `WTI_CURVE_EIA.parquet` ends `2024-04-05`. Development for M09 is `2010-11-15..2024-04-05`. Holdout (`2025-01-01..2026-11-12`) **cannot be tested with EIA C1–C4**. We checked `(FRED_WTI_SPOT - Yahoo CL=F) / Yahoo CL=F` as a free proxy over `3,293` dev days: Pearson `r = 0.338`, sign agreement `63.1%` — too weak to substitute for C1–C4 roll slope.

---

## 3. M03 FX Carry — Stitched Walk-Forward OOS Performance (Development)

### 3.1 Swing D1 (15 Exness FX Pairs, 6 Rolling Folds: 4y IS / 2y OOS, Stitched OOS `2011-11-16..2023-07-05`)

| Strategy / Benchmark (Profile) | CAGR | Sharpe | Sortino | Calmar | Max DD | PF | Expectancy | Win Rate | Trades | Turnover/yr | Exposure | Total Swap | MC DD p95 | Boot Sharpe 95% CI |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| M03(a) Carry-Tilt T01 (Cent) | -2.27% | -0.421 | -0.358 | -0.087 | 26.00% | 0.44 | $-1.06 | 18.27% | 208 | 17.3 | 80.36% | $-8.33 | 49.28% | [-0.95, 0.11] |
| M03(b) Conc. Carry Book (Cent) | -1.23% | -0.296 | -0.180 | -0.063 | 19.44% | 0.10 | $-3.85 | 5.26% | 38 | 3.2 | 39.88% | $12.76 | 30.71% | [-0.79, 0.21] |
| Bench: T01 TSMOM lb60 (Cent) | -7.20% | -0.804 | -0.770 | -0.122 | 59.21% | 0.33 | $-1.14 | 16.92% | 260 | 21.7 | 96.99% | $-71.33 | 63.28% | [-1.36, -0.25] |
| Bench: T03 Hist-Mean (Cent) | -1.31% | -0.121 | -0.120 | -0.045 | 29.27% | 0.00 | $-4.13 | 0.00% | 30 | 2.5 | 91.67% | $-52.77 | 24.78% | [-0.63, 0.42] |
| Bench: Buy & Hold (Cent) | -0.16% | -0.486 | -0.018 | -0.084 | 1.92% | 0.00 | $-3.20 | 0.00% | 3 | 0.3 | 0.13% | $0.14 | 1.92% | [-0.88, 0.00] |
| Bench: Flat Cash (Cent) | 0.00% | 0.000 | 0.000 | 0.000 | 0.00% | 0.00 | $0.00 | 0.00% | 0 | 0.0 | 0.00% | $0.00 | — | — |
| M03(a) Carry-Tilt T01 (Std) | 0.00% | 0.000 | 0.000 | 0.000 | 0.00% | 0.00 | $0.00 | 0.00% | 0 | 0.0 | 0.00% | $0.00 | — | — |
| M03(b) Conc. Carry Book (Std) | 0.00% | 0.000 | 0.000 | 0.000 | 0.00% | 0.00 | $0.00 | 0.00% | 0 | 0.0 | 0.00% | $0.00 | — | — |

- **Statistical Validation (Cent D1 OOS)**:
  - **M03(a)**: `DSR = 0.000` (`n_trials = 264`), vs T01: White RC `p = 0.020`, Hansen SPA `p = 0.020`; vs T03: White RC `p = 0.648`, Hansen SPA `p = 1.000`.
  - **M03(b)**: `DSR = 0.000` (`n_trials = 264`), vs T01: White RC `p = 0.010`, Hansen SPA `p = 0.010`; vs T03: White RC `p = 0.524`, Hansen SPA `p = 1.000`.
- **Skipped Trades by Reason Code**:
  - **Cent**: M03(a) `{"AGGREGATE_RISK_CAP":120,"MAX_POSITIONS_REACHED":480,"MIN_LOT_EXCEEDS_BUDGET":12}`; M03(b) `{}` (zero skips because `top_k <= 2` respects the 2% cap natively!).
  - **Standard**: M03(a) `{"MIN_LOT_EXCEEDS_BUDGET":1042,"VOL_OVERLAY_ZERO":1}`; M03(b) `{"MIN_LOT_EXCEEDS_BUDGET":118}` — 100% blocked by minimum lot exceeding the $5 (1%) risk budget.

### 3.2 Spread Stress & Broker Swap Markup Sensitivity (Cent D1, OOS Span, Modal Params)

**M03(a) Modal (`lb=60, min_carry=-0.5%, rebal=21, stop=2.0x ATR`)**:
- **Spread Stress**: 1.0x Sharpe `-0.670` (CAGR `-3.48%`) | 1.5x Sharpe `-0.690` | 2.0x Sharpe `-0.674`
- **Swap Markup Stress**:
  - `0.0%` (institutional): Sharpe `-0.479`, CAGR `-2.54%`, Swap `$36.01`, Net `$-140.62`
  - `1.5%` (baseline): Sharpe `-0.670`, CAGR `-3.48%`, Swap `$-22.62`, Net `$-179.34`
  - `2.5%` (typical retail): Sharpe `-0.812`, CAGR `-4.26%`, Swap `$-57.89`, Net `$-208.60`
  - `3.5%` (stressed retail): Sharpe `-0.855`, CAGR `-4.59%`, Swap `$-92.65`, Net `$-219.84`

**M03(b) Modal (`top_k=2, min_carry=1.0%, rebal=63, stop=2.5x ATR`)**:
- **Spread Stress**: 1.0x Sharpe `-0.135` (CAGR `-0.64%`) | 1.5x Sharpe `-0.142` | 2.0x Sharpe `-0.138`
- **Swap Markup Stress**:
  - `0.0%` (institutional): Sharpe `0.009`, CAGR `-0.05%`, Swap `$56.65`, Net `$-30.48`
  - `1.5%` (baseline): Sharpe `-0.135`, CAGR `-0.64%`, Swap `$23.58`, Net `$-60.96`
  - `2.5%` (typical retail): Sharpe `-0.231`, CAGR `-1.04%`, Swap `$2.61`, Net `$-79.95`
  - `3.5%` (stressed retail): Sharpe `-0.330`, CAGR `-1.45%`, Swap `$-17.59`, Net `$-98.27`

### 3.3 Intraday H1 Carry Direction Filter (6 Liquid FX Pairs, `2018-12-17..2024-09-30`, 12 Folds)

| Strategy / Benchmark (Profile) | CAGR | Sharpe | Sortino | Calmar | Max DD | PF | Expectancy | Win Rate | Trades | Turnover/yr | Exposure | Total Swap | MC DD p95 | Boot Sharpe 95% CI |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| M03(a) H1 Carry Filter (Cent) | -1.04% | 0.109 | 0.097 | -0.016 | 63.43% | 0.95 | $-0.10 | 22.75% | 1503 | 252.5 | 81.17% | $28.99 | 92.41% | [-0.64, 0.87] |
| Bench: T01 H1 lb120 (Cent) | -21.05% | -0.256 | -0.252 | -0.232 | 90.55% | 0.87 | $-0.20 | 15.19% | 1962 | 329.6 | 94.11% | $-172.22 | 129.28% | [-1.02, 0.55] |
| M03(a) H1 Carry Filter (Std) | 0.43% | 0.138 | 0.117 | 0.009 | 50.87% | 0.96 | $-0.09 | 23.27% | 1272 | 213.7 | 72.72% | $32.14 | 74.83% | [-0.53, 0.93] |
| Bench: T01 H1 lb120 (Std) | -20.13% | -0.309 | -0.285 | -0.256 | 78.70% | 0.86 | $-0.25 | 14.83% | 1470 | 247.0 | 87.21% | $-143.06 | 108.79% | [-1.04, 0.45] |

- Hansen SPA vs H1 T01: Cent `p = 0.188`, Standard `p = 0.134` (neither significant); `DSR = 0.002` (Cent), `0.002` (Std).

---

## 4. M09 Commodity Carry / Basis (WTI & Brent, EIA C1–C4, `2013-10-14..2024-01-08`)

| Strategy / Benchmark (Profile) | CAGR | Sharpe | Sortino | Calmar | Max DD | PF | Expectancy | Win Rate | Trades | Turnover/yr | Exposure | Total Swap | MC DD p95 | Boot Sharpe 95% CI |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| M09 Oil Basis Carry (Cent) | -2.09% | -0.270 | -0.151 | -0.085 | 24.48% | 0.20 | $-2.82 | 10.71% | 56 | 5.3 | 34.69% | $-4.49 | 34.12% | [-0.83, 0.26] |
| Bench: T01 Oil lb60 (Cent) | 3.43% | 0.332 | 0.304 | 0.132 | 25.92% | 1.39 | $1.97 | 21.65% | 97 | 9.2 | 85.75% | $-25.23 | — | — |
| Bench: T03 Oil Hist-Mean (Cent) | 2.95% | 0.288 | 0.268 | 0.104 | 28.44% | 14.22 | $27.79 | 66.67% | 3 | 0.3 | 90.48% | $-11.61 | — | — |
| Bench: Oil Buy & Hold (Cent) | -0.19% | -0.340 | -0.012 | -0.096 | 1.96% | 0.00 | $-4.89 | 0.00% | 2 | 0.2 | 0.19% | $-0.08 | — | — |
| M09 Oil Basis Carry (Std) | 0.00% | 0.000 | 0.000 | 0.000 | 0.00% | 0.00 | $0.00 | 0.00% | 0 | 0.0 | 0.00% | $0.00 | — | — |

- **Cent Statistical Validation**: `DSR = 0.000` (`n_trials = 175`), `SPA vs T01 = 1.000`, `SPA vs B&H = 1.000`.
- **Cent Cost Sensitivity (Modal `c1_c4, both, min_slope=0.75%, stop=2.0x`)**: 1.0x Sharpe `-0.025` | 1.5x `-0.027` | 2.0x `-0.056`.
- **Cent Financing Markup Sensitivity**: 0.0% Sharpe `0.001` | 1.5% `-0.025` | 3.0% `-0.046`.
- **Standard Infeasibility**: `0` trades, `251` skipped (`MIN_LOT_EXCEEDS_BUDGET`), confirming M09 is feasible only on Cent.

---

## 5. M07 Momentum / Carry Crash Stress Test (Diagnostic, Cent D1)

| Strategy | Full-Dev Max DD / Skew / Halts | 2008 GFC (Ret / MaxDD / WorstDay / Skew / Halts) | 2015 CHF Unpeg (Ret / MaxDD / WorstDay / Skew / Halts) | 2020 COVID (Ret / MaxDD / WorstDay / Skew / Halts) | 2022 Rate Shock (Ret / MaxDD / WorstDay / Skew / Halts) |
|---|---|---|---|---|---|
| **M03a_modal** | 35.87% / 0.27 / 0 | -8.03% / 11.53% / -0.96% / -0.461 / 0 | -0.11% / 1.17% / -0.38% / -0.525 / 0 | -5.78% / 6.25% / -0.76% / 0.79 / 0 | -3.62% / 6.72% / -1.49% / -0.397 / 0 |
| **M03a_strict_pos** | 43.25% / 0.102 / 4 | -8.48% / 12.94% / -1.2% / -0.603 / 0 | -0.19% / 2.14% / -1.36% / -2.419 / 0 | -4.8% / 8.81% / -2.08% / 0.74 / 0 | -7.3% / 8.38% / -1.92% / -0.638 / 0 |
| **M03b_modal** | 17.92% / -0.354 / 0 | -4.93% / 6.92% / -0.98% / -0.818 / 0 | -1.05% / 3.28% / -0.74% / -0.74 / 0 | -2.84% / 5.04% / -0.97% / -0.145 / 0 | -4.54% / 4.73% / -1.15% / -2.379 / 0 |
| **M03b_monthly_k2** | 26.74% / -0.087 / 1 | -8.17% / 14.35% / -1.39% / -0.399 / 0 | -1.16% / 5.08% / -1.31% / -0.224 / 0 | -3.29% / 7.92% / -1.76% / 0.402 / 0 | -2.69% / 5.59% / -1.68% / -1.369 / 0 |
| **T01_bench** | 66.35% / 0.28 / 5 | +8.27% / 10.58% / -5.29% / 0.213 / 3 | -0.72% / 3.82% / -1.6% / 0.11 / 0 | -1.31% / 10.74% / -1.73% / 0.897 / 0 | -4.54% / 8.08% / -2.3% / -0.161 / 0 |

- **Key M07 Finding**: Comparing `halt_2.5pct` vs `no_halt_diag` produced identical episode returns and drawdowns for all carry configs because the owner's **1% per-trade / 2% aggregate risk cap** already limits normal single-day losses below 2.5%. Consequently, the 2.5% daily DD halt **does not prevent multi-week carry drawdowns** (`-8.0%` to `-14.4%` in 2008 GFC), and in a sudden gap event (`T01_bench` `-5.29%` single-day loss in 2008 GFC, 3 halt bars), it can only block *new* entries after the gap-through loss has already occurred.

---

## 6. One-Shot Locked Holdout Evaluation (`2025-01-01` → `2026-11-12`)

Evaluated **exactly ONCE** after development was frozen and logged to `trials_m03.jsonl` (`split="holdout"`). M09 holdout is `NOT_TESTABLE_EIA_ENDED_2024_04_05`.

| Config / Benchmark (Profile) | CAGR | Sharpe | Max DD | Trades | Total Swap | Skips |
|---|---:|---:|---:|---:|---:|---|
| D1 M03a_modal (cent) | 4.88% | 0.940 | 2.78% | 25 | $4.95 | `{"MAX_POSITIONS_REACHED":98,"AGGREGATE_RISK_CAP":6}` |
| D1 M03a_strict_pos (cent) | 5.79% | 0.807 | 7.22% | 26 | $7.76 | `{"AGGREGATE_RISK_CAP":14,"MAX_POSITIONS_REACHED":78}` |
| D1 M03b_modal (cent) | 1.46% | 0.367 | 5.07% | 6 | $5.55 | `{}` |
| D1 M03b_monthly_k2 (cent) | 1.59% | 0.244 | 11.36% | 14 | $13.45 | `{}` |
| D1 Bench_T01 (cent) | 4.64% | 0.537 | 10.09% | 30 | $0.14 | `{"AGGREGATE_RISK_CAP":131,"MAX_POSITIONS_REACHED":110}` |
| D1 Bench_T03 (cent) | 5.99% | 0.706 | 7.84% | 3 | $-1.16 | `{"AGGREGATE_RISK_CAP":12,"MAX_POSITIONS_REACHED":121}` |
| D1 Bench_FlatCash (cent) | 0.00% | 0.000 | 0.00% | 0 | $0.00 | `{}` |
| D1 M03a_modal (standard) | 0.00% | 0.000 | 0.00% | 0 | $0.00 | `{"MIN_LOT_EXCEEDS_BUDGET":186}` |
| D1 M03a_strict_pos (standard) | 2.84% | 1.565 | 1.53% | 1 | $0.01 | `{"MIN_LOT_EXCEEDS_BUDGET":167}` |
| D1 M03b_modal (standard) | 0.00% | 0.000 | 0.00% | 0 | $0.00 | `{"MIN_LOT_EXCEEDS_BUDGET":14}` |
| D1 M03b_monthly_k2 (standard) | 0.00% | 0.000 | 0.00% | 0 | $0.00 | `{"MIN_LOT_EXCEEDS_BUDGET":46}` |
| D1 Bench_T01 (standard) | 2.84% | 1.565 | 1.53% | 1 | $0.01 | `{"MIN_LOT_EXCEEDS_BUDGET":311}` |
| D1 Bench_T03 (standard) | -1.52% | -0.798 | 3.62% | 2 | $-5.53 | `{"MIN_LOT_EXCEEDS_BUDGET":177}` |
| D1 Bench_FlatCash (standard) | 0.00% | 0.000 | 0.00% | 0 | $0.00 | `{}` |
| H1 M03a (cent) | -18.78% | -0.408 | 59.20% | 522 | $17.32 | `{"AGGREGATE_RISK_CAP":111,"VOL_OVERLAY_ZERO":17,"MAX_POSITIONS_REACHED":85,"MIN_LOT_EXCEEDS_BUDGET":9,"DAILY_DD_HALT":33}` |
| H1 Bench T01 (cent) | -49.85% | -1.454 | 78.21% | 646 | $-24.93 | `{"AGGREGATE_RISK_CAP":918,"MAX_POSITIONS_REACHED":349,"DAILY_DD_HALT":56}` |
| H1 M03a (standard) | -18.12% | -0.525 | 50.27% | 378 | $19.76 | `{"MIN_LOT_EXCEEDS_BUDGET":374,"VOL_OVERLAY_ZERO":20,"AGGREGATE_RISK_CAP":197,"DAILY_DD_HALT":32,"MAX_POSITIONS_REACHED":1}` |
| H1 Bench T01 (standard) | -56.67% | -2.589 | 80.03% | 410 | $-23.86 | `{"AGGREGATE_RISK_CAP":610,"MIN_LOT_EXCEEDS_BUDGET":1348,"DAILY_DD_HALT":75}` |

---

## 7. Artifacts Written in `research/gate3/strategies/B-carry/`
- `PLAN.md` — Pre-declared walk-forward design and parameter grids
- `HARNESS_ISSUES.md` — Documented static swap limitation in `apexbt` + local subclass workaround
- `carry_engine.py` — `CarryRateLookup`, `EIACurveLookup`, `TimeVaryingSwapBacktestEngine`, walk-forward helpers
- `strategies.py` — `M03aCarryTiltT01`, `M03bConcentratedCarry`, `M09OilBasisCarry`
- `test_causality.py` — Zero-lookahead verification (all 3 strategies passed)
- `run_m03_dev.py`, `run_m09_dev.py`, `run_m07_stress.py`, `run_holdout_once.py` — Reproducible runners
- `trials_m03.jsonl`, `trials_m09.jsonl` — Full `TrialsLedger` logs (1,240 total runs)
- `results_m03_dev.json`, `results_m09_dev.json`, `results_m07_stress.json`, `results_holdout.json` — Structured outputs
- `REPORT.md` — This report

# Project APEX — Gate 3 Specialist D Report (Regime Filters: Q07, Q01, Q02)

**Task:** APEX-G3-D  
**Folder:** research/gate3/strategies/D-regime/  
**Date:** 2026-12-25  
**Total Logged Trials (trials_ledger.jsonl):** **7,284** (in_sample: 2,592 | oos: 1,008 | sensitivity: 3,600 | holdout: 84 — exactly 2,220 trials per regime candidate across 12 base x horizon x profile cells, plus 624 benchmark runs).

## 1. Executive Summary & Per-Candidate Verdicts

All three Gate 2 conditional regime-filter candidates (**Q07** simple ADX + realized-vol percentile, **Q01** 2–3 state strictly causal forward-filtered Gaussian HMM, and **Q02** 2–3 state online DP Nystrup-style Statistical Jump Model) were benchmarked as overlays on identical universes across **two base strategies** (T01_TSMOM trend on 8 multi-asset symbols; BB_REV Bollinger z-score reversion on 6 FX pairs), **three horizons** (D1 swing, H4 swing, H1 intraday), and **two broker profiles** (exness-standard $500 USD vs exness-standard-cent $500 USC). Causality was verified bit-for-bit on all 10 strategy/filter variants via apexbt.verify_no_lookahead() before running experiments, and the locked holdout (2025-01-01 to 2026-11-12/13) was evaluated strictly once per nominated modal configuration.

| Candidate | Description | Complexity Role | Verdict | Headline OOS Sharpe Range (Std / Cent) | Headline Holdout Sharpe Range (Std / Cent) | Max DSR (bar > 0.95) | Best RC p vs Base | Best RC p vs Q07 (bar < 0.10) | Core Reason |
|---|---|---|---|---|---|---|---|---|---|
| **Q07** | Causal Wilder ADX(14) + 20-bar RV percentile | Baseline filter | **FAIL** | Std: -2.82 to +0.17 / Cent: -2.57 to +0.24 | Std: -3.23 to -0.47 / Cent: -3.17 to +0.46 | 0.049 | 0.001* (D1 best: 0.108) | — (baseline) | Never achieves positive statistically significant OOS edge (max DSR 0.049). Offers modest D1 Cent DD compression (59.1%->34.7% on T01, 22.6%->19.2% on BB_REV), but fails on H4/H1 and inflates T01 turnover +35%..+61%. |
| **Q01** | 2–3 state Gaussian HMM (EM IS, forward-filtered OOS) | Challenger vs Q07 | **FAIL** | Std: -2.78 to -0.12 / Cent: -2.78 to +0.28 | Std: -3.40 to +1.15 / Cent: -3.52 to +0.88 | 0.067 | 0.001* (D1 best: 0.235) | 0.170 (never < 0.10) | **Fails Q07 hurdle in all 12 cells** (RC_vsQ07 = 0.170..0.972). Highest whipsaw (4.00–5.28 switches/100 bars), causing the worst T01 turnover blow-up (+19%..+68% trades) and severe H1/holdout degradation (T01 D1 Cent HO = -1.37). |
| **Q02** | 2–3 state Statistical Jump Model (DP IS, online DP OOS) | Challenger vs Q07 | **FAIL** | Std: -2.60 to +0.05 / Cent: -2.48 to +0.04 | Std: -3.11 to +1.07 / Cent: -3.01 to +0.48 | 0.011 | 0.000* (D1 best: 0.066) | 0.104 (never < 0.10) | **Fails Q07 hurdle in all 12 cells** (RC_vsQ07 = 0.104..0.868). Successfully cuts regime switches by **60–75%** (1.20–3.04/100 bars) and compresses T01 D1 Cent DD (59.1%->30.7%), but still delivers near-zero/negative net CAGR and max DSR 0.011. |

> *Note on RC_p <= 0.004 vs Base on BB_REV H1:* Those low p-values occur solely because being flat ~55–63% of the time loses *less* money (-50%..-56% CAGR, Sharpe -2.48..-2.82) than an unfiltered base losing -66%..-71% CAGR (Sharpe -2.63..-2.70). All filtered variants lose catastrophically vs FLAT (0.00) and T03 (-0.44..-0.56).

### Top 3 Findings
1. **Complex regime models (Q01 HMM, Q02 Jump Model) fail to beat simple ADX + vol-percentile filtering (Q07):** Across all 12 base x horizon x profile cells, neither Q01 nor Q02 ever achieves a statistically significant improvement over Q07 (White's RC p >= 0.170 for Q01, p >= 0.104 for Q02; Hansen SPA consistent p >= 0.170 and >= 0.104), and Deflated Sharpe Ratio never exceeds 0.067 (vs the 0.95 PASS bar). Gate 2's skepticism — that equity-index HMM/jump-model literature might not transfer to FX/commodities on a $500 retail account — is confirmed.
2. **Active regime-flattening inflates trend turnover and cannot rescue negative-edge H4/H1 bases:** On H4 and H1, both T01 and BB_REV are overwhelmed by spread/slippage drag (BASE OOS Sharpe -0.09 to -2.70). Because Q07 and Q01 switch regimes 3.25–5.28 times per 100 symbol-bars, closing positions on regime transitions increases T01 trade count by +19%..+68% (up to 1,414 trades/yr on H1 Cent). Q02's jump penalty cuts switches by **60–75%** (1.20–3.04/100 bars) and keeps turnover lowest of all three filters, validating Nystrup et al.'s persistence property — yet reduced whipsaw alone does not create positive risk-adjusted alpha.
3. **Account sizing feasibility (Exness Standard vs Exness Standard Cent) dominates D1 outcomes:** On D1, Exness Standard ($500 USD, 0.01 min lot) skips 3,976 T01 signals and 581 BB_REV signals for MIN_LOT_EXCEEDS_BUDGET, leaving only 39–82 trades over 12 years (4.8%–26.9% exposure). Exness Standard Cent unlocks full participation (587–620 D1 trades), where regime filtering's only practical value is **drawdown compression** on D1 (T01 DD 59.1% -> 30.7%–34.7%; BB_REV DD 22.6% -> 14.9%–19.2%), still insufficient for a PASS.

## 2. Complete OOS Walk-Forward Metrics (All 12 Cells)

All metrics are computed on stitched strictly-causal rolling OOS folds (12 folds per cell; D1 & H4 dev 2011-01-01..2024-12-31, H1 dev 2018-01-01..2024-12-31), net of real/profile spreads and slippage under fixed owner risk limits (1% risk/trade, 2% aggregate cap, max 4 positions, 2.5% daily DD halt).

### 2.1 Base Strategy: T01

| TF | Profile | Model | CAGR | Sharpe | Sortino | Calmar | Max DD | PF | Exp ($/tr) | Win% | Trades | Turn (/yr) | Exp% | Sw/100 | Act% | Skips | MC DD p95 | Boot Sh 95% CI |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| D1 | Std | **BASE** | +1.00% | +0.166 | +0.09 | +0.04 | 25.8% | 0.37 | -2.28 | 13.4% | 82 | 6.8 | 26.9% | — | 100% | 4602 | — | — |
| D1 | Std | **T03** | +5.83% | +0.705 | +0.43 | +0.39 | 15.1% | 0.00 | -4.60 | 0.0% | 49 | 4.1 | 32.9% | — | 100% | 4468 | — | — |
| D1 | Std | Q07 | +0.41% | +0.107 | +0.05 | +0.02 | 20.9% | 1.14 | +0.46 | 21.9% | 73 | 6.1 | 15.3% | 4.71 | 66% | 3086 | 23.6% | [-0.55, +0.72] |
| D1 | Std | Q01 | -0.73% | -0.175 | -0.06 | -0.06 | 11.6% | 0.64 | -1.19 | 20.0% | 40 | 3.3 | 11.8% | 4.37 | 43% | 2006 | 19.9% | [-0.71, +0.39] |
| D1 | Std | Q02 | -0.51% | -0.105 | -0.04 | -0.04 | 13.7% | 0.75 | -0.84 | 17.5% | 40 | 3.3 | 12.4% | 1.61 | 43% | 1987 | 19.2% | [-0.66, +0.46] |
| D1 | Cent | **BASE** | -5.85% | -0.353 | -0.35 | -0.10 | 59.1% | 0.52 | -1.03 | 17.6% | 620 | 51.7 | 99.0% | — | 100% | 2589 | — | — |
| D1 | Cent | **T03** | -0.11% | +0.064 | +0.06 | -0.00 | 48.2% | 0.00 | -2.45 | 0.0% | 333 | 27.8 | 98.4% | — | 100% | 2452 | — | — |
| D1 | Cent | Q07 | -1.27% | -0.034 | -0.03 | -0.04 | 34.7% | 0.79 | -0.50 | 27.8% | 605 | 50.4 | 86.3% | 3.96 | 50% | 843 | 83.4% | [-0.60, +0.50] |
| D1 | Cent | Q01 | -2.93% | -0.180 | -0.18 | -0.06 | 45.6% | 0.85 | -0.34 | 26.5% | 736 | 61.3 | 88.4% | 4.00 | 63% | 1315 | 80.5% | [-0.80, +0.43] |
| D1 | Cent | Q02 | -0.35% | +0.038 | +0.04 | -0.01 | 30.7% | 0.90 | -0.25 | 23.0% | 565 | 47.1 | 90.5% | 1.54 | 59% | 1111 | 68.2% | [-0.58, +0.60] |
| H4 | Std | **BASE** | -22.06% | -0.690 | -0.69 | -0.23 | 96.2% | 0.60 | -0.99 | 12.9% | 1827 | 152.2 | 95.8% | — | 100% | 16629 | — | — |
| H4 | Std | **T03** | +3.75% | +0.274 | +0.27 | +0.06 | 65.4% | 0.00 | -2.73 | 0.1% | 717 | 59.8 | 99.4% | — | 100% | 18427 | — | — |
| H4 | Std | Q07 | -18.78% | -0.658 | -0.62 | -0.20 | 93.8% | 0.79 | -0.47 | 23.6% | 2597 | 216.4 | 81.4% | 3.94 | 62% | 9225 | 270.7% | [-1.19, -0.13] |
| H4 | Std | Q01 | -12.15% | -0.401 | -0.38 | -0.14 | 83.9% | 0.90 | -0.24 | 23.8% | 2801 | 233.4 | 80.6% | 4.67 | 64% | 9361 | 173.4% | [-1.00, +0.19] |
| H4 | Std | Q02 | -14.42% | -0.470 | -0.43 | -0.16 | 90.2% | 0.83 | -0.41 | 17.6% | 1926 | 160.5 | 81.7% | 1.20 | 64% | 9440 | 204.8% | [-1.03, +0.08] |
| H4 | Cent | **BASE** | -8.67% | -0.086 | -0.09 | -0.12 | 73.4% | 0.78 | -0.44 | 13.9% | 2508 | 209.0 | 99.6% | — | 100% | 12664 | — | — |
| H4 | Cent | **T03** | +2.84% | +0.251 | +0.25 | +0.05 | 60.4% | 0.00 | -2.46 | 0.4% | 785 | 65.4 | 99.7% | — | 100% | 14628 | — | — |
| H4 | Cent | Q07 | -12.82% | -0.251 | -0.25 | -0.14 | 88.6% | 0.88 | -0.24 | 23.6% | 4038 | 336.5 | 93.1% | 4.39 | 70% | 7304 | 238.7% | [-0.80, +0.33] |
| H4 | Cent | Q01 | -3.77% | +0.022 | +0.02 | -0.06 | 59.8% | 0.99 | -0.03 | 22.6% | 3885 | 323.8 | 87.7% | 4.50 | 65% | 7004 | 132.7% | [-0.57, +0.55] |
| H4 | Cent | Q02 | -8.29% | -0.122 | -0.12 | -0.10 | 82.8% | 0.93 | -0.17 | 18.8% | 2831 | 235.9 | 90.5% | 1.63 | 66% | 6881 | 166.6% | [-0.70, +0.42] |
| H1 | Std | **BASE** | -49.81% | -0.879 | -0.89 | -0.50 | 99.3% | 0.78 | -0.42 | 13.7% | 4464 | 744.0 | 97.6% | — | 100% | 43753 | — | — |
| H1 | Std | **T03** | +0.42% | +0.276 | +0.28 | +0.01 | 58.0% | 0.00 | -2.08 | 0.2% | 1268 | 211.3 | 99.7% | — | 100% | 32367 | — | — |
| H1 | Std | Q07 | -54.65% | -1.139 | -1.13 | -0.55 | 99.5% | 0.84 | -0.29 | 22.8% | 6332 | 1055.3 | 89.7% | 3.25 | 72% | 29335 | 398.1% | [-1.91, -0.35] |
| H1 | Std | Q01 | -68.17% | -2.164 | -2.06 | -0.68 | 99.9% | 0.82 | -0.34 | 22.1% | 7385 | 1230.8 | 80.6% | 5.05 | 64% | 26343 | 517.2% | [-2.99, -1.37] |
| H1 | Std | Q02 | -36.84% | -0.775 | -0.71 | -0.38 | 96.1% | 0.87 | -0.27 | 19.4% | 4443 | 740.5 | 74.2% | 1.36 | 53% | 20446 | 286.8% | [-1.57, +0.11] |
| H1 | Cent | **BASE** | -48.47% | -0.691 | -0.69 | -0.49 | 99.4% | 0.80 | -0.35 | 14.1% | 5040 | 840.0 | 98.2% | — | 100% | 39588 | — | — |
| H1 | Cent | **T03** | -2.77% | +0.244 | +0.24 | -0.04 | 77.8% | 0.00 | -1.95 | 0.2% | 1205 | 200.8 | 99.8% | — | 100% | 29920 | — | — |
| H1 | Cent | Q07 | -53.46% | -0.948 | -0.95 | -0.54 | 99.6% | 0.88 | -0.20 | 23.8% | 7617 | 1269.5 | 89.0% | 3.76 | 63% | 20128 | 364.8% | [-1.83, -0.10] |
| H1 | Cent | Q01 | -61.55% | -1.426 | -1.37 | -0.62 | 99.8% | 0.86 | -0.24 | 23.1% | 8485 | 1414.2 | 84.0% | 4.83 | 66% | 23391 | 428.0% | [-2.27, -0.66] |
| H1 | Cent | Q02 | -53.34% | -1.156 | -1.08 | -0.54 | 99.1% | 0.85 | -0.28 | 20.2% | 5847 | 974.5 | 78.9% | 1.89 | 55% | 17912 | 363.1% | [-1.99, -0.30] |

### 2.2 Base Strategy: BB_REV

| TF | Profile | Model | CAGR | Sharpe | Sortino | Calmar | Max DD | PF | Exp ($/tr) | Win% | Trades | Turn (/yr) | Exp% | Sw/100 | Act% | Skips | MC DD p95 | Boot Sh 95% CI |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| D1 | Std | **BASE** | -0.04% | -0.008 | -0.00 | -0.01 | 5.5% | 1.00 | -0.01 | 42.6% | 47 | 3.9 | 4.8% | — | 100% | 711 | — | — |
| D1 | Std | **T03** | +5.83% | +0.705 | +0.43 | +0.39 | 15.1% | 0.00 | -4.60 | 0.0% | 49 | 4.1 | 32.9% | — | 100% | 3258 | — | — |
| D1 | Std | Q07 | +0.28% | +0.169 | +0.04 | +0.06 | 4.8% | 1.22 | +0.46 | 48.7% | 39 | 3.2 | 3.4% | 4.70 | 35% | 300 | 7.7% | [-0.45, +0.76] |
| D1 | Std | Q01 | -0.24% | -0.119 | -0.03 | -0.04 | 5.8% | 0.88 | -0.30 | 42.9% | 42 | 3.5 | 3.9% | 4.66 | 51% | 337 | 11.1% | [-0.69, +0.45] |
| D1 | Std | Q02 | +0.07% | +0.047 | +0.01 | +0.01 | 5.5% | 1.05 | +0.14 | 44.4% | 45 | 3.8 | 4.5% | 3.04 | 49% | 347 | 10.1% | [-0.53, +0.66] |
| D1 | Cent | **BASE** | +1.53% | +0.214 | +0.18 | +0.07 | 22.6% | 1.07 | +0.19 | 42.2% | 587 | 48.9 | 49.6% | — | 100% | 164 | — | — |
| D1 | Cent | **T03** | +2.18% | +0.221 | +0.22 | +0.06 | 34.7% | 0.00 | -2.30 | 0.0% | 297 | 24.8 | 97.4% | — | 100% | 1409 | — | — |
| D1 | Cent | Q07 | +1.38% | +0.238 | +0.16 | +0.07 | 19.2% | 1.11 | +0.28 | 43.6% | 353 | 29.4 | 29.6% | 4.70 | 48% | 79 | 24.9% | [-0.32, +0.78] |
| D1 | Cent | Q01 | +1.71% | +0.283 | +0.19 | +0.12 | 14.9% | 1.12 | +0.30 | 44.1% | 376 | 31.3 | 31.9% | 4.00 | 63% | 99 | 24.1% | [-0.28, +0.81] |
| D1 | Cent | Q02 | -0.61% | -0.061 | -0.04 | -0.02 | 29.6% | 0.98 | -0.06 | 42.0% | 352 | 29.3 | 29.4% | 1.37 | 53% | 74 | 33.2% | [-0.62, +0.51] |
| H4 | Std | **BASE** | -14.07% | -0.866 | -0.71 | -0.16 | 88.0% | 0.87 | -0.27 | 36.9% | 2988 | 249.0 | 48.0% | — | 100% | 1496 | — | — |
| H4 | Std | **T03** | -0.88% | +0.126 | +0.13 | -0.01 | 75.8% | 0.00 | -2.73 | 0.1% | 726 | 60.5 | 99.4% | — | 100% | 11369 | — | — |
| H4 | Std | Q07 | -8.52% | -0.701 | -0.45 | -0.12 | 69.2% | 0.87 | -0.27 | 38.2% | 1813 | 151.1 | 27.0% | 4.99 | 47% | 625 | 114.2% | [-1.24, -0.17] |
| H4 | Std | Q01 | -8.02% | -0.746 | -0.43 | -0.11 | 71.3% | 0.85 | -0.31 | 38.9% | 1474 | 122.8 | 22.2% | 5.28 | 45% | 341 | 105.6% | [-1.33, -0.14] |
| H4 | Std | Q02 | -8.50% | -0.733 | -0.45 | -0.12 | 71.6% | 0.85 | -0.31 | 37.5% | 1618 | 134.8 | 25.8% | 2.19 | 44% | 482 | 117.6% | [-1.28, -0.16] |
| H4 | Cent | **BASE** | -17.42% | -0.762 | -0.65 | -0.19 | 93.4% | 0.90 | -0.26 | 38.2% | 3471 | 289.2 | 53.8% | — | 100% | 1013 | — | — |
| H4 | Cent | **T03** | -2.58% | +0.086 | +0.08 | -0.03 | 79.6% | 0.00 | -2.48 | 0.1% | 784 | 65.3 | 99.3% | — | 100% | 7576 | — | — |
| H4 | Cent | Q07 | -10.65% | -0.620 | -0.42 | -0.14 | 78.3% | 0.89 | -0.30 | 38.9% | 1990 | 165.8 | 29.3% | 5.11 | 49% | 497 | 142.2% | [-1.17, -0.10] |
| H4 | Cent | Q01 | -12.54% | -0.880 | -0.52 | -0.15 | 84.1% | 0.83 | -0.46 | 38.8% | 1540 | 128.3 | 23.3% | 5.20 | 47% | 334 | 155.4% | [-1.47, -0.28] |
| H4 | Cent | Q02 | -10.79% | -0.705 | -0.44 | -0.14 | 79.7% | 0.87 | -0.36 | 38.0% | 1654 | 137.8 | 26.0% | 2.26 | 43% | 394 | 140.9% | [-1.25, -0.13] |
| H1 | Std | **BASE** | -65.58% | -2.702 | -2.14 | -0.66 | 99.9% | 0.82 | -0.34 | 35.3% | 6671 | 1111.8 | 43.1% | — | 100% | 2684 | — | — |
| H1 | Std | **T03** | -37.23% | -0.564 | -0.56 | -0.39 | 95.0% | 0.00 | -2.06 | 0.2% | 1351 | 225.2 | 99.2% | — | 100% | 19080 | — | — |
| H1 | Std | Q07 | -51.80% | -2.823 | -1.61 | -0.52 | 98.8% | 0.74 | -0.50 | 35.4% | 3452 | 575.3 | 20.2% | 4.19 | 37% | 917 | 355.5% | [-3.69, -2.04] |
| H1 | Std | Q01 | -51.25% | -2.777 | -1.52 | -0.52 | 98.8% | 0.74 | -0.52 | 34.9% | 3234 | 539.0 | 18.8% | 5.01 | 49% | 950 | 345.1% | [-3.62, -1.92] |
| H1 | Std | Q02 | -50.44% | -2.600 | -1.47 | -0.51 | 98.6% | 0.76 | -0.48 | 34.5% | 3375 | 562.5 | 21.7% | 1.36 | 44% | 1144 | 330.4% | [-3.47, -1.78] |
| H1 | Cent | **BASE** | -71.04% | -2.632 | -2.05 | -0.71 | 100.0% | 0.82 | -0.38 | 35.4% | 6588 | 1098.0 | 41.5% | — | 100% | 2767 | — | — |
| H1 | Cent | **T03** | -33.93% | -0.435 | -0.43 | -0.37 | 92.8% | 0.00 | -2.18 | 0.3% | 1164 | 194.0 | 99.4% | — | 100% | 15505 | — | — |
| H1 | Cent | Q07 | -55.77% | -2.568 | -1.49 | -0.56 | 99.3% | 0.76 | -0.54 | 35.9% | 3478 | 579.7 | 20.1% | 4.27 | 38% | 961 | 384.1% | [-3.41, -1.75] |
| H1 | Cent | Q01 | -56.49% | -2.775 | -1.49 | -0.57 | 99.4% | 0.74 | -0.59 | 34.8% | 3167 | 527.8 | 18.2% | 5.01 | 49% | 1016 | 379.2% | [-3.67, -1.94] |
| H1 | Cent | Q02 | -54.55% | -2.478 | -1.39 | -0.55 | 99.2% | 0.77 | -0.52 | 34.7% | 3389 | 564.8 | 21.4% | 1.38 | 44% | 1212 | 360.4% | [-3.34, -1.64] |

## 3. Statistical Validation (DSR, White's Reality Check & Hansen SPA)

Mandatory complexity check: **Q01 and Q02 must beat Q07**, not only the unfiltered base. Stationary bootstrap uses 1,000 resamples (avg_block = 10 on D1, 24 on H4, 48 on H1). DSR uses each candidate's full WF trial count (n_trials = 84 per cell; global DSR over 7,284 trials is strictly lower).

| Base | TF | Profile | Cand | OOS Sh | dSh vs Base | dSh vs Q07 | DSR | RC p (Base) | SPA p (Base) | RC p (Q07) | SPA p (Q07) | RC p (T03) | RC p (Flat) |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| T01 | D1 | Std | Q07 | +0.107 | -0.059 | — | 0.017 | 0.666 | 1.000 | — | — | 0.978 | 0.367 |
| T01 | D1 | Std | Q01 | -0.175 | -0.342 | -0.282 | 0.001 | 0.800 | 1.000 | 0.777 | 1.000 | 0.990 | 0.735 |
| T01 | D1 | Std | Q02 | -0.105 | -0.271 | -0.212 | 0.002 | 0.775 | 1.000 | 0.736 | 1.000 | 0.989 | 0.646 |
| T01 | D1 | Cent | Q07 | -0.034 | +0.319 | — | 0.005 | 0.108 | 0.108 | — | — | 0.613 | 0.550 |
| T01 | D1 | Cent | Q01 | -0.180 | +0.173 | -0.146 | 0.001 | 0.235 | 0.235 | 0.669 | 1.000 | 0.749 | 0.735 |
| T01 | D1 | Cent | Q02 | +0.038 | +0.391 | +0.073 | 0.010 | 0.066 | 0.066 | 0.427 | 0.427 | 0.532 | 0.458 |
| T01 | H4 | Std | Q07 | -0.658 | +0.032 | — | 0.000 | 0.342 | 0.342 | — | — | 1.000 | 0.992 |
| T01 | H4 | Std | Q01 | -0.401 | +0.288 | +0.257 | 0.000 | 0.080 | 0.080 | 0.170 | 0.170 | 0.968 | 0.915 |
| T01 | H4 | Std | Q02 | -0.470 | +0.220 | +0.188 | 0.000 | 0.108 | 0.108 | 0.262 | 0.262 | 0.979 | 0.946 |
| T01 | H4 | Cent | Q07 | -0.251 | -0.165 | — | 0.000 | 0.730 | 1.000 | — | — | 0.927 | 0.801 |
| T01 | H4 | Cent | Q01 | +0.022 | +0.107 | +0.272 | 0.008 | 0.350 | 0.350 | 0.175 | 0.175 | 0.737 | 0.460 |
| T01 | H4 | Cent | Q02 | -0.122 | -0.037 | +0.128 | 0.002 | 0.515 | 1.000 | 0.325 | 0.325 | 0.834 | 0.659 |
| T01 | H1 | Std | Q07 | -1.139 | -0.260 | — | 0.000 | 0.742 | 1.000 | — | — | 0.999 | 1.000 |
| T01 | H1 | Std | Q01 | -2.164 | -1.285 | -1.024 | 0.000 | 0.989 | 1.000 | 0.972 | 1.000 | 1.000 | 1.000 |
| T01 | H1 | Std | Q02 | -0.775 | +0.104 | +0.364 | 0.000 | 0.243 | 0.243 | 0.104 | 0.104 | 0.970 | 0.975 |
| T01 | H1 | Cent | Q07 | -0.948 | -0.257 | — | 0.000 | 0.680 | 1.000 | — | — | 0.987 | 0.986 |
| T01 | H1 | Cent | Q01 | -1.426 | -0.735 | -0.478 | 0.000 | 0.899 | 1.000 | 0.784 | 1.000 | 0.995 | 1.000 |
| T01 | H1 | Cent | Q02 | -1.156 | -0.465 | -0.208 | 0.000 | 0.730 | 1.000 | 0.546 | 1.000 | 0.993 | 0.996 |
| BB_REV | D1 | Std | Q07 | +0.169 | +0.177 | — | 0.029 | 0.177 | 0.177 | — | — | 0.978 | 0.303 |
| BB_REV | D1 | Std | Q01 | -0.119 | -0.111 | -0.288 | 0.002 | 0.762 | 1.000 | 0.953 | 1.000 | 0.985 | 0.690 |
| BB_REV | D1 | Std | Q02 | +0.047 | +0.055 | -0.122 | 0.011 | 0.323 | 0.323 | 0.735 | 1.000 | 0.981 | 0.447 |
| BB_REV | D1 | Cent | Q07 | +0.238 | +0.024 | — | 0.049 | 0.557 | 1.000 | — | — | 0.642 | 0.213 |
| BB_REV | D1 | Cent | Q01 | +0.283 | +0.069 | +0.045 | 0.067 | 0.500 | 0.500 | 0.389 | 0.389 | 0.608 | 0.152 |
| BB_REV | D1 | Cent | Q02 | -0.061 | -0.275 | -0.300 | 0.004 | 0.868 | 1.000 | 0.868 | 1.000 | 0.799 | 0.603 |
| BB_REV | H4 | Std | Q07 | -0.701 | +0.165 | — | 0.000 | 0.057 | 0.057 | — | — | 0.919 | 0.995 |
| BB_REV | H4 | Std | Q01 | -0.746 | +0.119 | -0.045 | 0.000 | 0.047 | 0.047 | 0.470 | 0.470 | 0.908 | 0.993 |
| BB_REV | H4 | Std | Q02 | -0.733 | +0.133 | -0.032 | 0.000 | 0.058 | 0.058 | 0.539 | 1.000 | 0.910 | 0.993 |
| BB_REV | H4 | Cent | Q07 | -0.620 | +0.142 | — | 0.000 | 0.071 | 0.071 | — | — | 0.901 | 0.989 |
| BB_REV | H4 | Cent | Q01 | -0.880 | -0.118 | -0.260 | 0.000 | 0.203 | 0.203 | 0.740 | 1.000 | 0.941 | 0.998 |
| BB_REV | H4 | Cent | Q02 | -0.705 | +0.057 | -0.086 | 0.000 | 0.095 | 0.095 | 0.554 | 1.000 | 0.905 | 0.995 |
| BB_REV | H1 | Std | Q07 | -2.823 | -0.121 | — | 0.000 | 0.004 | 0.004 | — | — | 0.956 | 1.000 |
| BB_REV | H1 | Std | Q01 | -2.777 | -0.075 | +0.046 | 0.000 | 0.001 | 0.001 | 0.475 | 0.475 | 0.943 | 1.000 |
| BB_REV | H1 | Std | Q02 | -2.600 | +0.103 | +0.224 | 0.000 | 0.000 | 0.000 | 0.375 | 0.375 | 0.926 | 1.000 |
| BB_REV | H1 | Cent | Q07 | -2.568 | +0.064 | — | 0.000 | 0.001 | 0.001 | — | — | 0.984 | 1.000 |
| BB_REV | H1 | Cent | Q01 | -2.775 | -0.143 | -0.207 | 0.000 | 0.002 | 0.002 | 0.585 | 1.000 | 0.990 | 1.000 |
| BB_REV | H1 | Cent | Q02 | -2.478 | +0.154 | +0.090 | 0.000 | 0.000 | 0.000 | 0.403 | 0.403 | 0.970 | 1.000 |

## 4. Cost Sensitivity (1.0x / 1.5x / 2.0x Spread Stress) & Parameter Sensitivity

Evaluated on the modal IS-selected configuration (cost stress) and across all 6 pre-declared grid configurations (parameter sensitivity) over the dev OOS folds.

| Base | TF | Profile | Cand | Modal Config (IS folds/12) | Sh 1.0x | Sh 1.5x | Sh 2.0x | Param Grid OOS Sh [min, max] | Grid Positive Count |
|---|---|---|---|---|---:|---:|---:|---|---:|
| T01 | D1 | Std | Q07 | adx_thresh=15.0, vol_cap=0.85 (6/12) | +0.169 | +0.277 | +0.315 | [-0.11, +0.32] | 3/6 |
| T01 | D1 | Std | Q01 | n_states=2, prob_thresh=0.5, rule=allow_high_vol (5/12) | +0.000 | +0.000 | +0.000 | [-0.03, +0.09] | 3/6 |
| T01 | D1 | Std | Q02 | jump_penalty=10.0, n_states=2, rule=allow_high_vol (4/12) | -0.072 | +0.174 | -0.289 | [-0.07, +0.43] | 5/6 |
| T01 | D1 | Cent | Q07 | adx_thresh=25.0, vol_cap=0.85 (4/12) | -0.024 | -0.084 | -0.096 | [-0.32, +0.10] | 2/6 |
| T01 | D1 | Cent | Q01 | n_states=2, prob_thresh=0.5, rule=avoid_high_vol (5/12) | +0.038 | -0.019 | -0.065 | [-0.47, +0.04] | 1/6 |
| T01 | D1 | Cent | Q02 | jump_penalty=30.0, n_states=2, rule=avoid_high_vol (5/12) | -0.030 | -0.020 | -0.040 | [-0.28, +0.05] | 1/6 |
| T01 | H4 | Std | Q07 | adx_thresh=20.0, vol_cap=1.0 (4/12) | -0.538 | -0.786 | -0.926 | [-0.89, -0.34] | 0/6 |
| T01 | H4 | Std | Q01 | n_states=3, prob_thresh=0.5, rule=avoid_extreme_vol (4/12) | -0.540 | -0.708 | -0.968 | [-0.68, -0.52] | 0/6 |
| T01 | H4 | Std | Q02 | jump_penalty=30.0, n_states=2, rule=avoid_high_vol (4/12) | -0.486 | -0.601 | -0.836 | [-0.56, -0.24] | 0/6 |
| T01 | H4 | Cent | Q07 | adx_thresh=15.0, vol_cap=0.85 (5/12) | -0.297 | -0.571 | -0.772 | [-0.80, -0.01] | 0/6 |
| T01 | H4 | Cent | Q01 | n_states=3, prob_thresh=0.65, rule=avoid_extreme_vol (5/12) | -0.049 | -0.249 | -0.385 | [-0.47, -0.05] | 0/6 |
| T01 | H4 | Cent | Q02 | jump_penalty=10.0, n_states=2, rule=avoid_high_vol (5/12) | -0.083 | -0.277 | -0.339 | [-0.20, -0.01] | 0/6 |
| T01 | H1 | Std | Q07 | adx_thresh=20.0, vol_cap=1.0 (5/12) | -1.223 | -1.695 | -2.929 | [-1.72, -1.22] | 0/6 |
| T01 | H1 | Std | Q01 | n_states=2, prob_thresh=0.5, rule=avoid_high_vol (3/12) | -2.419 | -3.135 | -4.550 | [-2.42, -1.30] | 0/6 |
| T01 | H1 | Std | Q02 | jump_penalty=30.0, n_states=2, rule=avoid_high_vol (4/12) | -0.782 | -1.206 | -2.188 | [-1.47, -0.78] | 0/6 |
| T01 | H1 | Cent | Q07 | adx_thresh=20.0, vol_cap=1.0 (4/12) | -1.198 | -1.699 | -2.267 | [-1.93, -1.04] | 0/6 |
| T01 | H1 | Cent | Q01 | n_states=3, prob_thresh=0.65, rule=avoid_extreme_vol (4/12) | -1.183 | -2.168 | -3.018 | [-2.26, -1.16] | 0/6 |
| T01 | H1 | Cent | Q02 | jump_penalty=10.0, n_states=2, rule=avoid_high_vol (4/12) | -1.004 | -1.965 | -3.080 | [-1.67, -0.62] | 0/6 |
| BB_REV | D1 | Std | Q07 | adx_thresh=20.0, vol_cap=0.65 (8/12) | +0.224 | +0.362 | +0.289 | [+0.05, +0.27] | 6/6 |
| BB_REV | D1 | Std | Q01 | n_states=2, prob_thresh=0.5, rule=calm_only (9/12) | +0.031 | +0.090 | +0.088 | [-0.08, +0.03] | 4/6 |
| BB_REV | D1 | Std | Q02 | jump_penalty=5.0, n_states=2, rule=calm_only (9/12) | +0.120 | +0.133 | +0.088 | [-0.17, +0.12] | 3/6 |
| BB_REV | D1 | Cent | Q07 | adx_thresh=30.0, vol_cap=0.65 (5/12) | +0.402 | +0.343 | +0.308 | [-0.02, +0.40] | 5/6 |
| BB_REV | D1 | Cent | Q01 | n_states=3, prob_thresh=0.65, rule=avoid_extreme_vol (6/12) | +0.269 | +0.209 | +0.148 | [+0.02, +0.27] | 6/6 |
| BB_REV | D1 | Cent | Q02 | jump_penalty=30.0, n_states=3, rule=calm_only (5/12) | -0.223 | -0.257 | -0.310 | [-0.22, +0.14] | 2/6 |
| BB_REV | H4 | Std | Q07 | adx_thresh=30.0, vol_cap=0.65 (6/12) | -0.628 | -0.937 | -1.295 | [-0.95, -0.62] | 0/6 |
| BB_REV | H4 | Std | Q01 | n_states=3, prob_thresh=0.5, rule=calm_only (4/12) | -0.775 | -1.067 | -1.332 | [-0.90, -0.74] | 0/6 |
| BB_REV | H4 | Std | Q02 | jump_penalty=30.0, n_states=3, rule=calm_only (3/12) | -0.933 | -1.145 | -1.301 | [-1.05, -0.78] | 0/6 |
| BB_REV | H4 | Cent | Q07 | adx_thresh=30.0, vol_cap=0.65 (6/12) | -0.571 | -0.938 | -1.242 | [-0.87, -0.57] | 0/6 |
| BB_REV | H4 | Cent | Q01 | n_states=3, prob_thresh=0.5, rule=calm_only (4/12) | -0.800 | -1.203 | -1.499 | [-1.01, -0.73] | 0/6 |
| BB_REV | H4 | Cent | Q02 | jump_penalty=10.0, n_states=3, rule=calm_only (4/12) | -0.810 | -1.131 | -1.436 | [-1.18, -0.81] | 0/6 |
| BB_REV | H1 | Std | Q07 | adx_thresh=20.0, vol_cap=0.65 (5/12) | -2.229 | -3.643 | -4.616 | [-2.99, -2.23] | 0/6 |
| BB_REV | H1 | Std | Q01 | n_states=3, prob_thresh=0.65, rule=calm_only (4/12) | -2.244 | -3.635 | -4.594 | [-3.09, -2.15] | 0/6 |
| BB_REV | H1 | Std | Q02 | jump_penalty=30.0, n_states=3, rule=calm_only (9/12) | -1.854 | -3.081 | -4.383 | [-3.13, -1.85] | 0/6 |
| BB_REV | H1 | Cent | Q07 | adx_thresh=20.0, vol_cap=0.65 (5/12) | -2.191 | -3.441 | -4.562 | [-2.95, -2.19] | 0/6 |
| BB_REV | H1 | Cent | Q01 | n_states=3, prob_thresh=0.65, rule=calm_only (4/12) | -2.194 | -3.544 | -4.728 | [-3.10, -2.12] | 0/6 |
| BB_REV | H1 | Cent | Q02 | jump_penalty=30.0, n_states=3, rule=calm_only (8/12) | -1.843 | -3.041 | -4.171 | [-3.14, -1.84] | 0/6 |

## 5. One-Shot Locked Holdout Results (2025-01-01 to 2026-11-12/13)

Evaluated strictly **once** per nominated modal configuration (HMM/Jump models refitted solely on <= 2024-12-31, with causal warm-up prefix and trading disabled prior to 2025-01-01 00:00 UTC).

| Base | TF | Profile | BASE HO Sh (CAGR / DD) | Q07 HO Sh (CAGR / DD / Tr) | Q01 HO Sh (CAGR / DD / Tr) | Q02 HO Sh (CAGR / DD / Tr) |
|---|---|---|---|---|---|---|
| T01 | D1 | Std | -0.66 (-5.3% / 13.9%) | -0.47 (-3.2% / 10.8% / 26) | -0.88 (-1.5% / 4.1% / 3) | -0.95 (-1.2% / 2.7% / 6) |
| T01 | D1 | Cent | -0.46 (-8.2% / 23.3%) | +0.09 (+0.2% / 18.7% / 95) | -1.37 (-14.0% / 29.2% / 121) | +0.13 (+0.8% / 23.9% / 94) |
| T01 | H4 | Std | -0.98 (-27.0% / 57.4%) | -1.61 (-32.7% / 61.0% / 415) | -1.40 (-32.3% / 63.4% / 413) | -1.09 (-24.5% / 52.8% / 323) |
| T01 | H4 | Cent | -1.01 (-33.6% / 62.4%) | +0.24 (+2.5% / 45.1% / 711) | -0.09 (-7.8% / 39.8% / 649) | -0.08 (-6.7% / 41.3% / 573) |
| T01 | H1 | Std | -2.06 (-67.6% / 90.6%) | -2.21 (-66.5% / 89.6% / 1276) | -2.74 (-67.5% / 90.2% / 1584) | -2.40 (-66.5% / 92.1% / 1120) |
| T01 | H1 | Cent | -0.71 (-50.4% / 86.5%) | -0.40 (-37.8% / 80.6% / 2475) | -1.83 (-66.1% / 92.0% / 2579) | -1.63 (-63.4% / 90.3% / 2284) |
| BB_REV | D1 | Std | +1.01 (+4.7% / 2.7%) | -0.55 (-1.3% / 4.8% / 14) | +1.15 (+5.0% / 2.7% / 23) | +1.07 (+4.7% / 2.7% / 24) |
| BB_REV | D1 | Cent | +0.10 (+0.5% / 8.7%) | +0.46 (+3.2% / 7.4% / 75) | +0.88 (+6.4% / 6.0% / 76) | +0.48 (+2.7% / 8.4% / 38) |
| BB_REV | H4 | Std | -0.70 (-11.8% / 35.5%) | -0.53 (-7.2% / 24.5% / 321) | -0.16 (-2.0% / 12.8% / 208) | -0.09 (-1.6% / 19.7% / 243) |
| BB_REV | H4 | Cent | -0.91 (-20.1% / 48.9%) | -0.21 (-4.8% / 24.7% / 327) | -0.00 (-0.8% / 16.1% / 208) | -0.87 (-13.2% / 29.1% / 295) |
| BB_REV | H1 | Std | -3.61 (-63.9% / 86.0%) | -3.23 (-48.0% / 72.4% / 891) | -3.40 (-44.1% / 70.4% / 612) | -3.11 (-47.6% / 72.8% / 861) |
| BB_REV | H1 | Cent | -4.13 (-82.0% / 96.4%) | -3.17 (-54.6% / 78.8% / 884) | -3.52 (-50.2% / 76.9% / 605) | -3.01 (-52.1% / 77.2% / 841) |

**Holdout Consistency Assessment:** Holdout confirms the dev OOS failure across every horizon. On T01, Q01 collapses to -1.37 on D1 Cent (vs Base -0.46, Q07 +0.09, Q02 +0.13) and -1.83..-2.74 on H1. The lone bright spot — BB_REV D1 Cent (Q01 +0.88, Q02 +0.48, Q07 +0.46 vs Base +0.10) — rests on only 38–76 trades over 22 months and follows a dev OOS period with DSR <= 0.067 and RC_p >= 0.500, making it insufficient to overturn the FAIL verdicts.

## 6. Key Visualizations

- plots/equity_d1_swing.png — Stitched OOS equity curves for D1 Swing (T01 & BB_REV x Exness Standard & Exness Standard Cent).
- plots/equity_h4_h1_cent.png — Stitched OOS equity curves for H4 Swing and H1 Intraday on Exness Standard Cent, illustrating severe turnover/spread drag.
- plots/regime_comparison_summary.png — Delta OOS Sharpe vs Base and Regime-Switch Frequency (switches per 100 symbol-bars) across all 12 cells.

## 7. Limitations, Swap Assumptions & Harness Notes

- **Swaps / Financing:** Live Exness swap tables are not publicly published and require an active MT5 connection; per PLAN.md, harness default SwapRateConfig (zero fixed-point swap) was used for both trend and reversion tests. Including realistic negative retail broker swaps on multi-day D1/H4 positions would **further reduce** net Sharpe, strengthening our FAIL verdicts.
- **MISSING_FX_RATE on AUDCAD:** Because USDCAD was not part of the loaded 8-symbol / 6-symbol universe dict, AUDCAD signals were skipped identically across BASE, Q07, Q01, and Q02 (130–612 skips on D1). All relative comparisons remain strictly apples-to-apples on the remaining 7 Trend / 5 Reversion active instruments.
- **Harness Issues Verified & Documented (HARNESS_ISSUES.md):** (1) Verified all 8 symbols across D1/H4/H1 load as datetime64[ns, UTC] (zero datetime64[us, UTC] / 1970 corruption). (2) Worked around run_walk_forward lacking pre-OOS warm-up bars via WarmupGatedStrategy + causal IS-tail warm-up prefixes, verified with verify_no_lookahead.
- **Entry-Only vs Active-Flattening Design Note:** Our test enforced uniform active regime-flattening (direction=0 when regime turns blocked) across Q07, Q01, and Q02. Because regime-exit flattening increased T01 trade churn on H4/H1, if APEX ever revisits a lightweight D1 risk filter in a later gate, an **entry-gate-only** variant (suppressing new entries in unfavourable regimes without force-closing open winners) or **Q02's low-switch jump penalty** paired with a genuinely profitable base strategy would be the only defensible direction — not complex HMMs.

# Project APEX — Gate 3 Specialist A Report (Trend & Breakout)

**Specialist:** A (Trend & Breakout)  
**Folder:** `research/gate3/strategies/A-trend/`  
**Date:** 2026-12-25 (UTC)  
**Total Trials Logged:** **1,628** across 3 `TrialsLedger` files (`trials_A_d1.jsonl`: 730; `trials_A_h4_h1.jsonl`: 556; `trials_A_t09.jsonl`: 342)  
**Causality Verification:** All 6 strategy/wrapper configurations passed `apexbt.verify_no_lookahead` (`OK`).

---

## 1. Executive Summary & Per-Candidate Verdicts

| Candidate | Scope & Horizons | Exness Standard Cent ($500 / 50k USC) | Exness Standard ($500 USD) | Overall Verdict | Core Reason |
|---|---|---|---|---|---|
| **T02** Multi-Horizon Trend Blend (HOP 2017) | 20 Cent / 21 Std symbols (D1, H4); 8 core symbols (H1) | **FAIL** (D1 OOS SR `0.072`, HO `-0.166`; H4 OOS `0.105`; H1 OOS `-0.561`) | **FAIL** (D1 29,877 min-lot skips, HO 0 trades; H4 OOS `-0.874`; H1 OOS `0.033`) | **FAIL** | Loses to T01 & T03 OOS on every horizon; DSR `0.000–0.145`; RC/SPA vs T03 `p = 0.54–0.97`; only 7/20 instruments positive standalone. |
| **T01** Single-Lookback TSMOM Baseline | Same universes (D1, H4, H1) | **FAIL** (baseline only; D1 OOS SR `0.140`, H4 `0.218`, H1 `0.171`) | **FAIL** (D1 8,818 min-lot skips, 14 trades in 11y; H4 `0.327`, HO `-0.234`) | **FAIL (Baseline)** | Weak risk-adjusted edge under 2% open-risk cap; high drawdowns (`23%–61%`); serves as benchmark. |
| **T09** BTC Donchian Ensemble (ZPB style) | `BTCUSD` (D1, H4, H1) | **MARGINAL** (D1 OOS SR `0.882`, HO `0.453`; H4 OOS `0.796`, HO `0.857`; H1 OOS `1.123`, HO `0.380`) | **FAIL** (D1 0 trades / 1,611 skips; H4 5,803 skips / HO 0 tr; H1 16,278 skips / HO `-0.611`) | **MARGINAL (Cent only) / FAIL (Std)** | Strong OOS & bear-market holdout (+3.0% to +10.4% while spot BTC fell -48.0%), 2x cost-robust, flat param surface, significant vs cash (`p <= 0.042`), **but** DSR `0.18–0.39` (< 0.95) and RC/SPA vs T03/T01 `p > 0.10`. |
| **DR-04** EWMA Vol-Scaling Overlay (P01/P02/M08) | T02 with `VolOverlayConfig` (10% & 15% target, HL=20) | **REJECT** (D1 SR `+0.119 -> -0.217`; H4 `+0.472 -> +0.002`; H1 `+0.117 -> -0.268`) | **REJECT** (D1 trades `14 -> 0`, 37,269 skips; H4 trades `173 -> 17`) | **REJECT (Keep OFF)** | Strictly degrades Sharpe on Cent across all horizons and causes total min-lot collapse on Standard; fixed-fractional ATR sizing already normalizes per-trade vol. |

---

## 2. Candidate T02 (Multi-Horizon Trend Blend) & T01 (Baseline)

### 2.1 Walk-Forward Out-of-Sample Metrics (Locked Holdout 2025+ Excluded)

*Walk-forward setup (rolling, pre-OOS causal warmup):*
- **D1:** Dev `2011-01-01` -> `2024-12-31`, `is=756, oos=252, step=252` (11 annual OOS folds, 2014–2024), 20 Cent / 21 Std symbols.
- **H4:** Dev `2015-01-01` -> `2024-12-31`, `is=4680, oos=1560, step=1560` (7 annual OOS folds, 2018–2024), 20 symbols.
- **H1 (intraday analogue):** Dev `2020-01-01` -> `2024-12-31`, `is=6240, oos=3120, step=3120` (8 semi-annual OOS folds, 2021–2024), 8 core multi-asset symbols (`EURUSD, GBPUSD, USDJPY, AUDUSD, USDCAD, XAUUSD, WTI, BTCUSD`) for sane runtime.

| Profile × Horizon | Strategy | CAGR % | Sharpe | Sortino | Calmar | Max DD % | PF | Exp ($) | Win % | Trades | Costs / Swaps ($) | Skips (Top Reason) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Cent D1** | **T02** | 0.26 | **0.072** | 0.075 | 0.013 | 20.61 | 0.379 | -1.10 | 15.4 | 357 | $20.60 / -$65.30 | 12,702 (MAX_POS: 11,375) |
| Cent D1 | T01 Baseline | 0.74 | 0.140 | 0.152 | 0.032 | 23.02 | 0.162 | -1.81 | 9.3 | 257 | $17.89 / -$24.79 | 4,199 (MAX_POS: 2,871) |
| Cent D1 | T03 Hist-Mean | 0.59 | 0.132 | 0.139 | 0.027 | 21.53 | 0.000 | -2.55 | 0.0 | 187 | $9.48 / -$14.52 | 4,181 (MAX_POS: 3,179) |
| Cent D1 | B&H (harness) | 2.85 | 0.411 | 0.330 | 0.164 | 17.41 | 0.000 | -3.05 | 0.0 | 66 | $9.29 / -$5.88 | 357 (AGG_RISK: 303) |
| **Std D1** | **T02** | 0.53 | **0.352** | 0.088 | 0.127 | 4.20 | 0.136 | -1.61 | 25.0 | **20** | $6.32 / -$1.72 | **29,877 (MIN_LOT: 29,877)** |
| Std D1 | T01 Baseline | 0.43 | 0.269 | 0.084 | 0.071 | 6.00 | 0.000 | -4.09 | 0.0 | **14** | $5.08 / -$2.33 | **8,818 (MIN_LOT: 8,818)** |
| **Cent H4** | **T02** | 0.27 | **0.105** | 0.093 | 0.006 | 43.59 | 0.424 | -1.44 | 5.0 | 338 | $41.19 / -$87.37 | 5,842 (MAX_POS: 4,061) |
| Cent H4 | T01 Baseline | — | 0.218 | — | — | 53.97 | — | — | — | 269 | — | 2,094 |
| Cent H4 | T03 Hist-Mean | — | 0.200 | — | — | 39.26 | — | — | — | 242 | — | — |
| **Std H4** | **T02** | -6.89 | **-0.874** | -0.463 | -0.118 | 58.49 | 0.150 | -2.72 | 3.7 | 134 | $35.27 / -$35.03 | **6,954 (MIN_LOT: 6,557)** |
| Std H4 | T01 Baseline | — | 0.327 | — | — | 33.81 | — | — | — | 108 | — | 2,304 |
| **Cent H1** | **T02** | -20.25 | **-0.561** | -0.517 | -0.253 | 79.97 | 0.762 | -0.45 | 16.7 | 1,756 | $299.14 / -$176.74 | 6,032 (MAX_POS: 4,721) |
| Cent H1 | T01 Baseline | — | 0.171 | — | — | 50.29 | — | — | — | 1,230 | — | 6,048 |
| Cent H1 | T03 Hist-Mean | — | 0.304 | — | — | 47.63 | — | — | — | 591 | — | — |
| **Std H1** | **T02** | -1.85 | **0.033** | 0.026 | -0.034 | 53.94 | 0.921 | -0.15 | 18.3 | 1,098 | $237.24 / -$153.82 | **8,680 (MIN_LOT: 6,760)** |
| Std H1 | T01 Baseline | — | 0.202 | — | — | 61.09 | — | — | — | 923 | — | 7,570 |

*(Note: Closed-trade PF/Expectancy on multi-fold stitched trend runs appear lower than total equity return because profitable trend positions still open at fold boundaries are marked-to-market in the equity curve rather than booked as closed trades. All Sharpe/CAGR/DD/RC/SPA tests use exact mark-to-market bar returns.)*

### 2.2 T02 Statistical Validation (DSR, Reality Check, SPA, Monte Carlo, Bootstrap)

| Profile × Horizon | Trials (N) | DSR | Expected Max SR | Bootstrap SR 95% CI | MC Max DD p95 % | White RC vs T03 (p) | Hansen SPA vs T03 (p) | White RC vs T01 (p) |
|---|---:|---:|---:|---|---:|---:|---:|---:|
| **Cent D1** | 264 | **0.006** | 0.610 | `[-0.317, +0.445]` | 90.56 | 0.538 | 1.000 | 0.582 |
| **Std D1** | 713 | **0.145** | 0.527 | `[+0.050, +0.648]` | 6.96 | 0.282 | 0.282 | 0.340 |
| **Cent H4** | 120 | **0.012** | 0.808 | `[-0.475, +0.733]` | 136.21 | 0.564 | 1.000 | 0.664 |
| **Std H4** | 247 | **0.000** | 0.883 | `[-1.504, -0.257]` | 77.95 | 0.728 | 1.000 | 0.994 |
| **Cent H1** | 398 | **0.000** | 1.199 | `[-1.364, +0.231]` | 183.88 | 0.966 | 1.000 | 0.942 |
| **Std H1** | 549 | **0.001** | 1.238 | `[-0.744, +0.782]` | 79.47 | 0.586 | 1.000 | 0.676 |

### 2.3 T02 One-Shot Locked Holdout (2025-01-01 -> End)

| Profile × Horizon | T02 Nominated Params | T02 Holdout SR | T02 Return % | T02 Max DD % | T02 Trades (Skips) | T01 Holdout SR | T03 Holdout SR |
|---|---|---:|---:|---:|---|---:|---:|
| **Cent D1** | `reb=5, stop=1.5, str=0.5` | **-0.166** | -5.89 | 17.78 | 93 | +0.329 | +0.227 |
| **Std D1** | `reb=5, stop=1.5, str=0.5` | **0.000** | 0.00 | 0.00 | **0 (6,915 MIN_LOT)** | +0.431 (1 tr) | 0.000 (0 tr) |
| **Cent H4** | `reb=30, stop=2.5, str=1.0` | **+0.465** | +24.45 | 42.17 | 86 | +0.143 | -0.075 |
| **Std H4** | `reb=30, stop=2.5, str=0.5` | **-0.092** | -1.17 | 6.24 | **1** | -0.234 | -0.951 |
| **Cent H1** | `(48,144,480), stop=2.5, str=1.0` | **+0.131** | +0.35 | 38.26 | 539 | -0.799 | +0.213 |
| **Std H1** | `(24,72,240), stop=2.5, str=0.5` | **+0.186** | +4.33 | 22.49 | 248 | -0.499 | -0.756 |

### 2.4 T02 Single-Instrument Standalone Contribution (D1, 2014–2024 OOS, Live FX Conversion)

Run standalone per symbol (`slot_strength=1.0`, `reb=5`, `stop=1.5×ATR`, with live USD majors supplied solely for quote-currency conversion):

| Symbol | Cent Standalone SR | Cent Return % | Cent Trades | Std Standalone SR | Std Trades | Std `MIN_LOT` Skips |
|---|---:|---:|---:|---:|---:|---:|
| **BTCUSD** | **+0.606** | +230.15 | 110 | +0.490 | 43 | 480 |
| **WTI** | **+0.510** | +49.88 | 83 | 0.000 | 0 | 520 |
| **BRENT** | **+0.254** | +21.20 | 95 | 0.000 | 0 | 577 |
| **EURUSD** | **+0.207** | +15.39 | 95 | 0.000 | 0 | 576 |
| **USDJPY** | **+0.199** | +14.60 | 102 | -0.160 | 1 | 575 |
| GBPUSD | +0.066 | +2.51 | 103 | 0.000 | 0 | 577 |
| AUDUSD | +0.054 | +1.58 | 103 | 0.000 | 0 | 577 |
| CHFJPY | -0.054 | -8.46 | 104 | 0.000 | 0 | 577 |
| NZDUSD | -0.215 | -17.22 | 112 | 0.000 | 0 | 576 |
| XAUUSD | -0.217 | -18.25 | 104 | 0.000 | 0 | 577 |
| NZDJPY | -0.241 | -18.07 | 110 | 0.000 | 0 | 577 |
| USDCAD | -0.250 | -21.48 | 142 | 0.000 | 0 | 577 |
| XAGUSD | -0.399 | -28.04 | 129 | 0.000 | 0 | 577 |
| USDCHF | -0.410 | -35.87 | 130 | 0.000 | 0 | 576 |
| AUDCAD | -0.486 | -30.20 | 107 | +0.038 | 2 | 554 |
| GBPJPY | -0.502 | -32.48 | 125 | 0.000 | 0 | 577 |
| AUDJPY | -0.504 | -34.88 | 143 | 0.000 | 0 | 577 |
| EURJPY | -0.602 | -37.10 | 117 | 0.000 | 0 | 577 |
| GBPCHF | -0.664 | -39.19 | 137 | 0.000 | 0 | 577 |
| EURGBP | -0.825 | -45.09 | 134 | -0.376 | 1 | 576 |

**Key Takeaway:** Only **7 of 20** instruments are positive on Cent D1, and almost all standalone edge comes from `BTCUSD` and crude oil (`WTI/BRENT`). All 13 remaining FX crosses and metals are negative net of spreads and 1.5% p.a. financing drag. On Standard, 16 of 20 instruments execute **zero trades** over 11 years due to `MIN_LOT_EXCEEDS_BUDGET`.

---

## 3. DR-04 Resolution: EWMA Volatility-Scaling Overlay (P01/P02/M08)

Tested on nominated T02 configurations across D1, H4, and H1 on both profiles (`ewma_halflife_bars = 20`, `max_scale = 1.0`):

| Profile × Horizon | Overlay Setting | Sharpe | Max DD % | 95% CVaR % | Skewness | Trades | Skips |
|---|---|---:|---:|---:|---:|---:|---:|
| **Cent D1** | **Unscaled (OFF)** | **+0.119** | 37.82 | -1.287 | +0.370 | 469 | 17,315 |
| Cent D1 | EWMA Vol 10% | **-0.217** | 40.47 | -0.960 | -0.111 | 469 | 17,322 |
| Cent D1 | EWMA Vol 15% | **-0.107** | 40.70 | -1.032 | +0.113 | 461 | 17,314 |
| **Std D1** | **Unscaled (OFF)** | **+0.271** | 6.05 | -0.006 | -0.692 | 14 | 37,088 |
| Std D1 | EWMA Vol 10% | **0.000** | 0.00 | 0.000 | 0.000 | **0** | **37,269 (100% MIN_LOT)** |
| Std D1 | EWMA Vol 15% | **0.000** | 0.00 | 0.000 | 0.000 | **0** | **37,269 (100% MIN_LOT)** |
| **Cent H4** | **Unscaled (OFF)** | **+0.472** | 52.27 | -1.346 | — | 387 | 8,267 |
| Cent H4 | EWMA Vol 10% | **+0.002** | 49.50 | -0.986 | — | 394 | 8,234 |
| **Std H4** | **Unscaled (OFF)** | **+0.465** | 31.97 | -0.857 | — | 173 | 9,593 |
| Std H4 | EWMA Vol 10% | **+0.302** | 11.70 | -0.154 | — | **17** | **10,207** |
| **Cent H1** | **Unscaled (OFF)** | **+0.117** | 52.61 | -0.998 | — | 1,426 | 6,186 |
| Cent H1 | EWMA Vol 10% | **-0.268** | 65.11 | -0.849 | — | 1,468 | 5,973 |

**DR-04 Conclusion:** **REJECT the EWMA volatility-scaling overlay.** Fixed-fractional ATR sizing (`1% equity / (stop_atr × val_per_lot)`) already scales position size inversely with volatility. Multiplying the risk budget by an additional EWMA vol-scale factor (`<= 1.0`) double-penalizes trending high-vol regimes, strictly reduces Sharpe on Cent across every horizon, and collapses trade count to **zero** on Exness Standard D1 due to min-lot granularity.

---

## 4. Candidate T09: BTC Donchian Channel Ensemble (`BTCUSD`)

### 4.1 Walk-Forward OOS Metrics (2019-08 -> 2024-12, 5 Annual Folds)

| Profile × Horizon | Nominated Params | CAGR % | Sharpe | Sortino | Calmar | Max DD % | PF | Exp ($) | Win % | Trades | Costs / Swaps ($) | `MIN_LOT` Skips |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Cent D1** | `(10,20,40,80), 2×ATR, L/S` | 4.10 | **0.882** | 0.931 | 0.864 | **4.74** | 2.779 | +1.77 | 35.2 | 54 | $2.33 / -$7.13 | **0** |
| **Std D1** | `(10,20,40,80), 2×ATR, L/S` | 0.00 | **0.000** | 0.000 | 0.000 | 0.00 | 0.000 | 0.00 | 0.0 | **0** | $0.00 / $0.00 | **1,611 (100%)** |
| **Cent H4** | `(20,40,80,160), 3×ATR, L/S` | 4.48 | **0.796** | 0.740 | 0.602 | **7.44** | 1.274 | +0.25 | 25.2 | 206 | $18.67 / -$11.24 | **0** |
| **Std H4** | `(40,80,160,320), 3×ATR, LO` | 10.95 | 0.911 | — | — | — | — | — | — | 23 | — | **5,803 (99.6%)** |
| **Cent H1** | `(48,96,192,384), 3×ATR, LO` | 9.85 | **1.123** | 0.859 | 0.810 | **12.17** | 1.617 | +0.60 | 22.9 | 306 | $33.33 / -$15.89 | **0** |
| **Std H1** | `(48,96,192,384), 2×ATR, LO` | 3.66 | 0.448 | 0.205 | 0.188 | 19.54 | 1.263 | +0.52 | 18.5 | 135 | $45.83 / -$11.23 | **16,278 (99.2%)** |

### 4.2 T09 Benchmarks, Statistical Tests & True Spot BTC Buy-and-Hold Comparison

| Profile × Horizon | T09 OOS SR | T01 OOS SR | T03 OOS SR | True Spot BTC B&H SR (Max DD) | DSR (N) | Boot SR 95% CI | MC DD p95 % | RC vs Cash (p) | RC vs T03 (p) | RC vs T01 (p) |
|---|---:|---:|---:|---|---:|---|---:|---:|---:|---:|
| **Cent D1** | **0.882** | 0.216 | 0.614 | 0.967 (76.6% DD) | 0.392 (45) | `[+0.039, +1.704]` | 5.28 | **0.022** | 0.704 | 0.264 |
| **Cent H4** | **0.796** | 0.472 | 0.729 | 0.967 (76.6% DD) | 0.183 (159) | `[-0.040, +1.692]` | 12.22 | **0.042** | 0.896 | 0.740 |
| **Cent H1** | **1.123** | 0.686 | 0.446 | 0.967 (76.6% DD) | 0.362 (273) | `[+0.218, +1.951]` | 14.20 | **0.002** | 0.644 | 0.844 |

*(Note: Harness `BuyAndHoldStrategy` gets stopped out by its 1.0× ATR default stop and never re-enters—see `HARNESS_ISSUES.md` Issue #3. True unstopped spot BTC B&H over 2019-08 -> 2024-12 returned +816.0%, CAGR 51.0%, Sharpe 0.967, Max DD **76.63%**.)*

### 4.3 T09 One-Shot Locked Holdout (2025-01-01 -> 2026-12-24: -48.0% Spot BTC Bear Market!)

During the locked 2-year holdout, spot BTCUSD fell from **$94,592 -> $49,213** (**-47.97%**, Sharpe **-0.488**, Max DD **65.44%**):

| Profile × Horizon | T09 Holdout SR | T09 Return % | T09 Max DD % | T09 Trades | T01 Holdout SR | True Spot BTC B&H |
|---|---:|---:|---:|---:|---:|---|
| **Cent D1** | **+0.453** | **+2.95** | **4.01** | 31 | -0.430 (-3.5%) | -47.97% (SR -0.488, DD 65.4%) |
| **Cent H4** | **+0.857** | **+10.43** | **3.99** | 115 | -0.746 (-15.1%) | -47.97% (SR -0.488, DD 65.4%) |
| **Cent H1** | **+0.380** | **+5.75** | **10.12** | 126 | +0.260 (+6.3%) | -47.97% (SR -0.488, DD 65.4%) |
| Std D1 | 0.000 | 0.00 | 0.00 | **0** | 0.000 | — |
| Std H4 | 0.000 | 0.00 | 0.00 | **0** | 0.000 | — |
| Std H1 | -0.611 | -4.40 | 5.48 | 6 | 0.000 | — |

### 4.4 T09 Cost & Parameter Sensitivity (Exness Standard Cent)

- **Spread & Swap Stress (OOS 2019–2024):**
  - **D1:** `1.0x` SR **0.900** (+23.6%) | `1.5x` SR **0.883** (+22.4%) | `2.0x` SR **0.875** (+21.9%) | `0-swap` SR **0.970** (+25.6%).
  - **H4:** `1.0x` SR **1.040** (+31.6%) | `1.5x` SR **0.975** (+28.5%) | `2.0x` SR **0.913** (+25.7%) | `0-swap` SR **1.137** (+35.1%).
  - **H1:** `1.0x` SR **1.241** (+67.3%) | `1.5x` SR **1.156** (+58.5%) | `2.0x` SR **1.061** (+49.9%) | `0-swap` SR **1.304** (+71.9%).
- **Parameter Stability (Full 8-Config Grid):**
  - **D1:** All 8 configs positive (Sharpe `0.560–0.901`, Max DD `3.45%–8.64%`).
  - **H4:** All 8 configs > 1.0 Sharpe (`1.040–1.250`, Max DD `4.62%–13.42%`)—exceptionally flat parameter plateau.
  - **H1:** All 4 `long_only` configs `0.972–1.241`; `long_short` configs `0.327–0.726`.

**T09 Verdict Justification (MARGINAL on Cent, FAIL on Standard):** T09 on `BTCUSDc` is the strongest candidate in Specialist A—positive in both the 2019–2024 bull OOS and the 2025–2026 -48% bear holdout, rock-solid under 2× spread stress, flat across parameters, and cutting drawdown from 65%–77% down to 4%–12%. However, it does **not** meet the strict `PASS` threshold because DSR (`0.18–0.39`) is below `0.95` under the multi-horizon trial count and White's RC / Hansen's SPA vs `T03`/`T01` are `p > 0.10` (only vs cash is `p <= 0.042`). On Exness Standard (`BTCUSDm`), it is an unequivocal **FAIL** due to 99%–100% `MIN_LOT_EXCEEDS_BUDGET` skips.

---

## 5. Limitations, Assumptions & Harness Issues

1. **Swap Assumptions:** Public Exness profiles have `SYMBOL_SWAP_LONG/SHORT = null`. We applied conservative symmetric financing drag (`1.5%` p.a. FX/metals/oil, `5.0%` p.a. BTCUSD). Actual broker swaps (and Exness swap-free crypto/major tiers) must be verified live from MT5 before any live deployment.
2. **Spreads:** Merged HistData tick-derived `spread_median` sidecars for 8 majors/XAUUSD conservatively via `max(tick_median, default_exness_spread)` so news spikes are captured without shrinking retail spreads below Exness's baseline.
3. **H1 Multi-Asset Scope:** H1 T02/T01 was run on 8 core multi-asset symbols over 2020–2024 dev + 2025–2026 holdout to keep runtime tractable; given Sharpe `-0.561` and `$476` in costs+swaps on a `$500` account, expanding to 20 symbols would not rescue H1 trend-following.
4. **Harness Issues Documented (`HARNESS_ISSUES.md`):**
   - **Issue #1:** `apexbt.validation.run_walk_forward` slices OOS windows without pre-OOS warmup bars (worked around locally with `WarmupGatedStrategy`).
   - **Issue #2 (Critical):** `apexbt.engine._SymbolArrays` calls `ts_idx.astype("int64")` which corrupts `datetime64[us, UTC]` Parquet files (`BTCUSD`, spread sidecars) to 1970 timestamps (worked around locally by normalizing all `ts` columns to `datetime64[ns, UTC]`).
   - **Issue #3:** `apexbt.benchmarks.BuyAndHoldStrategy` receives a 1× ATR stop and never re-enters (addressed by also reporting true unstopped spot BTC B&H).

---

## 6. Artifacts in This Folder

- `PLAN.md` — Pre-declared experiment design & parameter grids
- `HARNESS_ISSUES.md` — 3 harness bugs with minimal repros & local workarounds
- `strategies.py`, `common.py`, `run_t02_t01_d1.py`, `run_t02_t01_h4_h1.py`, `run_t09_btc.py`, `run_supplemental.py`, `make_plots.py`
- `trials_A_d1.jsonl` (730), `trials_A_h4_h1.jsonl` (556), `trials_A_t09.jsonl` (342)
- `results/d1_t02_t01.json`, `results/h4_t02_t01.json`, `results/h1_t02_t01.json`, `results/t09_btc.json`, `results/supplemental.json`
- `fig1_t02_d1_equity_and_dr04.png` — D1 T02 vs benchmarks & DR-04 overlay
- `fig2_t02_single_instrument_contrib.png` — Standalone per-instrument T02 Sharpe across all 20 Cent instruments
- `fig3_t09_btc_donchian_equity.png` — T09 BTC Donchian OOS (2019–2024) & Bear-Market Holdout (2025–2026)
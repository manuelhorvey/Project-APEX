# Scalping Edge Search Round 2 — Multi-Account Walk-Forward Results

- **Generated (UTC):** 2026-12-31T09:46:47.909572+00:00
- **Reference Balance:** `$504.31` (1% risk = `$5.0431`, min lot `0.01`)
- **Verdict:** **NO TRADE — ZERO PAIRS PASSED PRE-REGISTERED CRITERIA UNDER ANY EXNESS ACCOUNT TYPE**
- **Evaluations:** 320 total (45 R1 M15 + 35 R2 new pairs x 4 Exness accounts)
- **Trials counted:** 210 new Round-2 alpha trials; 42,975 cumulative APEX trials
- **Passing ALL criteria:** **0 / 320**

## Account-Type Summary (All 80 StrategyxSymbol Pairs per Account)

| Account Type | Pairs | Pos Exp & >=30 Tr | Mean Net Exp (R) | Best Net Exp (R) | Best Sharpe | Best DSR (Study) | Best DSR (Cum) | Mean $504 Feas% | Passed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| standard | 80 | 17 | -0.1072 | +1.8973 | +2.33 | 0.3926 | 0.0598 | 86.1% | 0 |
| pro | 80 | 24 | -0.0744 | +0.5914 | +1.11 | 0.1632 | 0.0070 | 86.1% | 0 |
| raw_spread | 80 | 20 | -0.1206 | +0.2098 | +1.13 | 0.1283 | 0.0109 | 87.2% | 0 |
| zero | 80 | 25 | -0.0744 | +0.4694 | +1.23 | 0.2209 | 0.0139 | 86.3% | 0 |

## Top 8 Candidates — Exness `standard` (OOS Trades >= 30)

| Part | Strategy | Symbol | OOS Tr | Net Exp (R) | Net Exp ($) | PF | Sharpe | DSR (Study) | DSR (Cum) | PBO | $504 Feas% | Pass |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| R2 | SCALP_VWAP_REVERSION_M15 | XAUUSD | 985 | +0.1006 | $+0.507 | 1.13 | +0.92 | 0.1013 | 0.0030 | 0.04 | 18.2% | FAIL |
| R2 | SCALP_TOD_MEAN_REVERSION_M15 | XAUUSD | 105 | +0.1640 | $+0.827 | 1.22 | +0.48 | 0.0183 | 0.0002 | 0.44 | 39.0% | FAIL |
| R2 | SCALP_VWAP_REVERSION_M15 | EURUSD | 103 | +0.1300 | $+0.656 | 1.19 | +0.45 | 0.0186 | 0.0002 | 0.00 | 100.0% | FAIL |
| R1 | MEAN_REVERSION_SCALP_M15 | BTCUSD | 222 | +0.0916 | $+0.462 | 1.12 | +0.43 | 0.0062 | 0.0002 | 0.31 | 90.1% | FAIL |
| R1 | BREAKOUT_RETEST_M15 | XAUUSD | 1169 | +0.0333 | $+0.168 | 1.05 | +0.42 | 0.0062 | 0.0002 | 0.86 | 0.0% | FAIL |
| R1 | MEAN_REVERSION_SCALP_M15 | AUDUSD | 31 | +0.2437 | $+1.229 | 1.35 | +0.42 | 0.0043 | 0.0001 | 0.13 | 100.0% | FAIL |
| R2 | SCALP_TOD_MEAN_REVERSION_M15 | EURUSD | 35 | +0.2232 | $+1.126 | 1.31 | +0.42 | 0.0123 | 0.0001 | 0.74 | 100.0% | FAIL |
| R1 | LIQUIDITY_SWEEP_M15 | USDJPY | 181 | +0.0841 | $+0.424 | 1.12 | +0.41 | 0.0050 | 0.0001 | 0.27 | 98.3% | FAIL |

## Top 8 Candidates — Exness `pro` (OOS Trades >= 30)

| Part | Strategy | Symbol | OOS Tr | Net Exp (R) | Net Exp ($) | PF | Sharpe | DSR (Study) | DSR (Cum) | PBO | $504 Feas% | Pass |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| R1 | EMA_PULLBACK_M15 | XAUUSD | 2599 | +0.0567 | $+0.286 | 1.08 | +1.05 | 0.0783 | 0.0070 | 0.51 | 8.5% | FAIL |
| R2 | SCALP_VWAP_REVERSION_M15 | XAUUSD | 980 | +0.1203 | $+0.607 | 1.16 | +1.09 | 0.1632 | 0.0068 | 0.09 | 18.7% | FAIL |
| R1 | BREAKOUT_RETEST_M15 | XAUUSD | 1547 | +0.0729 | $+0.368 | 1.10 | +1.04 | 0.0715 | 0.0060 | 0.96 | 8.3% | FAIL |
| R1 | MEAN_REVERSION_SCALP_M15 | AUDUSD | 39 | +0.5914 | $+2.982 | 1.94 | +1.06 | 0.0648 | 0.0045 | 0.26 | 100.0% | FAIL |
| R1 | LIQUIDITY_SWEEP_M15 | USDJPY | 35 | +0.5020 | $+2.531 | 1.87 | +1.11 | 0.0546 | 0.0037 | 0.07 | 88.6% | FAIL |
| R1 | MEAN_REVERSION_SCALP_M15 | BTCUSD | 316 | +0.1267 | $+0.639 | 1.18 | +0.71 | 0.0211 | 0.0010 | 0.17 | 92.1% | FAIL |
| R2 | SCALP_TOD_EMA_PULLBACK_M15 | XAUUSD | 1655 | +0.0545 | $+0.275 | 1.07 | +0.64 | 0.0416 | 0.0007 | 0.40 | 20.7% | FAIL |
| R2 | SCALP_TOD_MEAN_REVERSION_M15 | AUDUSD | 62 | +0.3035 | $+1.531 | 1.44 | +0.70 | 0.0428 | 0.0006 | 0.34 | 100.0% | FAIL |

## Top 8 Candidates — Exness `raw_spread` (OOS Trades >= 30)

| Part | Strategy | Symbol | OOS Tr | Net Exp (R) | Net Exp ($) | PF | Sharpe | DSR (Study) | DSR (Cum) | PBO | $504 Feas% | Pass |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| R1 | EMA_PULLBACK_M15 | BTCUSD | 3996 | +0.0495 | $+0.250 | 1.07 | +1.13 | 0.1051 | 0.0109 | 0.29 | 68.5% | FAIL |
| R1 | EMA_PULLBACK_M15 | XAUUSD | 2636 | +0.0592 | $+0.298 | 1.08 | +1.10 | 0.0918 | 0.0088 | 0.21 | 10.8% | FAIL |
| R2 | SCALP_VWAP_REVERSION_M15 | XAUUSD | 977 | +0.1106 | $+0.558 | 1.15 | +1.00 | 0.1283 | 0.0045 | 0.21 | 18.5% | FAIL |
| R2 | SCALP_TOD_EMA_PULLBACK_M15 | BTCUSD | 3241 | +0.0552 | $+0.278 | 1.07 | +0.85 | 0.0909 | 0.0027 | 0.13 | 87.1% | FAIL |
| R1 | MEAN_REVERSION_SCALP_M15 | BTCUSD | 311 | +0.1105 | $+0.557 | 1.15 | +0.64 | 0.0157 | 0.0007 | 0.26 | 92.0% | FAIL |
| R1 | BREAKOUT_RETEST_M15 | XAUUSD | 1654 | +0.0401 | $+0.202 | 1.06 | +0.59 | 0.0137 | 0.0006 | 0.77 | 10.8% | FAIL |
| R1 | MOMENTUM_SCALP_M15 | BTCUSD | 4912 | +0.0240 | $+0.121 | 1.03 | +0.57 | 0.0134 | 0.0006 | 0.07 | 76.2% | FAIL |
| R2 | SCALP_TOD_MEAN_REVERSION_M15 | BTCUSD | 140 | +0.1831 | $+0.923 | 1.25 | +0.63 | 0.0364 | 0.0005 | 0.40 | 89.3% | FAIL |

## Top 8 Candidates — Exness `zero` (OOS Trades >= 30)

| Part | Strategy | Symbol | OOS Tr | Net Exp (R) | Net Exp ($) | PF | Sharpe | DSR (Study) | DSR (Cum) | PBO | $504 Feas% | Pass |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| R1 | BREAKOUT_RETEST_M15 | XAUUSD | 1491 | +0.0882 | $+0.445 | 1.13 | +1.23 | 0.1249 | 0.0139 | 0.66 | 4.6% | FAIL |
| R1 | EMA_PULLBACK_M15 | XAUUSD | 2524 | +0.0655 | $+0.330 | 1.09 | +1.19 | 0.1192 | 0.0131 | 0.13 | 5.6% | FAIL |
| R2 | SCALP_VWAP_REVERSION_M15 | EURUSD | 370 | +0.1863 | $+0.940 | 1.27 | +1.19 | 0.2209 | 0.0123 | 0.00 | 100.0% | FAIL |
| R2 | SCALP_VWAP_REVERSION_M15 | XAUUSD | 974 | +0.1156 | $+0.583 | 1.15 | +1.04 | 0.1433 | 0.0054 | 0.20 | 18.4% | FAIL |
| R2 | SCALP_TOD_EMA_PULLBACK_M15 | XAUUSD | 1625 | +0.0628 | $+0.317 | 1.08 | +0.73 | 0.0561 | 0.0012 | 0.33 | 19.9% | FAIL |
| R2 | SCALP_TOD_BREAKOUT_RETEST_M15 | BTCUSD | 1622 | +0.0604 | $+0.305 | 1.08 | +0.69 | 0.0513 | 0.0010 | 0.00 | 75.0% | FAIL |
| R1 | MEAN_REVERSION_SCALP_M15 | BTCUSD | 316 | +0.1113 | $+0.561 | 1.15 | +0.62 | 0.0147 | 0.0006 | 0.34 | 89.6% | FAIL |
| R2 | SCALP_TOD_BREAKOUT_RETEST_M15 | XAUUSD | 1139 | +0.0498 | $+0.251 | 1.07 | +0.54 | 0.0285 | 0.0004 | 0.14 | 31.1% | FAIL |

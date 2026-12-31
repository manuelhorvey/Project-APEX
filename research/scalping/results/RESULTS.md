# Scalping Walk-Forward Edge Test Results

- **Generated (UTC):** 2026-12-31T09:08:28+00:00
- **Verdict:** **NO TRADE -- ZERO PAIRS PASSED PRE-REGISTERED CRITERIA**
- **Pairs evaluated:** 85 (9 M15 x 5 + 8 M5 x 5)
- **Trials counted:** 765 study trials; 42,765 cumulative APEX trials
- **Pairs with OOS trades >= 30 and net expectancy > 0:** 12 / 85
- **Pairs passing ALL pre-registered criteria:** **0 / 85**

## Top 15 Pairs by OOS Net Expectancy (R)

| Strategy | Symbol | TF | OOS Trades | Net Exp (R) | Net Exp ($) | PF | Sharpe (Ann) | Max DD% | DSR (Study) | DSR (Cum) | PBO | $54 Feas% | Pass |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| SCALP_MEAN_REVERSION_SCALP_M15 | AUDUSD | M15 | 46 | +0.3463 | $+0.1881 | 1.50 | +0.70 | 6.0% | 0.0160 | 0.0006 | 0.57 | 0.0% | FAIL |
| SCALP_MEAN_REVERSION_SCALP_M15 | EURUSD | M15 | 31 | +0.3334 | $+0.1810 | 1.51 | +0.65 | 6.5% | 0.0104 | 0.0003 | 0.06 | 0.0% | FAIL |
| SCALP_LIQUIDITY_SWEEP_M5 | EURUSD | M5 | 92 | +0.2322 | $+0.1261 | 1.34 | +0.74 | 10.5% | 0.0209 | 0.0009 | 0.44 | 0.0% | FAIL |
| SCALP_LIQUIDITY_SWEEP_M15 | USDCAD | M15 | 48 | +0.1878 | $+0.1020 | 1.29 | +0.46 | 8.8% | 0.0056 | 0.0002 | 0.40 | 0.0% | FAIL |
| SCALP_MEAN_REVERSION_SCALP_M15 | BTCUSD | M15 | 316 | +0.1267 | $+0.0688 | 1.18 | +0.71 | 21.2% | 0.0211 | 0.0010 | 0.17 | 0.0% | FAIL |
| SCALP_LIQUIDITY_SWEEP_M15 | USDCHF | M15 | 65 | +0.1128 | $+0.0613 | 1.16 | +0.36 | 12.0% | 0.0032 | 0.0001 | 0.04 | 0.0% | FAIL |
| SCALP_BREAKOUT_RETEST_M15 | XAUUSD | M15 | 1467 | +0.0752 | $+0.0408 | 1.11 | +1.05 | 25.4% | 0.0723 | 0.0061 | 0.37 | 0.0% | FAIL |
| SCALP_EMA_PULLBACK_M15 | XAUUSD | M15 | 2599 | +0.0567 | $+0.0308 | 1.08 | +1.05 | 40.7% | 0.0783 | 0.0070 | 0.06 | 0.0% | FAIL |
| SCALP_MEAN_REVERSION_SCALP_M5 | USDCHF | M5 | 34 | +0.0511 | $+0.0278 | 1.07 | +0.10 | 7.9% | 0.0011 | 0.0000 | 0.76 | 0.0% | FAIL |
| SCALP_LIQUIDITY_SWEEP_M15 | USDJPY | M15 | 583 | +0.0296 | $+0.0161 | 1.04 | +0.25 | 39.4% | 0.0025 | 0.0001 | 0.31 | 6.5% | FAIL |
| SCALP_MOMENTUM_SCALP_M15 | XAUUSD | M15 | 2782 | +0.0064 | $+0.0035 | 1.01 | +0.12 | 47.4% | 0.0015 | 0.0000 | 0.66 | 0.0% | FAIL |
| SCALP_BREAKOUT_RETEST_M15 | BTCUSD | M15 | 1779 | +0.0030 | $+0.0016 | 1.00 | +0.04 | 69.0% | 0.0010 | 0.0000 | 0.19 | 0.0% | FAIL |
| SCALP_MEAN_REVERSION_SCALP_M5 | USDJPY | M5 | 45 | -0.0001 | $-0.0000 | 1.00 | -0.00 | 7.0% | 0.0007 | 0.0000 | 0.41 | 0.0% | FAIL |
| SCALP_MOMENTUM_SCALP_M15 | USDCHF | M15 | 150 | -0.0018 | $-0.0010 | 1.00 | -0.01 | 23.0% | 0.0007 | 0.0000 | 0.44 | 0.0% | FAIL |
| SCALP_EMA_PULLBACK_M5 | XAUUSD | M5 | 4698 | -0.0043 | $-0.0023 | 0.99 | -0.11 | 89.2% | 0.0004 | 0.0000 | 0.30 | 0.0% | FAIL |

## Strategy-Level Aggregates (Across All Symbols)

| Strategy | TF | Pairs | Total OOS Trades | Mean Net Exp (R) | Best DSR (Cum) | Mean PBO | Mean $54 Feas% | Passed |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| SCALP_EMA_PULLBACK_M15 | M15 | 9 | 6782 | -0.0523 | 0.0070 | 0.39 | 0.0% | 0 |
| SCALP_MOMENTUM_SCALP_M15 | M15 | 9 | 7352 | -0.1298 | 0.0000 | 0.59 | 0.0% | 0 |
| SCALP_BREAKOUT_RETEST_M15 | M15 | 9 | 4626 | -0.1636 | 0.0061 | 0.46 | 0.0% | 0 |
| SCALP_LIQUIDITY_SWEEP_M15 | M15 | 9 | 9426 | -0.0558 | 0.0002 | 0.39 | 0.7% | 0 |
| SCALP_MEAN_REVERSION_SCALP_M15 | M15 | 9 | 978 | -0.1073 | 0.0010 | 0.50 | 0.7% | 0 |
| SCALP_EMA_PULLBACK_M5 | M5 | 8 | 8303 | -0.1629 | 0.0000 | 0.45 | 0.0% | 0 |
| SCALP_MOMENTUM_SCALP_M5 | M5 | 8 | 7590 | -0.1362 | 0.0000 | 0.37 | 0.0% | 0 |
| SCALP_BREAKOUT_RETEST_M5 | M5 | 8 | 6055 | -0.2049 | 0.0000 | 0.54 | 0.0% | 0 |
| SCALP_LIQUIDITY_SWEEP_M5 | M5 | 8 | 7311 | -0.0584 | 0.0009 | 0.55 | 0.0% | 0 |
| SCALP_MEAN_REVERSION_SCALP_M5 | M5 | 8 | 764 | -0.1572 | 0.0000 | 0.80 | 0.0% | 0 |

## Existing Intraday & Swing Min-Lot Feasibility at $54.31 Exness Pro (1.2x ATR Stop)

| Symbol | TF | Horizon | Med ATR | Med 0.01-Lot Risk (Pro) | $54 Pro Feas% | Min Balance (Pro) | $54 Cent Feas% |
|---|---|---|---:|---:|---:|---:|---:|
| BRENT | D1 | SWING | 2.13611 | $26.19 | 0.0% | $2619 | 91.3% |
| BTCUSD | D1 | SWING | 2386.45857 | $28.73 | 0.0% | $2873 | 94.8% |
| BTCUSD | H1 | SCALP_OR_INTRADAY | 409.90500 | $5.06 | 0.9% | $506 | 100.0% |
| BTCUSD | H4 | SWING | 878.02143 | $10.69 | 0.0% | $1069 | 100.0% |
| EURUSD | D1 | SWING | 0.00600 | $7.29 | 0.0% | $729 | 100.0% |
| EURUSD | H1 | SCALP_OR_INTRADAY | 0.00118 | $1.52 | 0.0% | $152 | 100.0% |
| EURUSD | H4 | SWING | 0.00244 | $3.03 | 0.0% | $303 | 100.0% |
| EURUSD | M15 | SCALP_OR_INTRADAY | 0.00055 | $0.77 | 21.4% | $77 | 100.0% |
| GBPUSD | D1 | SWING | 0.00752 | $9.13 | 0.0% | $913 | 100.0% |
| GBPUSD | H1 | SCALP_OR_INTRADAY | 0.00152 | $1.94 | 0.0% | $194 | 100.0% |
| GBPUSD | H4 | SWING | 0.00313 | $3.86 | 0.0% | $386 | 100.0% |
| GBPUSD | M15 | SCALP_OR_INTRADAY | 0.00071 | $0.99 | 6.6% | $99 | 100.0% |
| NZDJPY | H4 | SWING | 0.29868 | $2.58 | 0.0% | $258 | 100.0% |
| USDCHF | D1 | SWING | 0.00524 | $7.51 | 0.0% | $751 | 100.0% |
| USDCHF | H1 | SCALP_OR_INTRADAY | 0.00104 | $1.62 | 0.0% | $162 | 100.0% |
| USDCHF | H4 | SWING | 0.00214 | $3.16 | 0.0% | $316 | 100.0% |
| USDCHF | M15 | SCALP_OR_INTRADAY | 0.00048 | $0.84 | 14.2% | $84 | 100.0% |
| USDJPY | D1 | SWING | 1.06868 | $8.69 | 0.0% | $869 | 100.0% |
| USDJPY | H1 | SCALP_OR_INTRADAY | 0.21221 | $1.79 | 0.4% | $179 | 100.0% |
| USDJPY | H4 | SWING | 0.44243 | $3.65 | 0.0% | $365 | 100.0% |
| USDJPY | M15 | SCALP_OR_INTRADAY | 0.09914 | $0.88 | 14.7% | $88 | 100.0% |
| WTI | D1 | SWING | 1.91250 | $23.23 | 0.0% | $2323 | 94.6% |
| XAUUSD | H4 | SWING | 14.13618 | $17.08 | 0.0% | $1708 | 92.9% |

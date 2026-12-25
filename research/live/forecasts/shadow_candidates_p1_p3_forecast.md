# Pre-Registered Live Shadow Forecast Bands: P1-P3 Candidates and Equal-Weight Portfolio

> **Lifecycle status: SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed).** See [strategy registry](../registry/strategy_registry.md). Band values below are unchanged from pre-registration.

- **Generated (UTC):** `2026-12-25T15:37:12.437751+00:00`
- **Development cutoff:** `2024-12-31T23:59:59Z` (holdout 2025-2026 not used)
- **Method:** Moving block bootstrap (`block_len=5d`, `n_boot=10000`, `seed=20261225`, re-seeded per config), identical to the T09 BTC bands in `T09_btc_cent_forecast.md`
- **Virtual equity:** `$500.00` per standalone candidate

These bands are committed to Git **before** these candidates start shadow trading. The commit SHA of this file is the forecast SHA recorded in the shadow ledger headers, so live results are judged strictly against pre-registered expectations.

## Reproduction of reported development OOS results

| Config | Reported dev OOS Sharpe | Reproduced | Reported trades | Reproduced | Source |
|---|---:|---:|---:|---:|---|
| P1_NZDJPY_SQZ_H4_STD | 0.4679 | 0.4679 | 243 | 243 | research/gate3b/fx-crosses/results/NZDJPY.json (Standard H4) |
| P1_XAUUSD_T09_H4_CENT | 0.4722 | 0.4722 | 865 | 865 | research/gate3b/metals/results/XAUUSD.json (Cent H4 nomination) |
| P2_BTCUSD_ROC_H4_CENT | 1.4109 | 1.4109 | 250 | 250 | research/gate3b/btc/results/holdout_results.json dev_fixed.base (fixed modal config, 15% financing) |
| P3_BTCUSD_VOLEXP_H4_CENT | 1.8242 | 1.8242 | 65 | 65 | research/gate3b/btc/results/holdout_results.json dev_fixed.base (fixed modal config, 15% financing) |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | 1.4800 | 1.4791 | 557 | 557 | research/gate3b/fixes/REPORT.md section 4 |
| P3_USDJPY_ORBASIA_M15_STD | 0.7100 | 0.7070 | 464 | 464 | research/gate3b/fixes/REPORT.md section 4 |
| PORTFOLIO_EQW_M6 | n/a (new 4-slot subset) | 1.0655 | n/a | 1050 | Gate 3C M6 method, this subset not published |

## P1_NZDJPY_SQZ_H4_STD (P1)

- **Instrument / timeframe / profile:** NZDJPY H4 `exness-standard`
- **Strategy:** `SQZ_p60_fixed_2p5r`
- **Params:** {"pct_win": 60, "bo_n": 10, "squeeze_percentile": 25.0, "exit_mode": "fixed_2p5r", "stop_atr_mult": 1.5, "target_r": 2.5}
- **Protocol:** fx-crosses/runner.py: continuous run from 2009-01-01 (350 warmup bars), signals gated before 2009-01-01, fixed-config OOS metrics on 2013-01-01 to 2024-12-31; swap = dev mean rate differential + 1.5% markup.
- **Risk:** apexbt RiskConfig defaults (1% risk/trade, owner limits), breaker off
- **Code:** `research/gate3b/fx-crosses/strategies.py` @ `de87bff1e468`, `research/gate3b/fx-crosses/runner.py` @ `de87bff1e468`, harness `research/gate3/harness/src` @ `1609a616da3d`
- **Calibration window:** 2013-01-01 to 2024-12-31 (4383 calendar days)
- **Dev OOS baseline:** daily-equity return `30.93%`, max DD `11.11%`, closed trades `243`, win rate `35.0%`

| Horizon | Metric | p05 | p25 | p50 (Median) | p75 | p95 | Mean | Std |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 30d | Return (%) | -2.09 | -0.78 | 0.00 | 1.09 | 2.73 | 0.18 | 1.46 |
| 30d | Max DD (%) | 0.00 | 0.25 | 0.83 | 1.41 | 2.49 | 0.94 | 0.81 |
| 30d | Trades | 0.00 | 1.00 | 1.00 | 2.00 | 4.00 | 1.66 | 1.30 |
| 30d | Win Rate (%) | 0.00 | 0.00 | 33.33 | 66.67 | 100.00 | 37.22 | 39.48 |
| 60d | Return (%) | -2.77 | -0.98 | 0.31 | 1.69 | 3.97 | 0.41 | 2.06 |
| 60d | Max DD (%) | 0.19 | 0.86 | 1.41 | 2.11 | 3.47 | 1.57 | 1.00 |
| 60d | Trades | 1.00 | 2.00 | 3.00 | 4.00 | 7.00 | 3.29 | 1.81 |
| 60d | Win Rate (%) | 0.00 | 0.00 | 33.33 | 50.00 | 100.00 | 36.53 | 31.04 |
| 90d | Return (%) | -3.43 | -1.13 | 0.48 | 2.18 | 4.92 | 0.58 | 2.52 |
| 90d | Max DD (%) | 0.59 | 1.21 | 1.87 | 2.71 | 4.25 | 2.07 | 1.16 |
| 90d | Trades | 2.00 | 3.00 | 5.00 | 6.00 | 9.00 | 4.98 | 2.26 |
| 90d | Win Rate (%) | 0.00 | 20.00 | 33.33 | 50.00 | 80.00 | 36.08 | 25.30 |

## P1_XAUUSD_T09_H4_CENT (P1)

- **Instrument / timeframe / profile:** XAUUSD H4 `exness-standard-cent`
- **Strategy:** `T09_20_10_atr_trail`
- **Params:** {"channels": [[20, 10]], "exit_mode": "atr_trail", "stop_atr_mult": 2.0}
- **Protocol:** metals/run_discovery.py: non-overlapping block walk-forward, 1512-bar H4 blocks, first 2 blocks in-sample, OOS blocks stitched (equity resets to $500 each block), OOS 2011-06-17 to 2024-12-31; swap markup 1.5%.
- **Risk:** apexbt RiskConfig defaults (1% risk/trade, owner limits), breaker off
- **Code:** `research/gate3b/metals/strategies.py` @ `de87bff1e468`, `research/gate3b/metals/run_discovery.py` @ `de87bff1e468`, `research/gate3b/metals/common.py` @ `de87bff1e468`, harness `research/gate3/harness/src` @ `1609a616da3d`
- **Calibration window:** 2011-06-17 to 2024-12-31 (4947 calendar days)
- **Dev OOS baseline:** daily-equity return `100.60%`, max DD `21.40%`, closed trades `865`, win rate `35.1%`

| Horizon | Metric | p05 | p25 | p50 (Median) | p75 | p95 | Mean | Std |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 30d | Return (%) | -5.02 | -1.98 | 0.24 | 2.84 | 7.40 | 0.61 | 3.79 |
| 30d | Max DD (%) | 1.13 | 1.93 | 2.80 | 3.99 | 6.14 | 3.11 | 1.58 |
| 30d | Trades | 2.00 | 4.00 | 5.00 | 6.00 | 9.00 | 5.21 | 1.98 |
| 30d | Win Rate (%) | 0.00 | 20.00 | 33.33 | 50.00 | 80.00 | 37.53 | 23.66 |
| 60d | Return (%) | -7.05 | -2.71 | 0.57 | 4.23 | 10.37 | 0.99 | 5.36 |
| 60d | Max DD (%) | 1.95 | 3.07 | 4.33 | 5.93 | 8.96 | 4.72 | 2.20 |
| 60d | Trades | 6.00 | 9.00 | 10.00 | 12.00 | 15.00 | 10.52 | 2.83 |
| 60d | Win Rate (%) | 12.50 | 25.00 | 35.71 | 45.45 | 62.50 | 36.28 | 15.43 |
| 90d | Return (%) | -8.41 | -3.12 | 1.00 | 5.40 | 13.05 | 1.44 | 6.54 |
| 90d | Max DD (%) | 2.58 | 3.96 | 5.41 | 7.37 | 10.96 | 5.92 | 2.60 |
| 90d | Trades | 10.00 | 13.00 | 16.00 | 18.00 | 22.00 | 15.73 | 3.47 |
| 90d | Win Rate (%) | 16.67 | 26.67 | 35.29 | 43.75 | 57.18 | 35.86 | 12.54 |

## P2_BTCUSD_ROC_H4_CENT (P2)

- **Instrument / timeframe / profile:** BTCUSD H4 `exness-standard-cent`
- **Strategy:** `ROC_EXITS`
- **Params:** {"exit_mode": "trail", "mode": "long_short", "roc_d": 20, "stop_atr_mult": 2.0, "trail_k": 2.5}
- **Protocol:** btc/post.py run_fixed_wf: fixed modal config run on each walk-forward OOS fold (350 warmup bars, state warmed causally), folds stitched; 15% annual financing. Last fold ends 2024-08-17 (an incomplete trailing fold is not formed), as in the reported result.
- **Risk:** apexbt RiskConfig defaults (1% risk/trade, owner limits), breaker off
- **Code:** `research/gate3b/btc/strategies_btc.py` @ `a70475a9237c`, `research/gate3b/btc/run_dev.py` @ `a70475a9237c`, `research/gate3b/btc/post.py` @ `a70475a9237c`, harness `research/gate3/harness/src` @ `1609a616da3d`
- **Calibration window:** 2019-08-19 to 2024-08-17 (1826 calendar days)
- **Dev OOS baseline:** daily-equity return `144.57%`, max DD `8.55%`, closed trades `250`, win rate `34.4%`

| Horizon | Metric | p05 | p25 | p50 (Median) | p75 | p95 | Mean | Std |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 30d | Return (%) | -3.52 | -1.17 | 0.54 | 3.60 | 10.05 | 1.62 | 4.29 |
| 30d | Max DD (%) | 0.35 | 1.11 | 1.82 | 2.82 | 4.86 | 2.12 | 1.44 |
| 30d | Trades | 1.00 | 2.00 | 4.00 | 6.00 | 9.00 | 4.17 | 2.73 |
| 30d | Win Rate (%) | 0.00 | 16.67 | 33.33 | 50.00 | 100.00 | 38.33 | 29.83 |
| 60d | Return (%) | -4.63 | -1.17 | 1.98 | 6.41 | 14.45 | 3.09 | 6.05 |
| 60d | Max DD (%) | 1.08 | 1.96 | 2.90 | 4.22 | 6.71 | 3.28 | 1.79 |
| 60d | Trades | 3.00 | 5.00 | 8.00 | 11.00 | 15.00 | 8.26 | 3.84 |
| 60d | Win Rate (%) | 0.00 | 23.08 | 33.33 | 50.00 | 71.43 | 36.21 | 20.05 |
| 90d | Return (%) | -5.36 | -0.69 | 3.55 | 8.99 | 18.62 | 4.71 | 7.50 |
| 90d | Max DD (%) | 1.58 | 2.63 | 3.75 | 5.25 | 8.13 | 4.17 | 2.07 |
| 90d | Trades | 5.00 | 9.00 | 12.00 | 15.00 | 21.00 | 12.32 | 4.67 |
| 90d | Win Rate (%) | 13.03 | 25.00 | 33.33 | 44.44 | 62.50 | 35.78 | 15.18 |

## P3_BTCUSD_VOLEXP_H4_CENT (P3)

- **Instrument / timeframe / profile:** BTCUSD H4 `exness-standard-cent`
- **Strategy:** `VOLEXP_EXITS`
- **Params:** {"exit_mode": "time", "k": 1.0, "mode": "long_short", "stop_atr_mult": 2.0, "time_bars": 120}
- **Protocol:** btc/post.py run_fixed_wf: fixed modal config run on each walk-forward OOS fold (350 warmup bars, state warmed causally), folds stitched; 15% annual financing. Last fold ends 2024-08-17 (an incomplete trailing fold is not formed), as in the reported result.
- **Risk:** apexbt RiskConfig defaults (1% risk/trade, owner limits), breaker off
- **Code:** `research/gate3b/btc/strategies_btc.py` @ `a70475a9237c`, `research/gate3b/btc/run_dev.py` @ `a70475a9237c`, `research/gate3b/btc/post.py` @ `a70475a9237c`, harness `research/gate3/harness/src` @ `1609a616da3d`
- **Calibration window:** 2019-08-19 to 2024-08-17 (1826 calendar days)
- **Dev OOS baseline:** daily-equity return `169.94%`, max DD `9.53%`, closed trades `65`, win rate `40.0%`

| Horizon | Metric | p05 | p25 | p50 (Median) | p75 | p95 | Mean | Std |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 30d | Return (%) | -2.69 | -0.51 | 0.99 | 3.48 | 8.62 | 1.79 | 3.56 |
| 30d | Max DD (%) | 0.20 | 0.85 | 1.37 | 2.43 | 4.10 | 1.72 | 1.24 |
| 30d | Trades | 0.00 | 0.00 | 1.00 | 2.00 | 3.00 | 1.07 | 1.14 |
| 30d | Win Rate (%) | 0.00 | 0.00 | 50.00 | 100.00 | 100.00 | 46.06 | 44.97 |
| 60d | Return (%) | -3.26 | -0.01 | 2.67 | 6.15 | 12.57 | 3.42 | 4.93 |
| 60d | Max DD (%) | 0.85 | 1.48 | 2.37 | 3.48 | 5.40 | 2.62 | 1.47 |
| 60d | Trades | 0.00 | 1.00 | 2.00 | 3.00 | 5.00 | 2.13 | 1.62 |
| 60d | Win Rate (%) | 0.00 | 0.00 | 50.00 | 100.00 | 100.00 | 44.21 | 39.09 |
| 90d | Return (%) | -3.46 | 0.77 | 4.31 | 8.82 | 16.86 | 5.24 | 6.30 |
| 90d | Max DD (%) | 1.17 | 2.02 | 3.03 | 4.14 | 6.37 | 3.27 | 1.65 |
| 90d | Trades | 1.00 | 2.00 | 3.00 | 4.00 | 7.00 | 3.20 | 1.97 |
| 90d | Win Rate (%) | 0.00 | 16.67 | 42.86 | 66.67 | 100.00 | 44.19 | 34.23 |

## P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 (P3)

- **Instrument / timeframe / profile:** USDJPY M15 `exness-standard-cent`
- **Strategy:** `ORBLON_7_8_time_stop`
- **Params:** {"session_name": "ORB_LONDON", "range_start_h": 7, "range_end_h": 8, "entry_end_h": 12, "flat_h": 17, "exit_mode": "time_stop", "session_clock": "Europe/London", "local_range": "08:00-09:00 London"}
- **Protocol:** fixes/rerun_dev.py run_fx: continuous run from 300 M15 bars before the OOS start 2021-12-10, metrics on bars >= 2021-12-10 through 2024-12-31.
- **Risk:** apexbt RiskConfig defaults plus rolling 20-day 6% drawdown breaker (rolling_dd_breaker_enabled=True, windows=((20, 0.06),), halt entries only)
- **Code:** `research/gate3b/fixes/fx-majors/strategies.py` @ `ba7bc5eed74c`, `research/gate3b/fixes/rerun_dev.py` @ `ba7bc5eed74c`, `research/gate3b/fx-majors/code/data_loader.py` @ `de87bff1e468`, harness `research/gate3/harness/src` @ `1609a616da3d`
- **Calibration window:** 2021-12-10 to 2024-12-31 (1118 calendar days)
- **Dev OOS baseline:** daily-equity return `176.63%`, max DD `19.21%`, closed trades `557`, win rate `38.6%`

| Horizon | Metric | p05 | p25 | p50 (Median) | p75 | p95 | Mean | Std |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 30d | Return (%) | -6.63 | -2.22 | 1.60 | 6.33 | 17.88 | 2.91 | 7.63 |
| 30d | Max DD (%) | 1.92 | 2.89 | 4.03 | 5.66 | 8.34 | 4.46 | 2.04 |
| 30d | Trades | 9.00 | 13.00 | 15.00 | 17.00 | 20.00 | 14.99 | 3.30 |
| 30d | Win Rate (%) | 18.18 | 30.00 | 38.46 | 46.67 | 58.82 | 38.44 | 12.52 |
| 60d | Return (%) | -8.63 | -1.91 | 4.11 | 11.38 | 26.59 | 5.87 | 11.16 |
| 60d | Max DD (%) | 2.89 | 4.48 | 5.99 | 8.11 | 11.81 | 6.53 | 2.79 |
| 60d | Trades | 22.00 | 27.00 | 30.00 | 33.00 | 37.00 | 29.88 | 4.60 |
| 60d | Win Rate (%) | 24.00 | 32.26 | 38.24 | 44.44 | 53.33 | 38.34 | 8.83 |
| 90d | Return (%) | -9.35 | -0.67 | 7.10 | 16.69 | 34.93 | 9.24 | 13.96 |
| 90d | Max DD (%) | 3.83 | 5.56 | 7.33 | 9.70 | 13.93 | 7.92 | 3.19 |
| 90d | Trades | 35.00 | 41.00 | 45.00 | 49.00 | 54.00 | 44.85 | 5.80 |
| 90d | Win Rate (%) | 26.83 | 33.33 | 38.64 | 43.40 | 50.00 | 38.57 | 7.09 |

## P3_USDJPY_ORBASIA_M15_STD (P3)

- **Instrument / timeframe / profile:** USDJPY M15 `exness-standard`
- **Strategy:** `ORBASIA_0_6_time_stop`
- **Params:** {"session_name": "ORB_ASIAN", "range_start_h": 0, "range_end_h": 6, "entry_end_h": 11, "flat_h": 17, "exit_mode": "time_stop", "session_clock": "UTC"}
- **Protocol:** fixes/rerun_dev.py run_fx: continuous run from 300 M15 bars before the OOS start 2021-12-10, metrics on bars >= 2021-12-10 through 2024-12-31.
- **Risk:** apexbt RiskConfig defaults (1% risk/trade, owner limits), breaker off
- **Code:** `research/gate3b/fixes/fx-majors/strategies.py` @ `ba7bc5eed74c`, `research/gate3b/fixes/rerun_dev.py` @ `ba7bc5eed74c`, `research/gate3b/fx-majors/code/data_loader.py` @ `de87bff1e468`, harness `research/gate3/harness/src` @ `1609a616da3d`
- **Calibration window:** 2021-12-10 to 2024-12-31 (1118 calendar days)
- **Dev OOS baseline:** daily-equity return `27.01%`, max DD `11.35%`, closed trades `464`, win rate `43.1%`

| Horizon | Metric | p05 | p25 | p50 (Median) | p75 | p95 | Mean | Std |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 30d | Return (%) | -4.25 | -1.52 | 0.57 | 2.81 | 6.46 | 0.75 | 3.29 |
| 30d | Max DD (%) | 0.92 | 1.67 | 2.40 | 3.38 | 5.24 | 2.65 | 1.33 |
| 30d | Trades | 8.00 | 11.00 | 12.00 | 14.00 | 17.00 | 12.46 | 2.82 |
| 30d | Win Rate (%) | 21.43 | 33.33 | 42.86 | 52.94 | 66.67 | 43.42 | 13.75 |
| 60d | Return (%) | -5.64 | -1.80 | 1.17 | 4.50 | 9.73 | 1.51 | 4.69 |
| 60d | Max DD (%) | 1.67 | 2.61 | 3.61 | 4.95 | 7.45 | 3.96 | 1.81 |
| 60d | Trades | 18.00 | 22.00 | 25.00 | 28.00 | 32.00 | 24.87 | 4.01 |
| 60d | Win Rate (%) | 27.78 | 36.84 | 43.33 | 50.00 | 59.26 | 43.38 | 9.69 |
| 90d | Return (%) | -6.64 | -1.85 | 1.92 | 5.90 | 12.27 | 2.22 | 5.79 |
| 90d | Max DD (%) | 2.20 | 3.28 | 4.50 | 6.12 | 9.13 | 4.93 | 2.18 |
| 90d | Trades | 29.00 | 34.00 | 37.00 | 41.00 | 45.00 | 37.24 | 4.90 |
| 90d | Win Rate (%) | 30.30 | 37.84 | 43.24 | 48.65 | 56.25 | 43.30 | 7.87 |

## PORTFOLIO_EQW_M6 (PORTFOLIO)

- **Instrument / timeframe / profile:** PORTFOLIO H4 `mixed: cent slots + NZDJPY on exness-standard (USD)`
- **Strategy:** `M6_EQUAL_WEIGHT`
- **Params:** BTC_T09_H4 (exness-standard-cent): {"channels": [20, 40, 80, 160], "stop_atr_mult": 3.0, "mode": "long_short"}; XAU_T09_H4 (exness-standard-cent): {"channels": [[20, 10]], "exit_mode": "atr_trail", "stop_atr_mult": 2.0}; NZDJPY_SQZ_H4 (exness-standard): {"pct_win": 60, "bo_n": 10, "exit_mode": "fixed_2p5r", "stop_atr_mult": 1.5}; BTC_ROC_EXITS_H4 (exness-standard-cent): {"roc_d": 20, "exit_mode": "trail", "trail_k": 2.5, "stop_atr_mult": 2.0, "mode": "long_short"}
- **Protocol:** gate3c/selection stage1 component generation (continuous standalone runs at 1% risk, BTC financing 15%) + stage2 M6 equal-weight portfolio simulation: quarterly equal weights, 0.5% slot risk per trade, owner limits (1% max per trade, 4 concurrent positions, 2% aggregate open risk, 2.5% daily halt), rolling 5d 4% / 20d 6% breaker halting new entries. Dev 2019-01-01 to 2024-12-31; only component dates <= 2024-12-31 are used.
- **Risk:** 0.5% slot risk; owner limits; rolling 5d 4% / 20d 6% breaker on (proposed defaults pending owner approval)
- **Code:** `research/gate3c/selection/stage1_generate_components.py` @ `3727bff0a4e6`, `research/gate3c/selection/stage2_selection_engine.py` @ `3727bff0a4e6`, `research/gate3b/btc/strategies_btc.py` @ `a70475a9237c`, `research/gate3b/fixes/metals/strategies.py` @ `ba7bc5eed74c`, `research/gate3b/fx-crosses/strategies.py` @ `de87bff1e468`, harness `research/gate3/harness/src` @ `1609a616da3d`
- **Calibration window:** 2019-01-01 to 2024-12-31 (2192 calendar days)
- **Dev OOS baseline:** daily-equity return `161.07%`, max DD `20.03%`, closed trades `1050`, win rate `31.8%`

| Horizon | Metric | p05 | p25 | p50 (Median) | p75 | p95 | Mean | Std |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 30d | Return (%) | -4.60 | -1.47 | 1.00 | 3.88 | 8.84 | 1.42 | 4.16 |
| 30d | Max DD (%) | 0.94 | 1.76 | 2.64 | 3.80 | 5.90 | 2.93 | 1.56 |
| 30d | Trades | 8.00 | 11.00 | 14.00 | 17.00 | 21.00 | 14.32 | 4.10 |
| 30d | Win Rate (%) | 12.50 | 23.08 | 31.82 | 41.18 | 57.14 | 32.86 | 13.42 |
| 60d | Return (%) | -5.99 | -1.26 | 2.36 | 6.53 | 13.70 | 2.92 | 6.00 |
| 60d | Max DD (%) | 1.66 | 2.77 | 3.87 | 5.47 | 8.23 | 4.30 | 2.08 |
| 60d | Trades | 20.00 | 25.00 | 29.00 | 33.00 | 39.00 | 28.72 | 5.80 |
| 60d | Win Rate (%) | 17.95 | 25.81 | 31.82 | 38.10 | 48.15 | 32.28 | 9.30 |
| 90d | Return (%) | -6.80 | -0.84 | 3.76 | 8.88 | 17.49 | 4.34 | 7.44 |
| 90d | Max DD (%) | 2.26 | 3.53 | 4.87 | 6.64 | 10.00 | 5.33 | 2.43 |
| 90d | Trades | 31.00 | 38.00 | 43.00 | 48.00 | 55.00 | 43.06 | 7.26 |
| 90d | Win Rate (%) | 20.37 | 26.92 | 31.82 | 37.14 | 45.45 | 32.23 | 7.65 |

## Sensitivity (not registered): portfolio with BTC T09 H4 stop 2.0

Same portfolio but BTC T09 H4 with stop_atr_mult 2.0, the Gate 3C selection-study component. Informational only; not a registered band.

Dev OOS Sharpe `1.1740`, return `202.19%`, max DD `19.91%`.

| Horizon | Metric | p05 | p50 | p95 |
|---|---|---:|---:|---:|
| 30d | Return (%) | -4.65 | 1.17 | 9.46 |
| 30d | Max DD (%) | 0.97 | 2.70 | 6.01 |
| 30d | Trades | 8.00 | 15.00 | 22.00 |
| 60d | Return (%) | -5.93 | 2.69 | 14.72 |
| 60d | Max DD (%) | 1.75 | 3.94 | 8.43 |
| 60d | Trades | 20.00 | 29.00 | 40.00 |
| 90d | Return (%) | -6.69 | 4.35 | 18.79 |
| 90d | Max DD (%) | 2.32 | 4.91 | 10.10 |
| 90d | Trades | 33.00 | 44.00 | 57.00 |

## Alarm and Disable Conditions (pre-registered)

Compare against the 30d bands while < 45 days have elapsed, the 60d bands from 45 to < 75 days, and the 90d bands from 75 days (same rule as apexlive.monitor).

| Code | Severity | Condition | Action |
|---|---|---|---|
| DRAWDOWN_BREACH | CRITICAL | Realised max drawdown since shadow start exceeds the horizon max_dd p95. | Disable new entries for this candidate/portfolio pending review. |
| RETURN_DEGRADATION | WARN | After >= 30 elapsed days, realised return is below the horizon return p05. | Flag. If still below p05 at the next horizon check (60d/90d), disable the candidate pending review. |
| TRADE_FREQ_ANOMALY | WARN | After >= 30 elapsed days, realised closed-trade count is outside the horizon trade_count [p05, p95]. | Flag and check the live implementation matches the registered code/params; disable if the mismatch is caused by an implementation or feed difference. |
| WIN_RATE_ANOMALY | INFO | After >= 30 elapsed days and >= 10 closed trades, realised win rate is outside the horizon win_rate [p05, p95]. | Record only; not a disable trigger on its own. |
| ROLLING_DD_BREAKER | RISK | Portfolio (or any candidate run with the breaker) loses >= 4% over 5 calendar days or >= 6% over 20 calendar days. | Halt new entries until the rolling drawdown recovers (proposed defaults). |
| OWNER_DAILY_LIMIT | RISK | Equity falls >= 2.5% from the day's starting equity (22:00 UTC reset). | Halt new entries for the rest of the trading day (owner limit). |
| FEED_STALENESS | CRITICAL | No closed bar received within 2.5x the timeframe bar duration. | Suspend decisions for the affected feed until it recovers. |
| LEDGER_INVALID | CRITICAL | Hash-chain verification of the shadow ledger fails. | Stop the shadow run for that ledger and investigate. |

Notes: standalone candidates are calibrated at the backtest default of 1% risk per trade. If a candidate is shadowed at a different slot risk (for example 0.5% inside the portfolio), its return and drawdown bands scale linearly with the risk fraction to first order, but trade counts do not. Bands are calendar-day horizons. Low-frequency strategies can have wide win-rate bands.


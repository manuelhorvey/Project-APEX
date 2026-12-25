# Pre-Registered Live Shadow Forecast Bands — T09 BTC Donchian Ensemble (Cent)

> **Lifecycle status: SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed).** See [strategy registry](../registry/strategy_registry.md). Band values below are unchanged from pre-registration.

- **Generated (UTC):** `2026-12-25T12:53:09.104744+00:00`
- **OOS calibration window:** `2019-08-17T00:00:00Z` to `2024-12-31T23:59:59Z` (pre-2025, holdout untouched)
- **Method:** Moving block bootstrap (`block_len=5d`, `n_boot=10000`, `seed=20261225`)
- **Profile:** `exness-standard-cent`, virtual equity `$500.00`

These bands are committed to Git **before** live shadow execution starts. The commit SHA of this file is recorded in every Engine 02 shadow ledger header so live results are judged strictly against pre-registered expectations.

## T09_BTC_D1_CENT (D1)

- **Params:** `{"channels": [10, 20, 40, 80], "stop_atr_mult": 2.0, "mode": "long_short"}`
- **OOS baseline (2019–2024):** return `24.63%`, max DD `4.69%`, Sharpe `0.87`, trades `65`, win rate `35.4%`

| Horizon | Metric | p05 | p25 | p50 (Median) | p75 | p95 | Mean | Std |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 30d | Return (%) | -1.58 | -0.41 | 0.18 | 0.92 | 2.88 | 0.34 | 1.34 |
| 30d | Max DD (%) | 0.20 | 0.39 | 0.65 | 1.14 | 2.42 | 0.90 | 0.75 |
| 30d | Trades | 0.00 | 0.00 | 1.00 | 2.00 | 3.00 | 0.98 | 0.96 |
| 30d | Win Rate (%) | 0.00 | 0.00 | 0.00 | 100.00 | 100.00 | 35.62 | 42.25 |
| 60d | Return (%) | -2.25 | -0.52 | 0.49 | 1.76 | 4.15 | 0.68 | 1.95 |
| 60d | Max DD (%) | 0.38 | 0.71 | 1.12 | 1.86 | 3.34 | 1.41 | 0.97 |
| 60d | Trades | 0.00 | 1.00 | 2.00 | 3.00 | 4.00 | 1.98 | 1.36 |
| 60d | Win Rate (%) | 0.00 | 0.00 | 33.33 | 50.00 | 100.00 | 35.84 | 36.74 |
| 90d | Return (%) | -2.54 | -0.48 | 0.87 | 2.45 | 5.18 | 1.06 | 2.35 |
| 90d | Max DD (%) | 0.55 | 0.96 | 1.50 | 2.34 | 3.95 | 1.79 | 1.09 |
| 90d | Trades | 1.00 | 2.00 | 3.00 | 4.00 | 6.00 | 2.97 | 1.66 |
| 90d | Win Rate (%) | 0.00 | 0.00 | 33.33 | 50.00 | 100.00 | 36.37 | 31.68 |

## T09_BTC_H4_CENT (H4)

- **Params:** `{"channels": [20, 40, 80, 160], "stop_atr_mult": 3.0, "mode": "long_short"}`
- **OOS baseline (2019–2024):** return `33.61%`, max DD `5.44%`, Sharpe `1.03`, trades `256`, win rate `30.9%`

| Horizon | Metric | p05 | p25 | p50 (Median) | p75 | p95 | Mean | Std |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 30d | Return (%) | -1.93 | -0.61 | 0.28 | 1.38 | 3.59 | 0.48 | 1.69 |
| 30d | Max DD (%) | 0.40 | 0.68 | 1.01 | 1.51 | 2.71 | 1.19 | 0.72 |
| 30d | Trades | 1.00 | 3.00 | 4.00 | 5.00 | 7.00 | 3.89 | 1.88 |
| 30d | Win Rate (%) | 0.00 | 11.11 | 33.33 | 50.00 | 100.00 | 32.91 | 27.45 |
| 60d | Return (%) | -2.59 | -0.70 | 0.73 | 2.32 | 5.12 | 0.91 | 2.35 |
| 60d | Max DD (%) | 0.68 | 1.11 | 1.58 | 2.28 | 3.65 | 1.80 | 0.95 |
| 60d | Trades | 4.00 | 6.00 | 8.00 | 10.00 | 12.00 | 7.81 | 2.65 |
| 60d | Win Rate (%) | 0.00 | 20.00 | 30.77 | 42.86 | 62.50 | 32.13 | 17.74 |
| 90d | Return (%) | -3.00 | -0.64 | 1.16 | 3.11 | 6.39 | 1.36 | 2.86 |
| 90d | Max DD (%) | 0.94 | 1.45 | 2.00 | 2.85 | 4.39 | 2.25 | 1.09 |
| 90d | Trades | 7.00 | 9.00 | 12.00 | 14.00 | 17.00 | 11.73 | 3.24 |
| 90d | Win Rate (%) | 10.00 | 22.22 | 30.77 | 40.00 | 55.56 | 31.71 | 14.12 |

## T09_BTC_H1_CENT (H1)

- **Params:** `{"channels": [48, 96, 192, 384], "stop_atr_mult": 3.0, "mode": "long_only"}`
- **OOS baseline (2019–2024):** return `69.58%`, max DD `12.31%`, Sharpe `1.19`, trades `273`, win rate `23.8%`

| Horizon | Metric | p05 | p25 | p50 (Median) | p75 | p95 | Mean | Std |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 30d | Return (%) | -2.74 | -0.88 | 0.48 | 2.24 | 5.68 | 0.85 | 2.63 |
| 30d | Max DD (%) | 0.50 | 0.93 | 1.43 | 2.17 | 3.98 | 1.70 | 1.09 |
| 30d | Trades | 1.00 | 3.00 | 4.00 | 5.00 | 8.00 | 4.14 | 1.92 |
| 30d | Win Rate (%) | 0.00 | 0.00 | 25.00 | 40.00 | 71.43 | 25.63 | 25.11 |
| 60d | Return (%) | -3.65 | -0.78 | 1.31 | 3.96 | 8.47 | 1.74 | 3.69 |
| 60d | Max DD (%) | 0.94 | 1.58 | 2.30 | 3.27 | 5.29 | 2.59 | 1.39 |
| 60d | Trades | 4.00 | 6.00 | 8.00 | 10.00 | 13.00 | 8.29 | 2.72 |
| 60d | Win Rate (%) | 0.00 | 13.33 | 23.08 | 33.33 | 55.56 | 24.88 | 16.60 |
| 90d | Return (%) | -4.24 | -0.64 | 2.13 | 5.32 | 10.60 | 2.54 | 4.60 |
| 90d | Max DD (%) | 1.31 | 2.08 | 2.90 | 4.12 | 6.41 | 3.27 | 1.61 |
| 90d | Trades | 7.00 | 10.00 | 12.00 | 15.00 | 18.00 | 12.42 | 3.42 |
| 90d | Win Rate (%) | 6.25 | 15.38 | 23.08 | 33.33 | 46.15 | 24.42 | 12.77 |

## Alarm Rules Derived from Pre-Registered Bands

- **Drawdown alarm (CRITICAL):** realized live max drawdown exceeds horizon `p95` (or 30d `p95` while `< 30` days elapsed).
- **Return degradation alarm (WARN):** realized live return falls below horizon `p05` after at least 30 days elapsed.
- **Trade frequency anomaly (WARN):** realized trade count outside `[p05, p95]` after at least 30 days elapsed.
- **Feed staleness alarm (CRITICAL):** no closed bar received within `2.5x` the timeframe bar duration.


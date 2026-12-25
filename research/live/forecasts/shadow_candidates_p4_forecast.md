# P4 Brent Seasonality Forecast Bands — computed, NOT registered

> **Status: computed, NOT registered.** These bands were computed during the Exness-data cross-check and are committed for the record only. They are **not** pre-registered for any shadow or live run, Brent is **not** running in the shadow engine, and no ledger is judged against them. Registering Brent would need a separate owner decision and a commit before any shadow start.

- **Generated (UTC):** `2026-12-25T16:40:59.617637+00:00`
- **Development cutoff:** `2024-12-31T23:59:59Z` (holdout used: `false`)
- **Method:** moving block bootstrap (`block_len=5d`, `n_boot=10000`, `seed=20261225`), using the `research/live/scripts/build_shadow_forecasts.py` helpers
- **Lifecycle:** Brent seasonality is UNDER INVESTIGATION (see [strategy registry](../registry/strategy_registry.md)). The Exness cross-check found development results consistent across sources, but the 4-trade 2025–2026 sample flips sign between HistData (+0.23) and Exness (−0.08).
- **Source report:** [research/exness-crosscheck/REPORT.md](../../exness-crosscheck/REPORT.md), section C. Machine-readable bands: [shadow_candidates_p4_forecast.json](shadow_candidates_p4_forecast.json).

## P4_BRENT_SEASONAL_D1_CENT

- **Symbol / timeframe / profile:** BRENT D1 `exness-standard-cent`
- **Strategy:** `REOPENED_ENERGY_SEASONALITY` params `{"exit_mode": "signal", "mode": "driving_seasonal"}`
- **Protocol:** energy/run_evaluation.py diagnose_nominated: fixed modal config on rolling WF OOS folds (D1 is=504, oos=252, step=252, warmup=260), stitched; 1.5% p.a. financing; modelled spread 0.04.
- **Risk:** apexbt RiskConfig defaults (1% risk/trade, owner limits), breaker off
- **Dev OOS Sharpe:** reported 0.25, reproduced 0.25; trades reproduced 20
- **Series:** HistData BRENT D1 (development protocol source)

| Horizon | Metric | p05 | p25 | p50 | p75 | p95 | Mean | Std |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30d | return_pct | -2.02 | -0.53 | 0.00 | 0.70 | 2.16 | 0.10 | 1.31 |
| 30d | max_dd_pct | 0.00 | 0.25 | 0.65 | 1.20 | 2.79 | 0.90 | 0.92 |
| 30d | trade_count | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 | 0.14 | 0.37 |
| 30d | win_rate_pct | 0.00 | 0.00 | 0.00 | 100.00 | 100.00 | 27.20 | 43.87 |
| 60d | return_pct | -2.78 | -0.87 | 0.14 | 1.19 | 3.14 | 0.18 | 1.84 |
| 60d | max_dd_pct | 0.21 | 0.68 | 1.19 | 2.03 | 3.92 | 1.52 | 1.18 |
| 60d | trade_count | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 | 0.26 | 0.51 |
| 60d | win_rate_pct | 0.00 | 0.00 | 0.00 | 100.00 | 100.00 | 28.28 | 43.63 |
| 90d | return_pct | -3.36 | -1.11 | 0.26 | 1.58 | 4.07 | 0.28 | 2.30 |
| 90d | max_dd_pct | 0.47 | 1.02 | 1.67 | 2.67 | 4.89 | 2.01 | 1.36 |
| 90d | trade_count | 0.00 | 0.00 | 0.00 | 1.00 | 2.00 | 0.41 | 0.64 |
| 90d | win_rate_pct | 0.00 | 0.00 | 0.00 | 50.00 | 100.00 | 27.87 | 42.83 |

## SENSITIVITY_P4_BRENT_SEASONAL_D1_CENT_EXNESS

- **Symbol / timeframe / profile:** BRENT D1 `exness-standard-cent`
- **Strategy:** `REOPENED_ENERGY_SEASONALITY` params `{"exit_mode": "signal", "mode": "driving_seasonal"}`
- **Protocol:** energy/run_evaluation.py diagnose_nominated: fixed modal config on rolling WF OOS folds (D1 is=504, oos=252, step=252, warmup=260), stitched; 1.5% p.a. financing; modelled spread 0.04.
- **Risk:** apexbt RiskConfig defaults (1% risk/trade, owner limits), breaker off
- **Dev OOS Sharpe:** reported n/a, reproduced 0.24; trades reproduced 6
- **Series:** Exness UKOIL D1, weekend bars removed (sensitivity only)

| Horizon | Metric | p05 | p25 | p50 | p75 | p95 | Mean | Std |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30d | return_pct | -2.72 | -0.84 | 0.00 | 0.96 | 3.36 | 0.14 | 1.88 |
| 30d | max_dd_pct | 0.00 | 0.45 | 0.94 | 1.79 | 4.04 | 1.34 | 1.28 |
| 30d | trade_count | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 | 0.17 | 0.41 |
| 30d | win_rate_pct | 0.00 | 0.00 | 0.00 | 100.00 | 100.00 | 32.30 | 45.73 |
| 60d | return_pct | -3.88 | -1.39 | 0.09 | 1.65 | 5.03 | 0.24 | 2.69 |
| 60d | max_dd_pct | 0.44 | 1.02 | 1.80 | 3.01 | 5.31 | 2.22 | 1.59 |
| 60d | trade_count | 0.00 | 0.00 | 0.00 | 1.00 | 1.00 | 0.34 | 0.57 |
| 60d | win_rate_pct | 0.00 | 0.00 | 0.00 | 100.00 | 100.00 | 33.85 | 45.41 |
| 90d | return_pct | -4.69 | -1.70 | 0.17 | 2.24 | 6.41 | 0.39 | 3.35 |
| 90d | max_dd_pct | 0.75 | 1.53 | 2.44 | 3.93 | 6.40 | 2.91 | 1.82 |
| 90d | trade_count | 0.00 | 0.00 | 0.00 | 1.00 | 2.00 | 0.51 | 0.70 |
| 90d | win_rate_pct | 0.00 | 0.00 | 0.00 | 100.00 | 100.00 | 33.06 | 44.17 |

## SENSITIVITY_WTI_T09_D1_CENT_EXNESS_NOT_REGISTERED

- **Symbol / timeframe / profile:** WTI D1 `exness-standard-cent`
- **Strategy:** `T09_DONCHIAN` params `{"channels": [10, 20, 40, 60], "exit_mode": "fixed_2p5r"}`
- **Protocol:** energy/run_evaluation.py diagnose_nominated: fixed modal config on rolling WF OOS folds (D1 is=504, oos=252, step=252, warmup=260), stitched; 1.5% p.a. financing; modelled spread 0.04.
- **Risk:** apexbt RiskConfig defaults (1% risk/trade, owner limits), breaker off
- **Dev OOS Sharpe:** reported n/a, reproduced 0.02; trades reproduced 21
- **Series:** Exness USOIL D1, weekend bars removed (WTI failed pre-declared rule; not registered)

| Horizon | Metric | p05 | p25 | p50 | p75 | p95 | Mean | Std |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30d | return_pct | -1.65 | -0.64 | 0.00 | 0.61 | 1.69 | -0.01 | 1.00 |
| 30d | max_dd_pct | 0.05 | 0.40 | 0.70 | 1.18 | 1.98 | 0.85 | 0.60 |
| 30d | trade_count | 0.00 | 0.00 | 0.00 | 1.00 | 2.00 | 0.45 | 0.65 |
| 30d | win_rate_pct | 0.00 | 0.00 | 0.00 | 50.00 | 100.00 | 27.41 | 42.29 |
| 60d | return_pct | -2.29 | -0.93 | -0.02 | 0.91 | 2.34 | -0.01 | 1.41 |
| 60d | max_dd_pct | 0.40 | 0.78 | 1.21 | 1.79 | 2.86 | 1.37 | 0.78 |
| 60d | trade_count | 0.00 | 0.00 | 1.00 | 1.00 | 3.00 | 0.89 | 0.91 |
| 60d | win_rate_pct | 0.00 | 0.00 | 0.00 | 50.00 | 100.00 | 29.16 | 40.52 |
| 90d | return_pct | -2.89 | -1.15 | -0.00 | 1.17 | 2.87 | -0.00 | 1.76 |
| 90d | max_dd_pct | 0.61 | 1.05 | 1.58 | 2.25 | 3.59 | 1.76 | 0.94 |
| 90d | trade_count | 0.00 | 0.00 | 1.00 | 2.00 | 3.00 | 1.33 | 1.11 |
| 90d | win_rate_pct | 0.00 | 0.00 | 0.00 | 50.00 | 100.00 | 28.76 | 37.93 |


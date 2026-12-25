# Project APEX Gate 3 — Specialist B (Carry) Pre-Declared Research Plan

Task: APEX-G3-B  
Folder: `research/gate3/strategies/B-carry/`  
Date: 2026-12-25

## 1. Universe, Data, and Swap Model
- **FX Universe (M03, M07)**: All 15 Exness-offered FX pairs in the broker profiles:
  `EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY`.
  - Development window: `2008-01-01` to `2024-12-31` (common full-universe overlap; includes 2008 GFC, 2015 CHF unpeg, 2020 COVID, 2022 rate shock).
  - Locked Holdout: `2025-01-01` to `2026-11-12` (evaluated ONCE per nominated config, max 3 per candidate).
  - Macro carry table: `CARRY_3M_DIFF.parquet` (FRED OECD 3-month interbank rate differentials, monthly, % p.a.). **Strictly lagged by 1 calendar month** (at timestamp `ts`, use the latest observation with `date <= (first day of ts's month - 1 month)`) to prevent look-ahead.
  - Note on holdout rate coverage: EUR and GBP pairs in `CARRY_3M_DIFF` end `2026-01-01`; USD/JPY/CHF/AUD/NZD/CAD run through `2026-11-01`. During 2026-02..2026-11 holdout, missing lagged EUR/GBP rates are forward-filled from their last available observation (`2026-01-01`) with explicit staleness documentation.
- **Oil Universe (M09)**: `WTI` and `BRENT` HistData D1/H4/H1 (`2010-11-15` to `2026-11-12`).
  - Curve data: `WTI_CURVE_EIA.parquet` (EIA NYMEX WTI futures C1–C4 daily settlements, ends `2024-04-05`). **Strictly lagged by 1 trading day** (`curve_date < ts.date()`).
  - Development window for M09: `2010-11-15` to `2024-04-05`.
  - Holdout limitation: EIA C1–C4 cannot test `2025-01-01` onward. We check whether `FRED_WTI_SPOT` vs `Yahoo CL=F` (spot-vs-front-month basis proxy) correlates with EIA C1–C2 in development and document holdout untestability honestly.
- **Broker Profiles**: Both `exness-standard.json` (USD, $500) and `exness-standard-cent.json` (USC, $500 = 50,000 USC) with `ResearchOverrides(volume_step_fallback=0.01)`.
- **Time-Varying Swap Model**: Local subclass `TimeVaryingSwapBacktestEngine` (see `HARNESS_ISSUES.md`) applies the exact `apexbt` `rate_diff` formula using the causal 1-month lagged `CARRY_3M_DIFF` rate minus `broker_markup_annual` (baseline `1.5%` p.a., sensitivity at `0.0%, 1.5%, 2.5%, 3.5%`).
- **Owner Risk Limits (fixed, never loosened)**: 1% risk/trade ATR sizing rounded down, skip below min lot, min 1:2.5 R:R when targets used, max 4 positions, 2% aggregate open risk, 2.5% daily DD halt.

## 2. Walk-Forward Design
- **FX D1 (2008–2024, ~4,420 bars)**: Rolling walk-forward, `is_bars = 1008` (~4 years), `oos_bars = 504` (~2 years), `step_bars = 504` (~2 years, non-overlapping OOS folds). Justification: 4-year IS captures at least one interest-rate cycle without overfitting to a single ZIRP regime; 2-year non-overlapping OOS avoids cold-start starvation for 120-bar trend lookbacks while yielding 6 clean OOS folds spanning 2012–2024.
- **FX H1 Intraday (2018–2024, focused 6-pair liquid subset EURUSD, GBPUSD, USDJPY, AUDUSD, EURGBP, AUDJPY)**: Rolling walk-forward, `is_bars = 6000` (~1 year H1), `oos_bars = 3000` (~6 months H1), `step_bars = 3000` to keep runtime sane while testing whether carry adds value as an intraday direction filter.
- **Oil D1 (2010-11 to 2024-04, ~3,000 bars)**: Rolling walk-forward, `is_bars = 756` (~3 years), `oos_bars = 378` (~1.5 years), `step_bars = 378` (non-overlapping OOS folds).
- Selection metric: in-sample `sharpe` (requiring `n_trades >= 10` to avoid degenerate 1-trade folds).

## 3. Pre-Declared Parameter Grids
### M03(a) — FX Carry Tilt / Filter on T01 TSMOM (Swing D1)
- `lookback_bars`: `[20, 60, 120]`
- `rebalance_every_bars`: `[21]`
- `stop_atr_mult`: `[1.5, 2.0]`
- `min_carry_pct`: `[0.0, 0.5, -0.5]` (take T01 trade iff `direction * lagged_diff >= min_carry_pct`)
- Grid size: 18 configs.

### M03(a) — FX Carry as Intraday Direction Filter (H1)
- `lookback_bars`: `[24, 120, 480]` (1d, 5d, 20d)
- `rebalance_every_bars`: `[24]`
- `stop_atr_mult`: `[1.5, 2.0]`
- `min_carry_pct`: `[0.0, 0.5]`
- Grid size: 12 configs.

### M03(b) — Small Concentrated FX Carry Book (Swing D1)
- `top_k`: `[1, 2]` (max 1 or 2 full-risk positions, respecting 2% aggregate risk cap)
- `min_carry_pct`: `[1.0, 1.5, 2.5]` (% p.a. minimum absolute rate differential)
- `rebalance_every_bars`: `[21, 63]` (monthly, quarterly)
- `stop_atr_mult`: `[1.5, 2.5]`
- Grid size: 24 configs.

### M09 — Commodity Carry / Basis (WTI / Brent, Swing D1)
- `curve_leg`: `["c1_c2", "c1_c4"]`
- `min_slope_pct`: `[0.0, 0.3, 0.75]`
- `direction_mode`: `["both", "long_only"]`
- `stop_atr_mult`: `[1.5, 2.0]`
- `rebalance_every_bars`: `[21]`
- Grid size: 24 configs.

### M07 — Momentum / Carry Crash Stress Test (Diagnostic)
- Episodes:
  1. 2008 GFC FX Carry Crash (`2008-07-01` to `2009-03-31`)
  2. 2015 SNB CHF Unpeg (`2015-01-01` to `2015-02-28`)
  3. 2020 March COVID Liquidity Shock (`2020-02-15` to `2020-04-30`)
  4. 2022 Rate-Shock / JPY & GBP Stress (`2022-01-01` to `2022-12-31`)
- Evaluated on nominated M03(a), M03(b), and T01 benchmark: return, max DD, worst day, skew, kurtosis, 2.5% daily DD halt triggers, and comparison against an unhalted diagnostic run.

# Gate 3 Specialist C — Pre-Declared Research Plan (Mean Reversion & Levels)

Task: `APEX-G3-C` | Folder: `research/gate3/strategies/C-meanrev/`
Written prior to running any backtests or inspecting holdout data.

## 1. Universe, Broker Profiles & Data Policy
- **Profiles (side-by-side)**:
  1. `exness-standard` ($500 USD, 100k FX contract, 0.01 min lot / 0.01 step via `ResearchOverrides(volume_step_fallback=0.01)`)
  2. `exness-standard-cent` (50,000 USC = $500 USD, 1k FX contract, 0.01 min lot / 0.01 step)
- **FX Universe**: Both Exness profiles define **15 FX pairs**:
  `AUDCAD, AUDJPY, AUDUSD, CHFJPY, EURGBP, EURJPY, EURUSD, GBPCHF, GBPJPY, GBPUSD, NZDJPY, NZDUSD, USDCAD, USDCHF, USDJPY`.
  The remaining 13 of the 28 HistData FX crosses (`AUDCHF, AUDNZD, CADCHF, CADJPY, EURAUD, EURCAD, EURCHF, EURNZD, GBPAUD, GBPCAD, GBPNZD, NZDCAD, NZDCHF`) are not offered in the Exness broker profiles and fail closed (`SkipReason.NOT_OFFERED`). We document this explicitly and test the 15 Exness-offered FX pairs in the harness (plus 7 majors on M15).
- **Spreads (cost-sensitive reversion)**:
  - Separate tick-derived spread files (`research/gate3/data/parquet/spreads/`) exist for all **7 FX majors** (`AUDUSD, EURUSD, GBPUSD, NZDUSD, USDCAD, USDCHF, USDJPY`) from 2015-01-01 to 2026-11-13 at M15, H1, and D1.
  - We join `spread_mean` directly on `ts` for M15, H1, and D1. For H4 (no separate H4 spread file), we aggregate H1 `spread_mean` to 4-hour UTC buckets (`ts.dt.floor("4h")`) and join on `ts`.
  - For the 8 offered crosses without separate spread files, we fall back to `CostConfig.default_spread_price_units` (Gate 2 Specialist E table) and document exact coverage % per symbol.
- **Swaps**:
  - Populated for all 15 FX pairs via `SwapRateConfig(mode="rate_diff", base_rate_annual=..., quote_rate_annual=..., broker_markup_annual=0.015)` using the **development-period (2015–2024) mean** from `CARRY_3M_DIFF.parquet` (strictly causal — no holdout rates used), with Wednesday triple swap (`triple_swap_weekday=2`).
- **Fixed Owner Risk Limits (never loosened)**:
  - 1% risk/trade fixed-fractional ATR sizing rounded DOWN, skip below min lot, min 1:2.5 R:R where targets are used, max 4 concurrent positions, 2% aggregate open risk, 2.5% daily DD halt.

## 2. Splits & Walk-Forward Protocol
- **Development period**:
  - D1 & H4: `2015-01-01` → `2024-12-31` (100% tick-spread coverage for majors).
  - H1: `2018-01-01` → `2024-12-31` (7 years, ~43k bars/pair).
  - M15 (focused 7 majors): `2022-01-01` → `2024-12-31` (3 years, ~75k bars/pair).
- **LOCKED HOLDOUT**: `2025-01-01` → end (`2026-11-13`). Untouched during development. Evaluated **strictly ONCE** per nominated final configuration (max 3 per candidate), logged to `trials.jsonl`.
- **Walk-Forward**: Rolling walk-forward (FX cointegration, spreads, and mean-reversion regimes drift over macro cycles; rolling windows adapt instead of anchoring on stale regimes):
  - D1: `is_bars=504`, `oos_bars=126`, `step_bars=126` (~16 folds).
  - H4: `is_bars=2000`, `oos_bars=500`, `step_bars=500` (~24 folds).
  - H1: `is_bars=4000`, `oos_bars=1000`, `step_bars=1000` (~38 folds).
  - M15: `is_bars=8000`, `oos_bars=2000`, `step_bars=2000` (~33 folds).

## 3. Pre-Declared Parameter Grids

### Candidate 1: R04 — FX Cointegration Pairs (H1, H4, D1)
- **Economically linked Exness-offered pairs (6 pairs)**:
  `(AUDUSD, NZDUSD)`, `(EURUSD, GBPUSD)`, `(AUDJPY, NZDJPY)`, `(EURJPY, GBPJPY)`, `(EURUSD, USDCHF)` [inverse], `(AUDCAD, USDCAD)`.
  *(Note: `AUDCAD/NZDCAD` and `EURCHF/USDCHF` contain `NOT_OFFERED` legs on Exness profiles; we run a separate standalone HistData cointegration + lot-rounding diagnostic for them.)*
- **Rules**: Rolling OLS `log(A) = a + beta*log(B) + e` over `coint_window`; causal Engle-Granger ADF(1) t-stat `<= adf_crit`; enter both legs when `|z| >= z_entry`; exit when `|z| <= z_exit` (0.25) or `bars_held >= max_hold_bars` (D1: 30, H4: 60, H1: 120). Each leg uses 1 slot (2 of 4 slots per pair) with `strength=0.5` (0.5% risk/leg so 1 pair = 1%, 2 pairs = 2% cap) and `stop_atr_mult=2.0`.
- **Tracking-error audit**: Measure continuous ideal beta-matched lot ratio vs broker-rounded (0.01 step) actual lot ratio, plus orphan single-leg rate when one leg is skipped.
- **Grid (8 configs per horizon)**:
  - `coint_window`: D1 `[120, 250]`, H4 `[200, 400]`, H1 `[300, 600]`
  - `z_entry`: `[2.0, 2.5]`
  - `adf_crit`: `[-3.04, -3.34]` (10% and 5% MacKinnon n=2 critical values)

### Candidate 2: R09 — Bollinger / Z-Score Single-Pair FX Reversion (D1, H4, H1 on 15 FX; M15 on 7 majors)
- **Rules**: Causal SMA + rolling std over `bb_window`; enter LONG when `z <= -z_entry`, SHORT when `z >= +z_entry`.
- **Strict 1:2.5 net R:R after costs**: All compliant geometries enforce `(target - rt_cost_px) / (stop + rt_cost_px) >= 2.5`.
- **Grid (12 configs per horizon)**:
  - `bb_window`: `[20, 40]`
  - `z_entry`: `[2.0, 2.5]`
  - `geom`:
    1. `mean_target`: target = `|close - ma|` (mean reversion to SMA), stop sized for >= 2.5 net R:R
    2. `ext_1p5`: target = `1.5 * |close - ma|`, stop sized for >= 2.5 net R:R
    3. `atr_stop`: stop = `1.0 * ATR(14)`, target = `2.55 * stop + 3.6 * rt_cost_px`
- **Diagnostic ablation (non-compliant, clearly labeled)**: unconstrained z-exit at `z=0` (`target_distance=None`, `stop_atr_mult=1.5`) to test whether gross/net reversion edge exists before the 1:2.5 R:R constraint.

### Candidate 3: S01/S02 — Round-Number S/R Filter (Osler 2000) — FILTER ONLY
- Wraps best development `R09` configuration AND harness `T01` TSMOM reference.
- Conditions entries on proximity to `00` / `50` pip levels (`0.0050` non-JPY, `0.50` JPY).
- **Grid (4 configs per base strategy)**:
  - `level_type`: `["00_50", "00_only"]`
  - `tol_atr_frac`: `[0.15, 0.30]`
- Controlled OOS A/B comparison vs unfiltered base strategy.

## 4. Benchmarks, Stress Tests & Statistical Validation
- Benchmarks: `T03HistoricalMeanStrategy`, `T01TSMOMStrategy`, `BuyAndHoldStrategy`, `FlatCashStrategy`.
- Cost stress: `1.0x`, `1.5x`, `2.0x` spread multipliers.
- Statistical tests: Deflated Sharpe Ratio (using cumulative `TrialsLedger` count), White's Reality Check, Hansen's SPA test, Monte Carlo trade resampling (DD p95), stationary bootstrap Sharpe 95% CI, parameter sensitivity.

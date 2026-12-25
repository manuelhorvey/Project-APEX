# Project APEX — Gate 3B Pre-Declared Research Plan: FX Crosses

**Task ID:** `APEX-G3B-FXX`  
**Folder:** `research/gate3b/fx-crosses/`  
**Date:** 2026-12-25 (UTC)  
**Scope:** Instrument-specific strategy discovery across all 8 Exness-offered FX crosses, side-by-side on Exness Standard and Exness Standard Cent, across Swing (`D1`, `H4`) and Intraday (`H1`, `M15`) horizons.

---

## 1. Instrument Universe & Data Quality Notes

| Instrument | Quote / Profit Ccy | Causal FX Conversion Pair | D1 Coverage | Known Data Gaps / Notes |
|---|---|---|---|---|
| `EURGBP` | GBP | `GBPUSD` | 2002-03-03 → 2026-11-12 | No tick-spread sidecar (use E-table: 1.2 pips) |
| `GBPJPY` | JPY | `USDJPY` | 2002-04-30 → 2026-11-12 | No tick-spread sidecar (use E-table: 2.5 pips) |
| `EURJPY` | JPY | `USDJPY` | 2002-03-03 → 2026-11-12 | No tick-spread sidecar (use E-table: 1.8 pips) |
| `AUDJPY` | JPY | `USDJPY` | 2002-08-19 → 2026-11-12 | **2012 data gap (~238 D1 bars missing)**; E-table: 1.8 pips |
| `AUDCAD` | CAD | `USDCAD` | 2007-09-30 → 2026-11-12 | No tick-spread sidecar (use E-table: 2.2 pips) |
| `GBPCHF` | CHF | `USDCHF` | 2002-08-19 → 2026-11-12 | Includes 2015-01-15 SNB CHF unpeg; E-table: 2.5 pips |
| `CHFJPY` | JPY | `USDJPY` | 2002-08-19 → 2026-11-12 | Includes 2015-01-15 SNB CHF unpeg; E-table: 2.2 pips |
| `NZDJPY` | JPY | `USDJPY` | 2006-09-03 → 2026-11-12 | No tick-spread sidecar (use E-table: 2.2 pips) |

- **Causal FX P&L Conversion Fix (Local):** Every single-instrument backtest loads `{cross_sym: df_cross, conv_sym: df_conv}` into `BacktestEngine` while the strategy emits signals strictly for `cross_sym`. This supplies causal bar-by-bar `fx_open` conversion rates and eliminates the Gate 3 `MISSING_FX_RATE` skip issue (documented in `HARNESS_ISSUES.md`).
- **Carry Macro Series:** `CARRY_3M_DIFF.parquet` (FRED OECD 3-month interbank rate differentials, monthly, % p.a.) is strictly lagged by 1 calendar month (`date <= first_of_month(ts) - 1 month`) to guarantee zero look-ahead. For EUR/GBP pairs where FRED series end `2026-01-01`, holdout months `2026-02..2026-11` forward-fill the last known lagged value with explicit documentation.

---

## 2. Broker Profiles, Risk Limits & Cost Model

- **Profiles (side by side):**
  1. `exness-standard`: $500 USD, `contract_size=100,000`, `min_lot=0.01`, `volume_step=0.01` (via `ResearchOverrides(volume_step_fallback=0.01)`).
  2. `exness-standard-cent`: $500 USD (50,000 USC), `contract_size=1,000`, `min_lot=0.01`, `volume_step=0.01`.
- **Owner Risk Limits (fixed, never loosened):**
  - `initial_equity_usd = 500.0`
  - `risk_per_trade_pct = 0.01` ($5 on $500)
  - `min_reward_to_risk = 2.5` (enforced whenever a take-profit target is used)
  - `max_concurrent_positions = 4`, `max_aggregate_open_risk_pct = 0.02` ($10)
  - `daily_dd_halt_pct = 0.025` (2.5% daily equity DD halt)
  - Round volume strictly DOWN to `volume_step`; skip if `< min_lot` or if `min_lot` exceeds risk budget.
  - **Additional Risk Reporting:** Rolling **5-day** and **20-day** equity drawdowns reported on every OOS and holdout run (addressing Gate 3's multi-week grind finding).
- **Cost & Swap Model:**
  - Base spreads: Gate 2 Specialist E table (`CostConfig.default_spread_price_units`) + 15% of spread slippage per side (`default_slippage_spread_frac=0.15`).
  - **Cost Stress Multipliers:** `1.0x`, `1.5x`, `2.0x`, and **`2.5x`** (extra stress for crosses because no tick-spread sidecars exist).
  - **Swaps:** `SwapRateConfig(mode="rate_diff", base_rate_annual=..., quote_rate_annual=..., broker_markup_annual=0.015)` calibrated from each cross's development-period mean `CARRY_3M_DIFF` rates (strictly <= 2024-12-31) with 1.5% annual retail financing markup and triple Wednesday rollover.

---

## 3. Pre-Declared Strategy Library & Parameter Grid

Every strategy is wrapped in a causal `WarmupGatedStrategy` that suppresses all orders for `ts < trade_start_ts` while updating indicators strictly on `<= ts`. All strategy classes are verified with `apexbt.verify_no_lookahead()` before running.

### Exit Archetypes Compared
1. `fixed_2p5r`: Hard ATR stop (`stop_atr_mult=1.5` on D1/H4, `1.2` on H1/M15) + fixed `2.5R` take-profit target.
2. `atr_trail`: Hard initial ATR stop (`1.5*ATR`) + causal trailing stop exit (`direction=0` when close breaches peak/trough by `2.0*ATR`).
3. `channel_exit`: Hard initial ATR stop (`1.5*ATR`) + causal opposite channel / midline exit.
4. `time_stop`: Hard initial ATR stop (`1.5*ATR`) + fixed holding-bar / session-close exit.

### Strategy Families (Small Pre-Declared Grids)

| Family ID | Origin | Holdout Status | Timeframes | Pre-Declared Configurations | Count |
|---|---|---|---|---|---|
| `T01_TSMOM` | Gate 3 | `partially_contaminated` | D1, H4, H1 | D1/H4: `lb` ∈ {60, 120} × {`atr_trail`, `fixed_2p5r`} + `lb=252` `atr_trail` (5). H1: `lb` ∈ {120, 240} × {`atr_trail`, `fixed_2p5r`} (4). | 5 (D1/H4), 4 (H1) |
| `T02_MULTI_TREND` | Gate 3 | `partially_contaminated` | D1, H4, H1 | 1m/3m/12m sign blend × {`atr_trail`, `fixed_2p5r`}. | 2 |
| `T09_DONCHIAN` | Gate 3 | `partially_contaminated` | D1, H4, H1, M15 | D1/H4/H1: `N` ∈ {20, 40, 55} × `channel_exit(N//2)` + `N=20` × {`atr_trail`, `fixed_2p5r`} (5). M15: `N` ∈ {20, 40} × `channel_exit` (2). | 5 (D1/H4/H1), 2 (M15) |
| `R09_ZSCORE_REV` | Gate 3 | `partially_contaminated` | D1, H4, H1, M15 | D1/H4/H1: `win` ∈ {20, 40}, `z=2.0` × {`time_stop`, `fixed_2p5r`} (4). M15: `win=20` × {`time_stop`, `fixed_2p5r`} (2). | 4 (D1/H4/H1), 2 (M15) |
| `BOLLINGER_REV` | Gate 3 | `partially_contaminated` | D1, H4, H1, M15 | `win=20, k=2.0` × {`channel_exit` (midline), `fixed_2p5r`}. | 2 |
| `CARRY_TILT` | Gate 3 | `partially_contaminated` | D1, H4 | Lagged 1M `CARRY_3M_DIFF` direction filter on Donchian-20 × {`channel_exit`, `fixed_2p5r`}. | 2 |
| `SESSION_BO` | **REOPENED** | `clean` | H1, M15 | {`london_open` (Asian 00–07 UTC range), `ny_open` (London 07–13 UTC range)} × {`time_stop` (session end), `fixed_2p5r`}. | 4 |
| `VOL_SQUEEZE` | **REOPENED** | `clean` | D1, H4, H1, M15 | Causal ATR/close <= 25th pct (60-bar) + 10-bar breakout × {`atr_trail`, `fixed_2p5r`}. | 2 |
| `MA_CROSS` | **REOPENED** | `clean` | D1, H4, H1, M15 | D1/H4/H1: `(10,30), (20,60)` × {`atr_trail`, `fixed_2p5r`} (4). M15: `(10,30)` × {`atr_trail`, `fixed_2p5r`} (2). | 4 (D1/H4/H1), 2 (M15) |
| `ROC_TREND` | **REOPENED** | `clean` | D1, H4, H1 | `roc=20, sma=100` × {`atr_trail`, `fixed_2p5r`}. | 2 |

**Total configs per instrument × profile:**
- `D1`: 28 | `H4`: 28 | `H1`: 29 | `M15`: 14 → **99 configs** per instrument × profile.
- Across 8 crosses × 2 profiles: **1,584** strategy-config walk-forward evaluations (every IS & OOS fold logged to `trials_ledger.jsonl`).

---

## 4. Walk-Forward, Benchmarks, Regime Labels, DSR & Holdout Protocol

- **Walk-Forward Windows (strictly <= 2024-12-31):**
  - `D1` & `H4`: Dev `2009-01-01` → `2024-12-31`. Rolling 4-year IS / 2-year OOS / 2-year step → **6 non-overlapping OOS folds** (`2013–2014`, `2015–2016`, `2017–2018`, `2019–2020`, `2021–2022`, `2023–2024`; 12 years OOS). Causal warmup: 300 bars (D1), 350 bars (H4).
  - `H1`: Dev `2013-01-01` → `2024-12-31`. Rolling 3-year IS / 2-year OOS / 2-year step → **4 non-overlapping OOS folds** (`2017–2018`, `2019–2020`, `2021–2022`, `2023–2024`; 8 years OOS). Causal warmup: 400 bars.
  - `M15`: Dev `2018-01-01` → `2024-12-31`. Rolling 2-year IS / 1-year OOS / 1-year step → **4 non-overlapping OOS folds** (`2021`, `2022`, `2023`, `2024`; 4 years OOS). Causal warmup: 400 bars.
  - **Per-fold selection:** Within each strategy family, choose the single best config on IS (highest Sharpe subject to >= 5 IS trades); evaluate that chosen config on the fold's OOS window; stitch OOS fold returns to compute stitched OOS Sharpe, Return, MaxDD, Rolling 5d/20d DD, and Trade Count. Also log every fixed-config OOS performance for parameter-sensitivity checks.
- **Benchmarks:** `T03HistoricalMeanStrategy`, `T01TSMOMStrategy` (default), `BuyAndHoldStrategy` (unstopped), and `FlatCashStrategy` (SR=0.0) evaluated on identical OOS and holdout windows.
- **Causal Regime Breakdown:**
  - Trend vs Range: causal Wilder `ADX(14) >= 25` (`trend`) vs `< 25` (`range`).
  - High vs Low Volatility: causal `ATR(14)/close` >= causal trailing 252-bar median (`high_vol`) vs `< median` (`low_vol`).
  - Computes OOS annualized Sharpe, mean return, and bar share across all 4 quadrants.
- **Multiple-Testing Control (DSR):** `apexbt.deflated_sharpe_ratio` computed using the **full trial count `N`** across our entire `trials_ledger.jsonl`.
- **Locked Holdout (`2025-01-01` → `2026-11-12`):**
  - Strictly untouched during development and nomination.
  - Nominate at most **2 configs per instrument × profile × horizon** (only positive-OOS candidates; if none beat flat cash, nominate 0 and issue `NO TRADE`).
  - Evaluate ONCE on holdout with causal pre-2025 warmup; report 1.0x/1.5x/2.0x/2.5x cost stress and label holdout `partially_contaminated` (Gate 3 families) or `clean` (`REOPENED` families).

---

## 5. Verdict Criteria (Per Instrument × Profile × Horizon)

- **`ADMIT-CANDIDATE`**: Stitched OOS Sharpe >= 0.35, OOS trades >= 30, beats Flat & Buy-and-Hold & T03, remains positive at 2.0x spread stress (and non-catastrophic at 2.5x), parameter neighbors positive, DSR >= 0.50 (or strong OOS + positive holdout confirmation without structural collapse).
- **`WATCHLIST`**: Positive stitched OOS Sharpe >= 0.15 with >= 20 OOS trades, beats Flat, but fails DSR significance, degrades at 2.0x–2.5x spread stress, or shows weak/mixed holdout.
- **`NO TRADE`**: Negative/flat OOS Sharpe, fewer than 20 OOS trades (including Standard-account min-lot blocks), collapses under 1.5x–2.0x cost stress, or fails to beat benchmarks.

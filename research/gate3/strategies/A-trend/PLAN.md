# Project APEX — Gate 3 Specialist A (Trend & Breakout) Experiment Plan

**Specialist:** A (Trend & Breakout)  
**Folder:** `research/gate3/strategies/A-trend/`  
**Date:** 2026-12-25 (written BEFORE running any candidate backtests)  
**Status:** Pre-declared, strictly causal, free data only.

---

## 1. Scope & Candidates

1. **T02 — Multi-Horizon Trend Blend** (Hurst–Ooi–Pedersen 2017 style):
   - Equal-weight average of the signs of 1-month, 3-month, and 12-month returns on swing horizons (D1, H4), plus an intraday-horizon analogue on H1 (1d/3d/10d and 2d/6d/20d scaled lookbacks).
   - Tested on the full feasible universe per broker profile (20 symbols on Exness Standard Cent; 21 symbols on Exness Standard), AND standalone per-instrument to measure single-instrument contribution.
   - Must beat `T03_HISTORICAL_MEAN`, `T01_TSMOM`, and `BUY_AND_HOLD` net of costs and swaps.
2. **T01 — Single-Lookback TSMOM Baseline** (harness `T01TSMOMStrategy`):
   - Run on identical universes, horizons, cost/swap configs, and walk-forward folds as T02.
3. **T09 — BTC Donchian Channel Ensemble** (Zarattini–Pagani–Barbon style):
   - 4-channel Donchian breakout ensemble on `BTCUSD` across D1, H4, and H1.
   - Tested on both Exness Standard Cent (`BTCUSDc`, contract size 0.01 BTC) and Exness Standard (`BTCUSDm`, contract size 1.0 BTC), reporting exact `MIN_LOT_EXCEEDS_BUDGET` skip rates.
4. **DR-04 — Volatility-Scaling Overlay Question (P01/P02/M08)**:
   - Run nominated T02 (and T01) configurations with `VolOverlayConfig(enabled=False)` vs `VolOverlayConfig(enabled=True)` (EWMA halflife=20 bars, target annual vol 10% and 15% sensitivity) on both profiles.
   - Report Sharpe, Sortino, max DD, 95% CVaR, skewness, trade count, and min-lot skip rates.

---

## 2. Fixed Owner Constraints & Cost/Swap Assumptions

- **Broker profiles:** `exness-standard.json` ($500 USD) and `exness-standard-cent.json` ($500 USD = 50,000 USC), loaded with `ResearchOverrides(volume_step_fallback=0.01)`.
- **Risk limits (never loosened):**
  - `initial_equity_usd = 500.0`
  - `risk_per_trade_pct = 0.01` (1% fixed-fractional ATR sizing rounded down to lot step)
  - `min_reward_to_risk = 2.5` (when targets are used)
  - `max_concurrent_positions = 4`
  - `max_aggregate_open_risk_pct = 0.02` (2% aggregate open risk cap)
  - `daily_dd_halt_pct = 0.025` (2.5% equity-based daily DD halt)
  - `include_costs_in_risk_budget = True`, `enforce_stops_level = True`
- **Spreads & Slippage:**
  - Merge HistData tick-derived spread sidecars (`research/gate3/data/parquet/spreads/`) onto OHLC bars for the 6 majors (`AUDUSD, EURUSD, GBPUSD, USDCAD, USDCHF, USDJPY`) where available (2015–2026); fall back to `CostConfig.default_spread_price_units` (Gate 2 Specialist E table) elsewhere.
  - Slippage: harness default `default_slippage_spread_frac = 0.15` per side.
  - Spread stress multipliers: `1.0x`, `1.5x`, `2.0x`.
- **Swaps / Financing:**
  - Public Exness profiles have `SYMBOL_SWAP_LONG/SHORT = null`. To avoid zero-financing bias on swing holds, we apply a conservative symmetric financing drag via `SwapRateConfig(mode="rate_diff", base_rate_annual=0.0, quote_rate_annual=0.0, broker_markup_annual=0.015)` (1.5% p.a. on notional, triple swap on Wednesday) for all FX, metals, and energies, and `broker_markup_annual=0.05` (5.0% p.a., triple swap Friday) for `BTCUSD`. We also report a 0-swap sensitivity check for BTCUSD (as Exness offers swap-free crypto on eligible retail tiers).

---

## 3. Data Splits & Walk-Forward Design

- **LOCKED HOLDOUT:** `2025-01-01T00:00:00Z` → end of data (`2026-11-12` FX/commodities, `2026-12-24` BTCUSD). Never inspected during development; evaluated **strictly ONCE** per final nominated config (max 3 per candidate).
- **Walk-Forward Mode:** **Rolling** (adapts to multi-year regime shifts without over-weighting early 2011–2014 data). To prevent dead warmup bars inside OOS folds (see `HARNESS_ISSUES.md`), each OOS fold receives causal pre-OOS warmup bars with signal emission gated until `oos_start`.
- **Windows:**
  - **Multi-asset D1** (dev `2011-01-01` → `2024-12-31`, 14y): `is_bars = 756` (3y), `oos_bars = 252` (1y), `step_bars = 252`, warmup = 260 bars → **11 annual OOS folds** (2014–2024).
  - **Multi-asset H4** (dev `2015-01-01` → `2024-12-31`, 10y): `is_bars = 4680` (3y), `oos_bars = 1560` (1y), `step_bars = 1560`, warmup = 1550 bars → **7 annual OOS folds** (2018–2024).
  - **Multi-asset H1** (dev `2018-01-01` → `2024-12-31`, 7y): `is_bars = 12480` (2y), `oos_bars = 6240` (1y), `step_bars = 6240`, warmup = 500 bars → **5 annual OOS folds** (2020–2024).
  - **BTCUSD T09 D1** (dev `2017-08-17` → `2024-12-31`, 7.37y): `is_bars = 730` (2y), `oos_bars = 365` (1y), `step_bars = 365`, warmup = 130 bars → **5 annual OOS folds**.
  - **BTCUSD T09 H4** (dev `2017-08-17` → `2024-12-31`): `is_bars = 4380` (2y), `oos_bars = 2190` (1y), `step_bars = 2190`, warmup = 350 bars → **5 annual OOS folds**.
  - **BTCUSD T09 H1** (dev `2017-08-17` → `2024-12-31`): `is_bars = 17520` (2y), `oos_bars = 8760` (1y), `step_bars = 8760`, warmup = 400 bars → **5 annual OOS folds**.

---

## 4. Pre-Declared Parameter Grids (Small, Bounded)

### T02 Multi-Horizon Trend Blend
- **D1** (8 configs):
  - `lookbacks = (21, 63, 252)` (fixed per HOP 2017: 1m/3m/12m)
  - `rebalance_every_bars ∈ [5, 21]` (weekly vs monthly)
  - `stop_atr_mult ∈ [1.5, 2.5]`
  - `slot_strength ∈ [0.5, 1.0]` (0.5 = up to 4 diversified positions @ 0.5% risk; 1.0 = up to 2 positions @ 1.0% risk)
- **H4** (8 configs):
  - `lookbacks = (126, 378, 1512)` (1m/3m/12m at 6 H4 bars/day)
  - `rebalance_every_bars ∈ [30, 126]`
  - `stop_atr_mult ∈ [1.5, 2.5]`
  - `slot_strength ∈ [0.5, 1.0]`
- **H1 intraday analogue** (8 configs):
  - `lookbacks ∈ [(24, 72, 240), (48, 144, 480)]` (1d/3d/10d vs 2d/6d/20d)
  - `rebalance_every_bars = 24` (daily rebalance)
  - `stop_atr_mult ∈ [1.5, 2.5]`
  - `slot_strength ∈ [0.5, 1.0]`

### T01 Single-Lookback TSMOM Baseline
- **D1** (2 configs): `lookback_bars = 252`, `rebalance_every_bars = 21`, `stop_atr_mult ∈ [1.5, 2.5]`
- **H4** (2 configs): `lookback_bars = 1512`, `rebalance_every_bars = 126`, `stop_atr_mult ∈ [1.5, 2.5]`
- **H1** (2 configs): `lookback_bars = 240`, `rebalance_every_bars = 24`, `stop_atr_mult ∈ [1.5, 2.5]`

### T09 BTC Donchian Ensemble
- **D1** (8 configs):
  - `channels ∈ [(10, 20, 40, 80), (20, 40, 80, 120)]`
  - `stop_atr_mult ∈ [2.0, 3.0]`
  - `mode ∈ ["long_short", "long_only"]`
- **H4** (8 configs):
  - `channels ∈ [(20, 40, 80, 160), (40, 80, 160, 320)]`
  - `stop_atr_mult ∈ [2.0, 3.0]`
  - `mode ∈ ["long_short", "long_only"]`
- **H1** (8 configs):
  - `channels ∈ [(24, 48, 96, 192), (48, 96, 192, 384)]`
  - `stop_atr_mult ∈ [2.0, 3.0]`
  - `mode ∈ ["long_short", "long_only"]`

---

## 5. Statistical Validation & Verdict Criteria

- Every configuration run is logged to `trials_A.jsonl` (`apexbt.TrialsLedger`) so `n_trials` accurately feeds **Deflated Sharpe Ratio (DSR)**.
- Benchmarks run on identical OOS windows and holdout: `T03_HISTORICAL_MEAN`, `T01_TSMOM`, `BUY_AND_HOLD`, `FLAT_CASH`.
- Report White's Reality Check & Hansen's SPA p-values vs benchmark, DSR, Monte Carlo trade-resampling DD p95, stationary bootstrap Sharpe 95% CI, cost sensitivity (1.0x/1.5x/2.0x), parameter sensitivity, skipped trades by reason code, and one-shot locked holdout.
- Verdict: **PASS**, **MARGINAL**, or **FAIL** per candidate strictly per `BRIEF.md` item 7.

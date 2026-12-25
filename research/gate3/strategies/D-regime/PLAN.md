# Project APEX — Gate 3 Specialist D (Regime Filters) Research Plan

**Task:** APEX-G3-D  
**Folder:** `research/gate3/strategies/D-regime/`  
**Status:** Pre-declared BEFORE running any backtests.

## 1. Objective & Decision Rules
Evaluate three regime-filtering overlays on identical universes, broker profiles, and horizons:
- **Q07 (Simple Trend/Volatility Regime Filter — Baseline):** Causal Wilder ADX(14) + trailing realized-volatility percentile (20-bar log-return std ranked over trailing window).
- **Q01 (Gaussian HMM — Challenger vs Q07):** 2- and 3-state diagonal-covariance Gaussian HMM on standardized `[ret_t, log_rv_t]`, fitted strictly in-sample via Baum-Welch EM (deterministic seed, multiple restarts, states canonically ordered by realized volatility). Out-of-sample inference uses **strictly causal forward-algorithm filtered probabilities** `P(S_t = k | y_{1:t})` (never smoothed/Viterbi).
- **Q02 (Statistical Jump Model — Challenger vs Q07):** Nystrup et al.-style 2- and 3-state jump model minimizing `sum_t ||x_t - mu_{s_t}||^2 + lambda * sum_t 1(s_t != s_{t-1})` on standardized `[ret_t, abs_ret_t, log_rv_t, er_t]`, fitted strictly in-sample via coordinate descent + DP. Out-of-sample inference uses **strictly causal online DP filtering**: `C_t(k) = ||x_t - mu_k||^2 + min_j(C_{t-1}(j) + lambda * 1(j != k))`, `s_t = argmin_k C_t(k)`.

**Complexity Hurdle:** Q01 and Q02 must beat **both** the unfiltered base strategy **and** Q07 net of costs/swaps out-of-sample to justify their complexity.

## 2. Base Strategies (Fixed, Unmodified Across Filters)
1. **Trend Base (`T01_TSMOM`):** Harness `T01TSMOMStrategy` with `stop_atr_mult=1.0` (matching `RiskConfig.default_stop_atr_mult=1.0`), `target_rr=None`:
   - **D1 (swing):** `lookback_bars=60`, `rebalance_every_bars=5`
   - **H4 (swing):** `lookback_bars=120`, `rebalance_every_bars=6`
   - **H1 (intraday):** `lookback_bars=120`, `rebalance_every_bars=4`
2. **Reversion Base (`BB_REV`):** Minimal causal Bollinger z-score mean reversion on FX:
   - `z_t = (close_t - SMA_20) / STD_20`
   - Entry: `z_t < -2.0` -> Long (+1); `z_t > +2.0` -> Short (-1)
   - Exit: `|z_t| < 0.5` -> Flat (0)
   - Stop: `stop_atr_mult=1.0`, `target_rr=None`

**Filter Semantics (Identical Across Q07, Q01, Q02):**
- When symbol `sym` is in a favourable regime at bar `t`, pass through the base strategy's signal.
- When symbol `sym` is in an unfavourable regime at bar `t`, emit `Signal(symbol=sym, direction=0, strength=0.0)` (stay flat / exit open position via `close_on_flat_signal=True`).
- Every regime transition `active <-> blocked` is counted to report **regime-switch frequency** (switches per 100 bars and annualized) alongside strategy **turnover**.

## 3. Universes, Profiles, Horizons & Splits
- **Broker Profiles (side by side):**
  1. `exness-standard` ($500 USD, `ResearchOverrides(volume_step_fallback=0.01)`)
  2. `exness-standard-cent` ($500 USD = 50,000 USC, `ResearchOverrides(volume_step_fallback=0.01)`)
- **Risk Limits (Fixed, Never Loosened):** 1% risk/trade fixed-fractional ATR sizing rounded down, skip below min lot, min 1:2.5 R:R where targets used, max 4 concurrent positions, 2% aggregate open risk, 2.5% daily DD halt.
- **Trend Universe (8 symbols, identical across Base/Q07/Q01/Q02):**
  `EURUSD, GBPUSD, USDJPY, EURGBP, AUDCAD, NZDJPY, XAUUSD, BRENT`
- **Reversion Universe (6 FX symbols, identical across Base/Q07/Q01/Q02):**
  `EURUSD, GBPUSD, USDJPY, EURGBP, AUDCAD, NZDJPY`
- **Development vs Locked Holdout:**
  - **Development:** D1 & H4: `2011-01-01` to `2024-12-31`; H1: `2018-01-01` to `2024-12-31`.
  - **Locked Holdout:** `2025-01-01` to data end (`2026-11-12/13`). Untouched during development; evaluated **strictly once** per nominated final configuration (1 per candidate × base × horizon × profile).

## 4. Walk-Forward Design (Rolling, Strictly Causal)
- **Justification for Rolling:** FX and commodity volatility/trend regimes shift across macro cycles (2011–2014 Euro crisis, 2015–2019 low-vol QE, 2020–2024 inflation/rate hikes). Rolling 1–2y IS windows let HMM/Jump centroids and vol percentiles adapt to current regime structure.
- **Warm-up Handling:** Each OOS fold receives a causal warm-up prefix from the tail of its preceding IS window (strictly `<= oos_start`) with trading disabled during warm-up (`trade_start_ts = oos_t0`), so indicators (60–120 bar lookbacks, ADX, vol percentile, HMM forward filter, Jump online DP) are fully initialized on bar 1 of OOS without look-ahead.
- **Windows:**
  - **D1:** `is_bars=504` (~2y), `oos_bars=252` (~1y), `step_bars=252`, `warmup_bars=150`, `bars_per_year=252`
  - **H4:** `is_bars=3024` (~2y), `oos_bars=1512` (~1y), `step_bars=1512`, `warmup_bars=250`, `bars_per_year=1512`
  - **H1:** `is_bars=6048` (~1y), `oos_bars=3024` (~6m), `step_bars=3024`, `warmup_bars=250`, `bars_per_year=6048`
- **IS Selection Metric:** Sharpe ratio (with tie-break / minimum trade count guard: if `total_trades < 5` in IS, penalize score so degenerate 0-trade configs are not selected over active ones; logged transparently).

## 5. Pre-Declared Parameter Grids (Small & Fair Across Candidates)

### Q07 — Simple Trend/Vol Filter (6 configs per base)
- **For Trend Base (`T01`):** allow when `ADX(14) >= adx_min` AND `rv_pct <= vol_cap`:
  - `adx_min`: `[15.0, 20.0, 25.0]`
  - `vol_cap`: `[0.85, 1.00]` (1.00 = no vol cap; 0.85 = exclude top-15% extreme vol spikes)
- **For Reversion Base (`BB_REV`):** allow when `ADX(14) <= adx_max` AND `rv_pct <= vol_cap`:
  - `adx_max`: `[20.0, 25.0, 30.0]`
  - `vol_cap`: `[0.65, 0.80]`

### Q01 — Filtered Gaussian HMM (6 configs per base)
- `n_states`: `[2, 3]`
- `prob_thresh`: `[0.50, 0.65]` (for `K=2`: 2 rules × 2 thresholds = 4; for `K=3`: 1 primary rule × 2 thresholds = 2 -> 6 configs total):
  - **For Trend Base (`T01`):**
    - `(K=2, rule="avoid_high_vol", prob_thresh in [0.50, 0.65])` -> allow when `P(S=0) >= prob_thresh`
    - `(K=2, rule="allow_high_vol", prob_thresh in [0.50, 0.65])` -> allow when `P(S=1) >= prob_thresh`
    - `(K=3, rule="avoid_extreme_vol", prob_thresh in [0.50, 0.65])` -> allow when `P(S=2) < (1 - prob_thresh)` (i.e. `P(S in {0,1}) >= prob_thresh`)
  - **For Reversion Base (`BB_REV`):**
    - `(K=2, rule="calm_only", prob_thresh in [0.50, 0.65, 0.75])` -> allow when `P(S=0) >= prob_thresh`
    - `(K=3, rule="calm_only", prob_thresh in [0.50, 0.65])` -> allow when `P(S=0) >= prob_thresh`
    - `(K=3, rule="avoid_extreme_vol", prob_thresh=0.65)` -> allow when `P(S in {0,1}) >= 0.65`

### Q02 — Online Statistical Jump Model (6 configs per base)
- `n_states`: `[2, 3]`, `jump_penalty`: `[10.0, 30.0]`
  - **For Trend Base (`T01`):**
    - `(K=2, rule="avoid_high_vol", lambda in [10.0, 30.0])` -> allow when `s_t == 0`
    - `(K=2, rule="allow_high_vol", lambda in [10.0, 30.0])` -> allow when `s_t == 1`
    - `(K=3, rule="avoid_extreme_vol", lambda in [10.0, 30.0])` -> allow when `s_t in {0, 1}`
  - **For Reversion Base (`BB_REV`):**
    - `(K=2, rule="calm_only", lambda in [5.0, 15.0, 30.0])` -> allow when `s_t == 0`
    - `(K=3, rule="calm_only", lambda in [10.0, 30.0])` -> allow when `s_t == 0`
    - `(K=3, rule="avoid_extreme_vol", lambda=20.0)` -> allow when `s_t in {0, 1}`

## 6. Costs, Swaps & Statistical Validation
- **Spreads:** Real bid/ask sidecar spreads where available in Parquet; harness default spreads otherwise. Stress tested at `1.0x, 1.5x, 2.0x`.
- **Swaps:** Harness default `SwapRateConfig` (zero fixed points when live MT5 swap tables are unavailable, documented explicitly as a limitation since neither trend nor reversion is a carry strategy and live Exness swaps require MT5 connection).
- **Benchmarks:** Unfiltered Base (`T01` or `BB_REV`), `Q07` (for `Q01`/`Q02`), `T03HistoricalMeanStrategy`, `BuyAndHoldStrategy`, `FlatCashStrategy`.
- **Statistical Tests:**
  - `TrialsLedger` logging every IS, OOS, sensitivity, and holdout trial.
  - `deflated_sharpe_ratio` (DSR) over total trials count.
  - `whites_reality_check` and `hansens_spa_test` (stationary bootstrap, 1000 resamples) vs Base, vs Q07, and vs T03/Flat.
  - `monte_carlo_trade_resampling` (DD p95) and `bootstrap_sharpe_ci` (95% CI).
  - Causality verification via `verify_no_lookahead` on every candidate (`Base`, `Q07`, `Q01`, `Q02`) before running experiments.

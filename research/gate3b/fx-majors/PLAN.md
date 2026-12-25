# Project APEX — Gate 3B Instrument Discovery Plan: FX Majors

- **Task**: `APEX-G3B-FXMAJ`
- **Folder**: `research/gate3b/fx-majors/`
- **Status**: Pre-registered BEFORE any backtest execution.
- **Instruments (7 FX Majors)**: `EURUSD`, `GBPUSD`, `USDJPY`, `USDCHF`, `AUDUSD`, `NZDUSD`, `USDCAD`. All 7 are offered on both Exness broker profiles.
- **Broker Profiles (Side by Side)**:
  - `exness-standard`: $500 USD equity, 100,000-unit contract, min lot 0.01, lot step 0.01 (via `ResearchOverrides(volume_step_fallback=0.01)`).
  - `exness-standard-cent`: 50,000 USC ($500 USD) equity, 1,000-unit contract, min lot 0.01, lot step 0.01 (via `ResearchOverrides(volume_step_fallback=0.01)`).
- **Owner Risk Limits (Fixed, Never Loosened)**:
  - 1.0% risk per trade ($5.00 on $500), rounded down to lot step, skipped if below min lot or if min lot exceeds risk budget.
  - Minimum 1:2.5 reward-to-risk ratio whenever a take-profit target is used.
  - Max 4 concurrent positions, 2.0% aggregate open risk cap, 2.5% daily equity drawdown halt (reset 22:00 UTC).
  - Additional diagnostic required by Gate 3 findings: **rolling 5-day and 20-day drawdowns** reported on every run.

---

## 1. Data, Spread Sidecars, Swaps, and Splits

- **Price data**: Canonical HistData.com bid OHLC Parquet series (`research/gate3/ (data not in repo; APEX_DATA_ROOT) data/parquet/histdata/{SYM}/{SYM}_{TF}.parquet`), UTC bar open timestamps, verified clean (0 duplicates, 0 NaNs, 0 envelope violations).
- **Spread sidecars (2015+)**: Tick-derived spread Parquet sidecars exist for all 7 majors on `M15`, `H1`, and `D1` from 2015-01-01 to 2026-11-13.
  - For `M15`, `H1`, `D1`: left-join `spread_mean` on `ts`.
  - For `H4`: resample `H1` sidecar `spread_mean` to 4-hour UTC buckets and left-join on `ts`.
  - **Conservative retail spread floor**: Tick sidecars reflect ECN-like medians (e.g., 0.3 pips on EURUSD), which are tighter than Exness Standard/Cent retail spreads. To avoid flattering retail strategies while still capturing real rollover, Asian-session, and news spread spikes from the sidecars, bar spread is set to `max(sidecar_spread_mean, retail_floor)`, where `retail_floor` is `CostConfig.default_spread_price_units[sym]` (EURUSD 1.0 pip, GBPUSD/USDJPY/AUDUSD 1.2 pips, USDCHF/USDCAD 1.5 pips, NZDUSD 1.8 pips). Pre-2015 D1 bars use `retail_floor`.
  - Slippage: 15% of spread per side (`default_slippage_spread_frac=0.15`).
  - Cost stress multipliers: `1.0x`, `1.5x`, `2.0x`.
- **Swaps**: `SwapRateConfig(mode="rate_diff", broker_markup_annual=0.015)` using causal 2015–2024 development-period mean base/quote 3M interbank rates from `CARRY_3M_DIFF.parquet`, triple swap on Wednesday at 22:00 UTC. Intraday strategies that close before 21:00 UTC incur zero swap.
- **Horizons & Walk-Forward Splits (Development ends 2024-12-31; Holdout locked 2025-01-01 → 2026-11-13)**:
  - **Swing — `D1`**: Dev `2009-01-01 → 2024-12-31` (~4,159 bars). Rolling walk-forward: IS = 1,008 bars (~4y), OOS = 252 bars (~1y), step = 252 bars, warmup = 260 bars (~12 OOS folds covering 2013–2024).
  - **Swing — `H4`**: Dev `2015-01-01 → 2024-12-31` (~16,000 bars). Rolling walk-forward: IS = 3,120 bars (~2y), OOS = 1,560 bars (~1y), step = 1,560 bars, warmup = 260 bars (~8 OOS folds covering 2017–2024).
  - **Intraday — `H1`**: Dev `2015-01-01 → 2024-12-31` (~61,400 bars). Rolling walk-forward: IS = 12,000 bars (~2y), OOS = 6,000 bars (~1y), step = 6,000 bars, warmup = 260 bars (~8 OOS folds covering 2017–2024).
  - **Intraday — `M15`**: Dev `2019-01-01 → 2024-12-31` (~147,000 bars, 6 full years with tick spread sidecars). Rolling walk-forward: IS = 48,000 bars (~2y), OOS = 24,000 bars (~1y), step = 24,000 bars, warmup = 300 bars (~4 OOS folds covering 2021–2024).
- **Locked Holdout (`2025-01-01 → 2026-11-13`)**:
  - Evaluated **strictly ONCE** per nominated candidate (max 2 per instrument × profile × horizon), with pre-2025 warmup bars prepended and metrics computed strictly on bars `>= 2025-01-01`.
  - Contamination labels: Gate 3 families (`T01`, `T02`, `T09`, `R09`, `BB`, `CARRY_TILT`) are labeled **`partially contaminated`**; REOPENED families (`ORB_LONDON`, `ORB_NY`, `ORB_ASIAN`, `VOL_SQUEEZE`, `MA_CROSS`, `ROC_TREND`) are labeled **`clean`**.

---

## 2. Pre-Declared Strategy Library & Small Grids

Every strategy is strictly causal (computed on bar `t` close, executed on bar `t+1` open) and attaches a protective stop-loss on every entry so owner risk sizing is strictly enforced.

### A. Gate 3 Families (Holdout = `partially contaminated`)
1. **`T01_TSMOM`** (Single-lookback TSMOM):
   - D1/H4/H1: `lookback` ∈ {60, 120, 252} (D1), {60, 120} (H4/H1); `rebalance` = 20 (D1), 30 (H4), 48 (H1); `exit` ∈ {`atr_trail`, `fixed_2.5R`}.
2. **`T02_MULTI_TREND`** (Multi-horizon trend blend: 1m/3m/12m signs):
   - D1: `(21, 63, 252)`, H4: `(30, 90, 240)`, H1: `(24, 72, 240)`; `exit` ∈ {`atr_trail`, `fixed_2.5R`}.
3. **`T09_DONCHIAN`** (Donchian breakout, now tested on all 7 FX majors):
   - D1/H4/H1: `entry_n` ∈ {20, 55}; M15: `entry_n` ∈ {20, 40}; `exit` ∈ {`channel_exit`, `atr_trail`, `fixed_2.5R`}.
4. **`R09_ZSCORE`** (Z-score / Bollinger mean reversion):
   - D1/H4/H1/M15: `window` = 20, `z_entry` ∈ {2.0, 2.5}; `exit` ∈ {`fixed_2.5R`, `time_stop`}.
5. **`CARRY_TILT`** (FX carry tilt filter on T09 Donchian using causal `CARRY_3M_DIFF`):
   - D1/H4: `entry_n` = 20, only take breakouts aligned with lagged monthly rate differential; `exit` ∈ {`atr_trail`, `fixed_2.5R`}.

### B. REOPENED Hypotheses (Flagged `[REOPENED]`, Holdout = `clean`)
6. **`ORB_LONDON` [REOPENED]** (London Open / Opening-Range Breakout — **M15 & H1**):
   - Range window ∈ {`06:00-07:00 UTC`, `07:00-08:00 UTC`}, breakout entry during `08:00-12:00 UTC` (max 1 trade/day/pair), stop = max(range width, 1.0×ATR14); `exit` ∈ {`fixed_2.5R`, `time_stop_17utc`, `atr_trail`}.
7. **`ORB_NY` [REOPENED]** (New York Open Breakout — **M15 & H1**):
   - Range window ∈ {`12:00-13:00 UTC`, `13:00-14:00 UTC`}, breakout entry during `14:00-17:00 UTC` (max 1 trade/day/pair); `exit` ∈ {`fixed_2.5R`, `time_stop_20utc`, `atr_trail`}.
8. **`ORB_ASIAN` [REOPENED]** (Asian Session Range Breakout at London Open — **M15 & H1**):
   - Asian range `00:00-06:00 UTC`, breakout entry during `07:00-11:00 UTC` (max 1 trade/day/pair); `exit` ∈ {`fixed_2.5R`, `time_stop_17utc`, `atr_trail`}.
9. **`VOL_SQUEEZE` [REOPENED]** (Volatility Squeeze / NR7 / BB-Keltner ATR-expansion breakout — **M15, H1, H4, D1**):
   - Trigger ∈ {`bb_squeeze` (BB20 width ≤ 20th percentile of last 100 bars + close breaks 20-bar Donchian + ATR14 expanding), `nr7_breakout` (narrowest range of last 7 bars + breakout of NR7 high/low)}; `exit` ∈ {`fixed_2.5R`, `atr_trail`, `channel_exit`}.
10. **`MA_CROSS` [REOPENED]** (EMA Crossover — **H1, H4, D1**):
    - `(fast, slow)` ∈ {`(10, 30)`, `(20, 50)`}; `exit` ∈ {`signal_cross`, `atr_trail`, `fixed_2.5R`}.
11. **`ROC_TREND` [REOPENED]** (Rate-of-change momentum with EMA200 trend filter — **H1, H4, D1**):
    - `roc_n` ∈ {10, 20}, `trend_ma` = 200; `exit` ∈ {`fixed_2.5R`, `atr_trail`, `time_stop`}.

### C. Benchmarks (Per Instrument × Profile × Horizon)
- `T03HistoricalMeanStrategy`, `T01TSMOMStrategy` (default), `BuyAndHoldStrategy` (unstopped), `FlatCashStrategy`.

---

## 3. Evaluation, Causal Regimes, DSR, and Verdict Criteria

- **Trials Ledger**: Every single development, walk-forward, sensitivity, and holdout backtest is recorded to `trials_ledger.jsonl`.
- **Deflated Sharpe Ratio (DSR)**: Computed using the **full trial count** across the entire FX majors study (`apexbt.validation.deflated_sharpe_ratio`).
- **Causal Regime Breakdown**: Every OOS bar is tagged strictly causally using data `<= t`:
  - Trend vs Range: `|close[t] - EMA50[t]| / ATR14[t] > 1.5` → `TREND`, else `RANGE`.
  - High Vol vs Low Vol: `ATR14[t] > rolling_median(ATR14, 100)[t]` → `HIGH_VOL`, else `LOW_VOL`.
  - Reports OOS annualized Sharpe, mean return, and trade count across all 4 quadrants.
- **Verdict Criteria (Per Instrument × Profile × Horizon)**:
  - **`ADMIT-CANDIDATE`** (enters registry as `OUT-OF-SAMPLE VALIDATED` pending audit):
    1. OOS walk-forward net Sharpe ≥ 0.40 and positive total return with ≥ 30 OOS trades (≥ 20 on D1),
    2. Survives 1.5× cost stress with net Sharpe > 0.0 and remains positive at 2.0× or degrades gracefully,
    3. Beats `FlatCash` and `T03` benchmarks out of sample,
    4. DSR ≥ 0.50 (or ≥ 0.30 if `clean` holdout confirms with Sharpe > 0.30 and low DD),
    5. One-shot 2025–2026 holdout is net positive (Sharpe > 0.0, max DD < 20%) and consistent with OOS behavior,
    6. Feasible on the tested broker profile (not blocked > 80% by `MIN_LOT_EXCEEDS_BUDGET`).
  - **`WATCHLIST`**: Positive OOS net Sharpe (≥ 0.20) with plausible economic mechanism, but fails DSR significance, fails 1.5×/2.0× cost stress, has high parameter fragility, or fails/is flat in holdout.
  - **`NO TRADE`**: Negative or near-zero OOS net Sharpe (< 0.20), untradeable due to min-lot skips, or collapses under realistic costs/holdout. Never manufacture a winner.

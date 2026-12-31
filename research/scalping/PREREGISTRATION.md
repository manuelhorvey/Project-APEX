# Pre-Registered Scalping Walk-Forward Edge Test (Exness Pro $54 Account)

- **Status:** Pre-registered before any walk-forward evaluation run
- **Date (UTC):** 2026-12-31
- **Branch:** `research/scalping-walkforward-edge-test`
- **Target Account:** Exness Pro Demo (account `436921728`), reference balance **$54.31**, risk per trade **1.0%** (`≈ $0.5431`), minimum lot **0.01**, lot step **0.01**, mandatory minimum net reward-to-risk **1:2.5**, commission **$0.00/lot** (Exness Pro spread-only).
- **Governance:** Every trial is counted honestly. `NO TRADE` is a valid and expected outcome if no strategy × symbol pair clears every pass criterion. Zero strategy loyalty.

---

## 1. Objective & Hypothesis

Test whether any of the causal scalping detectors implemented in `src/apex/scalping/scanner.py` (`PulseScanner._detect_setups`) exhibits a genuine, cost-adjusted, out-of-sample statistical edge on valid intraday history (post-2021-07), and whether that edge is feasible at minimum lot (`0.01`) on a **$54.31 Exness Pro** account without exceeding the 1% per-trade risk limit.

In addition, quantify the minimum-lot feasibility at **$54.31** of APEX's existing intraday (`M15`, `H1`) and swing (`H4`, `D1`) strategies using historical ATR stop distances.

---

## 2. Strategies Under Test (Actual `src/apex/scalping/scanner.py` Code)

All five causal detectors in `PulseScanner._detect_setups` are tested directly by invoking `PulseScanner` (no re-implementation drift):

1. `SCALP_EMA_PULLBACK` (`SCALP_EMA_PULLBACK_M15`, `SCALP_EMA_PULLBACK_M5`)
2. `SCALP_MOMENTUM_SCALP` (`SCALP_MOMENTUM_SCALP_M15`, `SCALP_MOMENTUM_SCALP_M5`)
3. `SCALP_BREAKOUT_RETEST` (`SCALP_BREAKOUT_RETEST_M15`, `SCALP_BREAKOUT_RETEST_M5`)
4. `SCALP_LIQUIDITY_SWEEP` (`SCALP_LIQUIDITY_SWEEP_M15`, `SCALP_LIQUIDITY_SWEEP_M5`)
5. `SCALP_MEAN_REVERSION_SCALP` (`SCALP_MEAN_REVERSION_SCALP_M15`, `SCALP_MEAN_REVERSION_SCALP_M5`)

---

## 3. Instrument Universe & Valid Intraday Data Sources

Intraday history prior to `2021-07-01` is excluded (known one-bar-per-day artifact). All data are local parquet files; no synthetic or invented data.

### 3.1 M15 Universe (9 Symbols)
| Symbol | Asset Class | Data Source | Valid Window (UTC) | Spread Source | Point Size | Contract Size |
|---|---|---|---|---|---|---|
| `EURUSD` | FX | `exness-data/parquet/EURUSD/EURUSD_M15.parquet` | 2022-12-20 .. 2026-12-24 | Bar-by-bar Exness `spread_points` (med 6.0 pts) | 0.00001 | 100,000 |
| `GBPUSD` | FX | `exness-data/parquet/GBPUSD/GBPUSD_M15.parquet` | 2022-12-20 .. 2026-12-24 | Bar-by-bar Exness `spread_points` (med 7.0 pts) | 0.00001 | 100,000 |
| `USDCHF` | FX | `exness-data/parquet/USDCHF/USDCHF_M15.parquet` | 2022-12-20 .. 2026-12-24 | Bar-by-bar Exness `spread_points` (med 8.0 pts) | 0.00001 | 100,000 |
| `USDJPY` | FX | `exness-data/parquet/USDJPY/USDJPY_M15.parquet` | 2022-12-20 .. 2026-12-24 | Bar-by-bar Exness `spread_points` (med 6.0 pts) | 0.001 | 100,000 |
| `AUDUSD` | FX | `gate3/data/parquet/histdata/AUDUSD/AUDUSD_M15.parquet` | 2022-12-20 .. 2026-11-13 | `gate3/.../spreads/AUDUSD_M15_spread.parquet` (floor 7.0 pts) | 0.00001 | 100,000 |
| `NZDUSD` | FX | `gate3/data/parquet/histdata/NZDUSD/NZDUSD_M15.parquet` | 2022-12-20 .. 2026-11-13 | `gate3/.../spreads/NZDUSD_M15_spread.parquet` (floor 9.0 pts) | 0.00001 | 100,000 |
| `USDCAD` | FX | `gate3/data/parquet/histdata/USDCAD/USDCAD_M15.parquet` | 2022-12-20 .. 2026-11-13 | `gate3/.../spreads/USDCAD_M15_spread.parquet` (floor 8.0 pts) | 0.00001 | 100,000 |
| `XAUUSD` | METAL | `gate3/data/parquet/histdata/XAUUSD/XAUUSD_M15.parquet` | 2022-12-20 .. 2026-11-13 | Exness Pro median 125.0 pts ($0.125/oz, from `exness-data/XAUUSD_H4`) | 0.001 | 100 |
| `BTCUSD` | CRYPTO | `gate3/data/parquet/binance/BTCUSD/BTCUSD_M15.parquet` | 2022-12-20 .. 2026-12-24 | Exness Pro median 1260.0 pts ($12.60/BTC, from `exness-data/BTCUSD_H1`) | 0.01 | 1 |

### 3.2 M5 Universe (8 Symbols — Resampled Causally from Validated Gate 3 M1 Parquet)
`EURUSD`, `GBPUSD`, `USDCHF`, `USDJPY`, `AUDUSD`, `NZDUSD`, `USDCAD`, `XAUUSD` over `2022-12-20 .. 2026-11-13`, resampled strictly right-closed/left-labeled from `gate3/data/parquet/histdata/{SYM}/{SYM}_M1.parquet`, paired with aligned spread schedules (Exness Pro medians as floor).

---

## 4. Parameter Grid & Honest Trial Accounting

All detector entry logic in `PulseScanner._detect_setups` is held fixed to prevent entry over-parameterization. Only exit geometry in `ScalpingScannerConfig` is varied, strictly respecting the charter minimum net R:R `>= 2.5`:

- `stop_atr_multiple`: `[1.0, 1.2, 1.5]` (3 values)
- `target_rr_multiple`: `[2.6, 2.8, 3.2]` (3 values)
- Configurations per `(strategy, symbol, timeframe)`: `3 × 3 = 9`

### Trial Count Ledger
- **M15 trials:** `5 strategies × 9 symbols × 9 configs = 405`
- **M5 trials:** `5 strategies × 8 symbols × 9 configs = 360`
- **Study-local trial count (`N_study`):** `765`
- **Prior APEX historical research trials (`N_prior`):** `42,000` (Gate 3 / earlier systematic research; 0 passed `DSR >= 0.95`)
- **Cumulative APEX trial count (`N_cumulative`):** `42,765`

Both `DSR(N_study = 765)` and `DSR(N_cumulative = 42,765)` are computed and reported for every `(strategy, symbol, timeframe)` pair. Admission to the approved evidence registry requires passing under the honest cumulative count `N_cumulative = 42,765`.

---

## 5. Walk-Forward Protocol (4 Anchored Expanding-Window OOS Folds)

To avoid look-ahead leakage, a **1-day embargo** (`96` M15 bars / `288` M5 bars) separates each in-sample (IS) training window from its out-of-sample (OOS) test fold. Within each fold, the single configuration `(stop_atr_multiple, target_rr_multiple)` maximizing IS net Sharpe (subject to IS trades `>= 15`) is selected and frozen, then evaluated strictly out-of-sample on the following fold:

| Fold | In-Sample (IS) Window (UTC) | Embargo | Out-of-Sample (OOS) Window (UTC) |
|---|---|---|---|
| Fold 1 | `2022-12-20` .. `2023-12-30` | 24h | `2024-01-01` .. `2024-09-30` |
| Fold 2 | `2022-12-20` .. `2024-09-29` | 24h | `2024-10-01` .. `2025-06-30` |
| Fold 3 | `2022-12-20` .. `2025-06-29` | 24h | `2025-07-01` .. `2026-03-31` |
| Fold 4 | `2022-12-20` .. `2026-03-30` | 24h | `2026-04-01` .. end of series (`2026-12-24` or `2026-11-13`) |

All 4 OOS folds are concatenated chronologically to compute aggregate OOS trade count, expectancy, Sharpe, max drawdown, profit factor, and DSR.

---

## 6. Execution & Transaction-Cost Model (WP-10 / `apex.scalping.costs` Parity)

- **Signal & Fill Timing:** Setup detected on closed bar `t` using strictly causal bars `[0..t]`; entry filled at bar `t+1` open (no same-bar fill).
- **Position Exclusivity:** At most one open position per `(strategy, symbol, timeframe)` at a time (no pyramiding).
- **Spread:** Full bid-ask spread paid on round-turn (`ask` on long entry / short exit, `bid` on short entry / long exit), using bar-level Exness `spread_points` or aligned Gate 3 spread data.
- **Commission:** `$0.00/lot` (Exness Pro account).
- **Slippage:** `2.0 points` per side (`4.0 points` round-turn, matching `MarketSnapshot.expected_slippage_points = 2.0` and `compute_cost_adjusted_expectancy`), applied adversely on both entry and exit.
- **Intrabar Stop/Target Ordering:** Worst-case conservative tie-breaking: if both SL and TP are touched within the same bar, **SL is assumed hit first**.
- **Rollover Filter:** Entries during `21:55–22:15 UTC` are blocked (`is_rollover_blackout`), matching `PulseScanner.evaluate_eligibility`.
- **Max Holding Time:** Positions still open after `96` M15 bars (24h) or `288` M5 bars (24h) are closed at market (with spread + slippage) to reflect scalping horizon discipline.
- **Cost Gate:** Setups where `compute_cost_adjusted_expectancy` returns `net_rr < 2.5` or `cost_to_reward_ratio > 0.35` are filtered out, matching live `PulseScanner` and `ExecutionIntelligenceAgent`.

---

## 7. Small-Account Min-Lot Feasibility Filter ($54.31 Exness Pro)

For a **$54.31** Exness Pro account with **1.0%** max risk per trade (`$0.5431`) and minimum lot `0.01`:

- For every candidate trade setup with stop distance `D` (price units) and round-turn cost `C` (price units), the minimum-lot risk in USD is:
  `min_lot_risk_usd = (D + C) × contract_size × 0.01 × quote_to_usd`
- A setup is **feasible** iff `min_lot_risk_usd <= $0.5431`. Risk is **never** rounded up.
- For each `(strategy, symbol, timeframe)`, we report:
  - `min_lot_feasibility_pct`: percentage of OOS setups with `min_lot_risk_usd <= $0.5431`
  - `median_min_lot_risk_usd`: median risk in USD at `0.01` lot
  - `min_balance_required_usd`: `median_min_lot_risk_usd / 0.01` (balance needed so median setup risks `<= 1%`)
- We also evaluate the same feasibility formula on existing APEX intraday (`H1`, `M15`) and swing (`H4`, `D1`) timeframes across the Exness parquet universe using historical `1.2×` and `1.5× ATR(14)` stop distances.

---

## 8. Metrics & Mandatory Pass Criteria

Every criterion below must pass simultaneously for a `(strategy_id, symbol)` pair to be admitted to the versioned evidence registry consumed by `QuantitativeValidationAgent`:

| Criterion | Threshold | Rationale |
|---|---|---|
| OOS Trade Count | `>= 30` across 4 OOS folds | Matches `StrategyEvidence.min_oos_trades = 30` |
| OOS Net Expectancy (R) | `> 0.0` after spread + slippage + commission | Positive risk-normalized edge |
| OOS Net Expectancy ($) | `> 0.0` at $54.31 Pro sizing | Positive dollar edge after costs |
| OOS Profit Factor | `> 1.0` | Matches `StrategyEvidence.is_statistically_valid` |
| Deflated Sharpe Ratio (DSR) | `>= 0.95` at `N_cumulative = 42,765` | Bailey & López de Prado (2014) multiple-testing control |
| Probability of Backtest Overfitting (PBO) | `< 0.50` (CSCV over `S = 8` blocks, `70` splits) | Bailey et al. (2017) CSCV overfitting control |
| Min-Lot Feasibility at $54.31 Pro | `>= 50.0%` of setups feasible at `0.01` lot | Executable without violating 1% risk cap |

Any `(strategy_id, symbol)` pair failing **any** criterion remains **vetoed** (`QUANT_NO_OOS_EVIDENCE` or `QUANT_DSR_BELOW_THRESHOLD` / `QUANT_UNPROVEN_EDGE`). If zero pairs pass, the evidence registry contains **zero approved entries** and the honest verdict is **NO TRADE**.

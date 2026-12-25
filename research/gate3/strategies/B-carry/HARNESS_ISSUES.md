# Harness Issues & Local Workarounds — Specialist B (Carry)

Core harness files in `research/gate3/harness/` were NOT modified.

## Issue 1: `SwapRateConfig(mode="rate_diff")` only supports static interest rates
- **Location**: `apexbt/config.py` (`SwapRateConfig`), `apexbt/costs.py` (`daily_swap_usd`), `apexbt/engine.py` (L127).
- **Description**: `SwapRateConfig` stores a single static `base_rate_annual` and `quote_rate_annual` per symbol for the entire backtest. For multi-decade FX carry backtesting (2008–2026), interest rate differentials changed dramatically (e.g., USDJPY moved from ~+4% in 2007 to ~0% in 2011–2015 to ~+5% in 2023–2024). Using a static differential materially misstates overnight swap P&L and carry economics.
- **Minimal Repro**:
  ```python
  from apexbt.config import SwapRateConfig

  # Only accepts constant floats; no timestamp-indexed lookup exists:
  cfg = SwapRateConfig(
      mode="rate_diff",
      base_rate_annual=0.05,
      quote_rate_annual=0.01,
      broker_markup_annual=0.015,
  )
  ```
- **Local Workaround**: Implemented `TimeVaryingSwapBacktestEngine` in `carry_engine.py` (a local wrapper/subclass around `apexbt.BacktestEngine`) that temporarily updates `CostConfig.swaps` or computes rollover swaps using the exact `apexbt` `rate_diff` formula (`notional_usd * ((signed_rate - abs(markup)) / 365.0) * mult`) with `signed_rate` looked up causally from 1-month lagged `CARRY_3M_DIFF.parquet`. All other engine mechanics (fills, spreads, slippage, ATR sizing, risk caps, 2.5% daily DD halt) are 100% identical to `apexbt.BacktestEngine`.

## Issue 2: `run_walk_forward` hard-codes `BacktestEngine` instantiation
- **Location**: `apexbt/validation.py` (L435).
- **Description**: `run_walk_forward`, `run_cost_sensitivity`, and `run_parameter_sensitivity` instantiate `BacktestEngine` directly rather than accepting an `engine_factory` parameter.
- **Local Workaround**: Implemented `run_walk_forward_tv`, `run_cost_sensitivity_tv`, and `run_parameter_sensitivity_tv` in `carry_engine.py` that mirror `apexbt.validation` identically while accepting an `engine_factory` and logging every run to `apexbt.TrialsLedger`.

## Status after harness fixes

- The three harness issues fixed after Gate 3 (timestamps `3f17189`, walk-forward warmup `5d50dee`, buy-and-hold `b72d5a5`) are separate from the two issues logged here.
- **Issue 1** (static `SwapRateConfig(mode="rate_diff")`) and **Issue 2** (hard-coded `BacktestEngine` in the validation runners) are not fixed; the local workarounds above still apply.

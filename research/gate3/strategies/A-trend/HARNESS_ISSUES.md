# Harness Issues Encountered (Specialist A)

Per `BRIEF.md`, no files inside `research/gate3/harness/` were modified. All workarounds live locally inside `research/gate3/strategies/A-trend/`.

## Issue 1: `apexbt.validation.run_walk_forward` slices OOS windows without pre-OOS warmup bars

- **Location:** `src/apexbt/validation.py`, lines 455–480 (`run_walk_forward`).
- **Behavior:** `oos_data = _slice_data_by_ts(data, oos_t0, oos_t1)` passes only bars in `[oos_t0, oos_t1]` to `engine.run(oos_data, strategy_builder(best_params))`.
- **Impact:** Any strategy with a lookback `L` (e.g., `T01TSMOMStrategy(lookback_bars=252)` or `T02` 12-month blend on D1) has `len(view) <= L` for the first `L` bars of every OOS fold. When `oos_bars <= L` (e.g. default `oos_bars=126` vs `lookback_bars=252`), the strategy emits **zero signals** for the entire OOS fold. Even when `oos_bars = 504`, 50% of the OOS fold is dead cash while warming up. The same issue occurs if holdout data (`2025-01-01` onward) is sliced without pre-2025 warmup history.
- **Minimal Repro:**
  ```python
  from apexbt import (
      load_universe,
      load_profile,
      ResearchOverrides,
      BacktestConfig,
      ValidationConfig,
      T01TSMOMStrategy,
      run_walk_forward,
  )

  data = load_universe(["EURUSD"], "D1")
  prof = load_profile(
      "research/brokers/profiles/exness-standard-cent.json",
      overrides=ResearchOverrides(volume_step_fallback=0.01),
  )
  wf = run_walk_forward(
      data=data,
      profile=prof,
      bt_config=BacktestConfig(timeframe="D1"),
      val_config=ValidationConfig(
          holdout_start_utc="2025-01-01T00:00:00Z",
          is_bars=504,
          oos_bars=126,
          step_bars=126,
      ),
      strategy_builder=lambda p: T01TSMOMStrategy(
          lookback_bars=252, rebalance_every_bars=21
      ),
      param_grid={"lookback_bars": [252]},
  )
  # Every fold's oos_result has 0 trades because len(oos_data) == 126 <= 252!
  assert all(f.oos_result.metrics["trade_count"] == 0 for f in wf.folds)
  ```
- **Local Workaround (`common.py`):**
  We implement `WarmupGatedStrategy(inner, active_from_ts)` and `run_warmup_walk_forward(...)` / `run_warmup_holdout(...)`. For each OOS fold (and the one-shot holdout), we pass `[oos_t0 - warmup_bars, oos_t1]` into `BacktestEngine.run`, while `WarmupGatedStrategy` suppresses all signal emission for `ts < oos_t0`. Because zero trades occur prior to `oos_t0`, equity at `oos_t0` is identically `$500.00`, and indicators are warmed up strictly causally from historical bars `< oos_t0`. We then slice `equity_curve`, `trades`, and `skipped` to `ts >= oos_t0` and recompute metrics with `apexbt.metrics.compute_metrics`. Verified strictly causal via `apexbt.verify_no_lookahead`.

## Issue 2: `apexbt.engine._SymbolArrays` corrupts `datetime64[us, UTC]` timestamps (e.g., `BTCUSD`, spread sidecars)

- **Location:** `src/apexbt/engine.py`, lines 48–50 (`_SymbolArrays.__init__`) and line 76 (`pd.Timestamp(int(ns), tz="UTC")`).
- **Behavior:** `ts_idx.astype("int64")` returns **microseconds** when `df["ts"]` has dtype `datetime64[us, UTC]` (as in `BTCUSD` Parquet files and spread sidecars) versus **nanoseconds** when `df["ts"]` has dtype `datetime64[ns, UTC]` (as in HistData FX/metals). Line 76 then passes those raw integers to `pd.Timestamp(int(ns), tz="UTC")`, which always interprets integers as nanoseconds—corrupting every `BTCUSD` timestamp to `1970-01-01 00:25:...` and breaking multi-symbol timeline alignment and `verify_no_lookahead`.
- **Minimal Repro:**
  ```python
  from apexbt import load_universe

  d = load_universe(["EURUSD", "BTCUSD"], "D1")
  print(d["EURUSD"]["ts"].dtype, d["BTCUSD"]["ts"].dtype)
  # datetime64[ns, UTC]  datetime64[us, UTC]
  # Running BacktestEngine on d puts BTCUSD bars in 1970!
  ```
- **Local Workaround (`common.py`):**
  In `load_data_with_spreads`, we explicitly normalize every DataFrame's `ts` column to `datetime64[ns, UTC]` (`pd.to_datetime(df["ts"], utc=True).astype("datetime64[ns, UTC]")`) immediately after loading.

## Issue 3: `apexbt.benchmarks.BuyAndHoldStrategy` gets stopped out at 1× ATR and never re-enters

- **Location:** `src/apexbt/benchmarks.py` (`BuyAndHoldStrategy`, lines 88–115) interacting with `src/apexbt/risk.py` (`default_stop_atr_mult = 1.0`).
- **Behavior:** `BuyAndHoldStrategy` emits a single `Signal(direction=1, stop_distance=None)` on bar 15 and adds the symbol to `self._entered`. Because `stop_distance=None`, `evaluate_and_size_order` automatically attaches a **1.0× ATR stop-loss**. In volatile assets like `BTCUSD`, the position is stopped out within days and never re-enters, yielding a negative return (`-4.4%` OOS, `-1.0%` holdout) during a period when spot BTC rallied `+800%+`.
- **Local Workaround (`run_supplemental.py`):**
  We report **both** the harness `BuyAndHoldStrategy` (as required by the harness benchmark suite) **and** true unstopped spot Buy-and-Hold (`results/supplemental.json`) so that `T09` is judged honestly against actual BTC Buy-and-Hold.

## Status after harness fixes

- **Issue 1** (walk-forward windows without pre-OOS warmup) is fixed in commit `5d50dee`: `run_walk_forward` now accepts `warmup_bars` and prepends strictly earlier bars to each window. Note that the harness calls the strategy during warmup, whereas the T01/T02 workaround here did not (`call_during_warmup=False`); see `A-trend/RECHECK_FIXED_HARNESS.md`.
- **Issue 2** (`datetime64[us, UTC]` timestamps corrupted to 1970) is fixed in commit `3f17189`: timestamps are normalised to `datetime64[ns, UTC]` at load and at engine entry.
- **Issue 3** (buy-and-hold stopped out at 1x ATR) is fixed in commit `b72d5a5`: `BuyAndHoldStrategy` is now unstopped and still sized from 1x ATR under the risk rules.

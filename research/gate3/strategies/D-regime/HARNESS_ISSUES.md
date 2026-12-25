# Project APEX Gate 3 — Harness Issues & Local Workarounds (Specialist D)

Per `BRIEF.md`, no files inside `research/gate3/harness/` were edited. All issues below were handled locally in `research/gate3/strategies/D-regime/`.

## 1. `run_walk_forward` Slices OOS Without Pre-OOS Warm-Up Bars
- **Location:** `apexbt/validation.py` — `run_walk_forward()` (`oos_data = _slice_data_by_ts(data, oos_t0, oos_t1)`).
- **Impact:** Passing only `[oos_t0, oos_t1]` to `engine.run()` forces any strategy or regime filter with a lookback (e.g., `T01` 60–120 bars, Wilder `ADX(14)`, 252-bar realized-vol percentile, HMM forward-filter initialization, Jump Model online DP) to sit idle at the start of every OOS fold — or emit zero signals entirely when `lookback >= oos_bars`. Furthermore, `run_walk_forward` does not provide a hook to fit stateful models (Gaussian HMM, Jump Model) on `is_data` and inject those frozen IS-fitted models into the OOS strategy instance.
- **Local Workaround:** Implemented `WarmupGatedStrategy` and `_BaseRegimeOverlay(trade_start_ts=oos_t0)` in `strategies.py`, plus custom rolling walk-forward runners (`run_experiments.py`, `run_parallel.py`) that:
  1. Fit HMM (`CausalGaussianHMM`) and Jump Model (`CausalJumpModel`) strictly on `is_data` (`<= is_t1`).
  2. Supply a causal warm-up prefix from the tail of `is_data` (`150` bars on D1, `250` bars on H4/H1) strictly `<= oos_t0`, advancing indicator and filter states while suppressing all orders for `ts < oos_t0`.
  3. Trim equity curves, trades, and skipped orders strictly to `ts >= oos_t0` before stitching OOS folds.
  4. Verified bit-for-bit zero look-ahead across all 10 strategy/filter variants via `apexbt.verify_no_lookahead()` (`test_causality.py`).

## 2. `_SymbolArrays` Timestamp Precision (`datetime64[us, UTC]` vs `datetime64[ns, UTC]`)
- **Location:** `apexbt/engine.py` — `_SymbolArrays` uses `ts_idx.astype("int64")`, which corrupts `datetime64[us, UTC]` Parquet files (such as `BTCUSD` or certain spread sidecars) to 1970 timestamps when mixed with `datetime64[ns, UTC]` files.
- **Verification for Specialist D Universe:** Audited all 8 symbols in our universe (`EURUSD, GBPUSD, USDJPY, EURGBP, AUDCAD, NZDJPY, XAUUSD, BRENT`) across D1, H4, and H1 via `load_universe()`. **100% of files loaded as `datetime64[ns, UTC]`** (zero `us`-precision files, zero 1970 timestamp corruption in any saved curve or trade). Confirmed `BTCUSD` was not in our 2011–2026 multi-asset universe.

## 3. `MISSING_FX_RATE` Skips for Crosses Without Quote-Currency USD Pair
- **Observation:** In our 8-symbol Trend universe and 6-symbol FX Reversion universe, `AUDCAD` generated `MISSING_FX_RATE` skips because `USDCAD` was not included in the loaded universe dict (and `fx_rates_fallback_to_usd` was left empty).
- **Impact:** Identical across `BASE`, `Q07`, `Q01`, and `Q02` on every profile × horizon, so all filter-vs-base and Q01/Q02-vs-Q07 comparisons remain strictly apples-to-apples across the remaining 7 Trend / 5 Reversion active instruments. Noted transparently in `report.md`.

## Status after harness fixes

- **Issue 1** (`run_walk_forward` slices OOS without pre-OOS warm-up bars) is fixed in commit `5d50dee`: `run_walk_forward` now accepts `warmup_bars` and prepends strictly earlier bars to each window. The missing hook for injecting IS-fitted stateful models into the OOS strategy instance is not addressed by this fix.
- **Issue 2** (`_SymbolArrays` timestamp precision) is fixed in commit `3f17189`: timestamps are normalised to `datetime64[ns, UTC]` at load and at engine entry.
- **Issue 3** (`MISSING_FX_RATE` skips for crosses) is not a harness defect fix in this round and remains as documented above.

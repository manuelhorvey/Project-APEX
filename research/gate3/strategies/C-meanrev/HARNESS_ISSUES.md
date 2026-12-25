# Harness Issues Encountered & Local Workarounds (Specialist C)

1. **`datetime64[us, UTC]` vs `datetime64[ns, UTC]` timestamp resolution in `_SymbolArrays`** (confirmed across Gate 3 specialists):
   - `apexbt.engine._SymbolArrays` converts timestamps with `ts_idx.astype("int64")`. Spread sidecar Parquet files (`research/gate3/data/parquet/spreads/`) store `ts` as `datetime64[us, UTC]`, whereas HistData OHLC Parquet files store `ts` as `datetime64[ns, UTC]`. Mixing them without normalizing to `ns` corrupts `us` timestamps into 1970 nanosecond epochs.
   - **Verification & workaround**: In `common.py:load_fx_with_spreads()`, we merge `spread_mean` onto the HistData `datetime64[ns, UTC]` DataFrame and explicitly normalize `df["ts"] = pd.to_datetime(df["ts"], utc=True).dt.as_unit("ns")`. Verified via `verify_setup.py` and direct dtype audit that 100% of DataFrames passed to `BacktestEngine` have `datetime64[ns, UTC]` and exact 2015–2026 nanosecond epochs.

2. **Walk-forward OOS slice warmup interaction (`run_walk_forward`)**:
   - `apexbt.validation.run_walk_forward()` slices each OOS fold DataFrame strictly to `[oos_start, oos_end]` without prepending a lookback warmup prefix. For strategies whose lookback exceeds `oos_bars` (specifically R04 on D1 when `coint_window=250` is selected in-sample while `oos_bars=126`), the OOS fold cannot reach `len(view) >= 250` and emits 0 trades.
   - **Handling**: Documented explicitly for R04 D1; full 10-year development parameter sensitivity (`param_sensitivity_dev`) and H4/H1 walk-forward folds (`oos_bars > coint_window`) still provide complete evidence on R04, and R09/S01-S02 (`bb_window <= 40`) are unaffected on every horizon.

## Status after harness fixes

- **Issue 1** (`datetime64[us, UTC]` vs `datetime64[ns, UTC]` timestamps) is fixed in commit `3f17189`: timestamps are normalised to `datetime64[ns, UTC]` at load and at engine entry.
- **Issue 2** (walk-forward OOS slices without warmup) is fixed in commit `5d50dee`: `run_walk_forward` now accepts `warmup_bars` (default: the strategy's declared lookback, else `ValidationConfig.warmup_bars`). The R04 D1 results in this report were produced with the unfixed harness.

# apexbt Design & Known Limitations

## 1. Engine Choice: Strictly Causal Event-Driven Bar Loop

We chose an **event-driven bar-by-bar loop** over pre-extracted NumPy arrays rather than a purely vectorised backtester because Project APEX's risk rules are path-dependent and cross-instrument:

1. **Dynamic equity-based lot rounding:** 1% risk per trade rounded DOWN to `SYMBOL_VOLUME_STEP` depends on live mark-to-market equity.
2. **Cross-position aggregate risk cap (2%) & max 4 concurrent positions:** Approving or sizing a trade on symbol B depends on the open risk of positions already held on symbols A, C, D.
3. **Equity-based daily drawdown halt (2.5%):** Requires intradaily/daily equity tracking with reset at server rollover time (`daily_reset_hour_utc`).
4. **Overnight swaps & triple-swap rollover:** Financing depends on holding across the rollover boundary and weekday.

Vectorised engines either omit these constraints or require complex iterative patches that invite look-ahead bugs. Pre-extracted NumPy arrays inside a clean Python bar loop give exact path-dependent accounting while remaining fast (~50–200ms per 5-year D1 multi-symbol run).

## 2. Causality Guarantees

- **Bar-close to next-open execution:** Signals computed on bar `t` close are placed into `pending_orders` and executed at bar `t+1` open.
- **View isolation:** `Strategy.generate_signals` receives `BarHistoryView` objects sliced to `[:idx + 1]`.
- **Automated self-test:** `verify_no_lookahead` runs the strategy on both the full dataset and a truncated prefix and asserts bit-for-bit equality of equity, balance, and trades up to the split timestamp.

## 3. Broker-Agnostic Profile Layer (ADR-0003)

- Reads Gate 2 profile JSONs (`exness-standard.json`, `exness-standard-cent.json`, `icmarkets-standard.json`, or any live MT5 export).
- **Fail-closed by default:** Missing `SYMBOL_TRADE_CONTRACT_SIZE`, `SYMBOL_VOLUME_MIN`, `SYMBOL_VOLUME_STEP`, `SYMBOL_CURRENCY_PROFIT`, or `offered=False` raises `BrokerSpecError` (and skips the order with `MISSING_SIZING_SPEC` / `NOT_OFFERED` inside the engine).
- **Cent account (USC) accounting:** `account_currency_unit_factor = 100.0` converts between USD and USC. When live MT5 `tick_size` and `tick_value` are present, value per price unit is `(tick_value / tick_size) / unit_factor`; when absent, it uses `contract_size * fx_to_usd(profit_ccy)` (valid because Exness Cent contract sizes are already 1/100 of standard).
- **Auditable offline overrides:** Public-web Exness profiles have `SYMBOL_VOLUME_STEP: null`. Offline research may pass `ResearchOverrides(volume_step_fallback=0.01)`, which is explicitly recorded in `BacktestResult.metadata["overrides_applied"]`.

## 4. Statistical Validation & Multiple-Testing Control

- **Locked Holdout:** `ValidationConfig.holdout_start_utc` strictly excludes all timestamps `>= holdout_start_utc` from walk-forward IS/OOS folds.
- **Trials Ledger & DSR:** Every configuration run can be appended to `TrialsLedger` (JSONL), feeding Bailey & López de Prado (2014) Deflated Sharpe Ratio with skewness and raw kurtosis adjustments.
- **White's Reality Check (2000) & Hansen's SPA (2005):** Implemented via Politis & Romano (1994) stationary bootstrap (geometric block lengths) to preserve serial dependence in returns.

## 5. Known Limitations

1. **Bar-level OHLC fills (no intrabar tick path):** Stops and targets are evaluated against bar `open`, `high`, and `low`. If a bar's range spans both stop and target, the engine conservatively assumes the **stop-loss is hit first**.
2. **Weekend & overnight gap fills:** When a bar opens beyond a stop or target, the fill occurs at the gapped `open` (plus spread/slippage). However, mid-bar liquidity gaps cannot be observed from OHLC data.
3. **Spread modelling:** When Parquet data lacks a `spread` column (e.g. Yahoo Finance D1), the engine falls back to static per-symbol spreads from Gate 2 Specialist E scaled by `spread_stress_mult` (1x/1.5x/2x). Intraday spread widening around news and rollover is not captured until tick/bid-ask data is supplied.
4. **Public-web broker profile gaps:** Live Exness swaps, stops levels, and floating spreads are not published on Exness's public pages and must be populated from live MT5 `symbol_info` before Gate 4/5 ratification.
5. **Margin / leverage simulation:** The harness enforces strict equity-based risk limits (1% per trade, 2% aggregate, 2.5% daily DD) rather than broker margin-call / stop-out mechanics, which are far looser than the owner's 1% risk budget on leveraged FX/CFD accounts.

## 6. Issues Found by Gate 3 Specialists and Fixed

The Gate 3 specialists logged harness issues in `research/gate3/strategies/*/HARNESS_ISSUES.md`
and worked around them locally. Three of them are now fixed in the harness:

| Issue | Fix | Commit |
| --- | --- | --- |
| `_SymbolArrays` read `ts` with `astype("int64")`, so `datetime64[us, UTC]` frames (BTCUSD, spread sidecars) became 1970 timestamps when mixed with `datetime64[ns, UTC]` frames. | Every `ts` column is converted to `datetime64[ns, UTC]` in the engine and in the OHLC loader/validator. | `3f17189` |
| `run_walk_forward` evaluated each window without pre-window history, so strategies whose lookback was at least the window length never traded. | `run_walk_forward(..., warmup_bars=None)` prepends strictly earlier bars to each in-sample and out-of-sample window, discards signals during warmup, and counts only window bars. Default: the strategy's declared lookback, else `ValidationConfig.warmup_bars` (0). `warmup_bars=0` restores the old behaviour. | `5d50dee` |
| `BuyAndHoldStrategy` received the default 1x ATR stop and never re-entered, so it was not buy-and-hold. | New `Signal.attach_stop` flag (default `True`). Buy-and-hold is sized from `stop_atr_mult` x ATR(14) (default 1.0) but carries no stop, and is held to the end of the run. | `b72d5a5` |

Notes on the warmup fix:

- During warmup the inner strategy is called on every bar, so stateful strategies advance, but
  its signals are discarded. Specialist A's T01/T02 runs did not call the strategy during warmup
  (`call_during_warmup=False`), which changes the phase of T01's rebalance counter; its T09 runs
  did call it. Results can therefore differ slightly from the specialists' local workarounds.
- Warmup bars are taken from whatever history precedes the window, including bars before a
  specialist's chosen development start date.

Still open (not fixed here): Specialist B's static `SwapRateConfig(mode="rate_diff")` and the
hard-coded `BacktestEngine` in the validation runners, and Specialist D's `MISSING_FX_RATE` skips
for crosses when the USD conversion pair is not loaded.

## 7. Risk: Rolling Multi-Day Drawdown Circuit Breaker (Approved)

The Gate 3 specialists and the Gate 3B audit found that slow, multi-day losses (for example
carry crashes and the USDJPY M15 London ORB, whose 20-day drawdowns reached 3-13.5%) can pass
straight through the 2.5% daily drawdown halt, because no single day loses 2.5%.

`apexbt` therefore has an optional rolling multi-day circuit breaker:

- **Windows:** `RiskConfig.rolling_dd_windows`, a tuple of `RollingDrawdownWindow(days, limit_pct)`.
  The defaults, **approved by the owner on 2026-12-25**, are 4% over 5 calendar days and 6% over
  20 calendar days. The windows and limits are configurable. The owner's existing limits
  (1% per trade, 1:2.5 minimum R:R, 4 positions, 2% aggregate risk, 2.5% daily halt) are unchanged.
- **Measure:** for each window, the drawdown of mark-to-market equity from its peak within the
  trailing `days` calendar days, checked at every bar open and bar close. This is the same
  calendar-day convention the Gate 3B reports used for rolling 5d/20d drawdowns, but it uses
  bar-level marks rather than daily closes.
- **Action:** while any window is breached, new entries are rejected with reason
  `ROLLING_5D_DD_HALT`, `ROLLING_20D_DD_HALT`, or `ROLLING_DD_HALT` for any other window length.
  If several windows are breached, the longest one is reported. Signal exits, stops and targets
  still work. With `rolling_dd_flatten=True`, open positions are also closed (exit reason
  `rolling_dd_flatten`). The default is to halt entries only.
- **Release:** the halt is not sticky. It lifts as soon as no window is breached, either because
  equity recovered or because the old peak rolled out of the window.
- **Defaults:** `rolling_dd_breaker_enabled=False` in `RiskConfig`, so every previously published
  backtest reproduces exactly. `recommended_risk_config()` / `recommended_backtest_config()`
  turn the breaker on with the approved defaults.
- **Diagnostics:** `BacktestResult.metadata` records the breaker settings, the halt events
  (time, binding window, equity) and the number of flatten exits. `EquityPoint.halted` is true
  when either the daily halt or the rolling breaker is active.

Limitation: when entries are only halted, open positions can keep losing, so the breaker limits
future exposure rather than capping the drawdown itself. Flattening caps it, at the cost of
realising the loss and possibly exiting before a recovery.

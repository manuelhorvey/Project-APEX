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

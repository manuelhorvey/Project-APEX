# ADR-0004: Engine 02 Live Shadow Architecture (`apexlive`)

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** Project APEX repository owner

## Context

Gate 3 backtesting evaluated 11 shortlisted strategy candidates across ~16,000 logged trials on free historical data. Only one candidate survived with a marginal rating: **T09 BTC Donchian Breakout Ensemble** on the Exness Standard Cent profile (D1, H4, H1). Even with walk-forward validation and a locked 2025–2026 holdout, historical backtests cannot prove that a strategy survives real-time, changing market conditions, live data-feed quirks, or forward regime shifts.

The repository owner's stated goal for the current phase is to prove APEX works on **real-time, changing market data** with **no real-money accounts and no order placement** (initially no broker connection at all; a read-only MT5 market-data connection to a demo account was added later, see section 6). We therefore need **Engine 02 — Live Shadow Mode**: an independent, append-only shadow execution engine that consumes real-time closed market bars, runs the exact same strategy and risk code as the Gate 3 backtesting harness (`apexbt`), records tamper-evident decisions *before* the next bar closes, and compares realized shadow performance against pre-registered forecast bands.

## Decision

### 1. Package placement: `research/live` (`apexlive`)

We place Engine 02 in a dedicated `uv`-managed Python package at `research/live/` (package name `apexlive`), mirroring `research/gate3/harness/` (`apexbt`), rather than inside `src/apex/`:

- **Zero code duplication:** `research/live/pyproject.toml` declares `apexbt` as a local path dependency (`../gate3/harness`). `apexlive` imports `Strategy`, `BarHistoryView`, `BrokerProfile`, `BacktestConfig`, `RiskConfig`, `CostConfig`, `evaluate_and_size_order`, `DailyDrawdownTracker`, and all cost/fill/swap functions directly from `apexbt`.
- **Governance separation:** Under the APEX admission lifecycle, `src/apex/` is reserved for production-approved components. Shadow-mode candidates have not yet graduated to production; keeping `apexlive` under `research/live/` keeps the root package lightweight while still enforcing strict Ruff, mypy, and pytest gates in CI.
- **Registry-driven extensibility:** Although T09 BTC Donchian Ensemble (D1, H4, H1) is the initial shadow candidate, `apexlive.registry` provides a typed `StrategyRegistry` so additional candidates from per-instrument discovery can be added without modifying the shadow engine loop.

### 2. Data feed adapter interface and Binance public feed

`apexlive.feed` defines a broker/vendor-agnostic `DataFeedAdapter` interface returning canonical UTC `Bar` records. The first concrete implementation is `BinancePublicAdapter` for `BTCUSDT` using Binance's public market-data REST endpoints (`https://data-api.binance.vision` primary, `https://api.binance.com` fallback; no API key required):

- Fetches historical klines for causal indicator warmup and polls for newly closed bars on H1, H4, and D1.
- Never emits an unclosed/in-progress bar (`close_time_ms > server_time_ms`).
- Handles reconnects with exponential backoff, duplicate bars, missing-bar gap detection, and local-vs-server clock skew measurement.
- Persists canonical bars to both SQLite (transactional upsert and metadata) and Parquet (analytics compatibility).

### 3. Strictly causal shadow decision loop and parity guarantee

`apexlive.engine.ShadowDecisionLoop` implements the exact 6-step bar-processing state machine of `apexbt.engine.BacktestEngine`:
1. Swap rollover on new UTC swap day.
2. Open mark-to-market and daily drawdown check.
3. Execution of pending orders from bar `t-1` at bar `t` open with modelled spread, slippage, commission, and `evaluate_and_size_order`.
4. Intrabar stop-loss / take-profit checks on bar `t` OHLC.
5. Close mark-to-market, daily DD update, and rolling 5-day / 20-day drawdown reporting.
6. Strictly causal signal generation at bar `t` close scheduling pending orders for bar `t+1` open.

A deterministic parity test (`tests/test_parity.py`) and full 2025–2026 BTC replay script (`scripts/verify_btc_parity.py`) verify exact equality of fills, trades, skipped orders, and equity curve between `ShadowDecisionLoop` and `BacktestEngine`.

### 4. Tamper-evident decision ledger and pre-registered forecasts

- Every closed-bar decision is written immediately to an append-only JSONL ledger (`apexlive.ledger.HashChainLedger`) with a SHA-256 hash chain (`prev_hash` -> `record_hash`) and UTC write timestamp, proving decisions were recorded before subsequent bars arrived.
- Before starting the live shadow run, 30/60/90-day forecast bands (return, max drawdown, trade count, win rate) are generated from Gate 3 OOS results via block bootstrap, committed to Git under `research/live/forecasts/`, and the resulting Git commit SHA is recorded in the shadow ledger header.
- `apexlive.monitor` compares live shadow performance against these pre-registered bands, computes z-scores, checks hash-chain integrity, and raises degradation alarms (drawdown beyond p95, trade-frequency anomaly, feed staleness).

### 5. No-order safety boundary

Engine 02 has no order-routing code paths. It holds no broker credentials itself; the MT5 bridge process holds the demo credential and exposes only read-only functions. All positions are virtual paper positions tracked strictly in local state and append-only logs under `/workspace/apex-shadow/` (outside Git and outside ephemeral build directories).

## Consequences

- **Positive:** Gives falsifiable, tamper-evident forward evidence on live market data without risking capital or connecting to a broker. Guarantees 1:1 parity with Gate 3 research code.
- **Negative / Limitations:** Binance `BTCUSDT` spot klines differ slightly from Exness `BTCUSDc` CFD quotes (basis, USDT/USD peg deviations, broker-specific spread widening, and weekend liquidity). Swap and spread figures remain modelled from the Exness Standard Cent profile until an MT5 demo feed is connected in a later phase.

### 6. Read-only MT5 market-data connection (added in PR #7)

After this ADR was first written, `apexlive.mt5_feed.Mt5BridgeAdapter` was added (PR #7) so FX, gold and other non-BTC candidates can be shadowed on broker prices. It reads closed bars and symbol data from a local bridge to an MT5 demo terminal. The bridge exposes a whitelist of read-only functions and refuses `order_send`, `order_check` and any function not on the whitelist. Engine 02 therefore has a **read-only MT5 market-data connection, and no trading connection**: it cannot place, modify or cancel orders. The bridge server itself is not tracked in this repository (audit CODE-19).

## Decision log

| Date | Event |
| --- | --- |
| 2026-12-25 | ADR drafted as Proposed. |
| 2026-12-25 | Implementation merged in PR #3 (Engine 02 live shadow) and extended in PR #7 (read-only MT5 feed) and PR #8 (P1–P3 candidates and portfolio). The shadow engine is running in paper mode. |
| 2026-12-25 | Status set to Accepted because the implementation is merged and in use. No separate owner sign-off of this ADR document is recorded in the repository. Owner approvals recorded elsewhere: rolling drawdown breakers approved 2026-12-25 (charter section 4, PR #9). |

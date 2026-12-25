# Project APEX — Engine 02 Live Shadow (`apexlive`)

Engine 02 runs Gate 3 survivor strategies on **real-time, changing market data** with **no broker connections, no accounts, and no order placement**. Every decision is executed against the exact same `apexbt` strategy, broker-profile, cost, and risk code as the Gate 3 backtesting harness and committed immediately to a tamper-evident SHA-256 hash-chained JSONL ledger.

See [ADR-0004](../../docs/decisions/0004-live-shadow-architecture.md) for architectural rationale.

## Initial Registered Strategies

Configured in `apexlive.registry.default_registry()` (extensible for additional strategies after instrument discovery):

| Config ID | Symbol | TF | Params | Profile | Virtual Equity |
|---|---|---|---|---|---|
| `T09_BTC_D1_CENT` | BTCUSD | D1 | Donchian `(10, 20, 40, 80)`, `2.0x ATR`, long/short | `exness-standard-cent` | $500.00 |
| `T09_BTC_H4_CENT` | BTCUSD | H4 | Donchian `(20, 40, 80, 160)`, `3.0x ATR`, long/short | `exness-standard-cent` | $500.00 |
| `T09_BTC_H1_CENT` | BTCUSD | H1 | Donchian `(48, 96, 192, 384)`, `3.0x ATR`, long-only | `exness-standard-cent` | $500.00 |

Risk limits enforced by `apexbt.risk.evaluate_and_size_order`: **1% risk/trade**, **2% aggregate open risk**, **max 4 concurrent positions**, **2.5% daily drawdown halt**, plus rolling 5-day and 20-day drawdown reporting.

## Pre-Registered Forecast Bands

Before starting the shadow run, 30/60/90-day forecast bands (return, max DD, trade count, win rate) were generated from 2019–2024 OOS results via 10,000-draw moving block bootstrap and committed to Git:

- [`forecasts/T09_btc_cent_forecast.md`](forecasts/T09_btc_cent_forecast.md)
- [`forecasts/T09_btc_cent_forecast.json`](forecasts/T09_btc_cent_forecast.json)
- **Pre-registration commit SHA:** `60cf4029157bb6573d61cfc88bd7d3d667398b4c` (recorded in every shadow ledger header)

## Operations Runbook

All runtime artifacts live under `/workspace/apex-shadow/` (outside Git and outside ephemeral build folders):

- `/workspace/apex-shadow/bars/bars.sqlite` & `bars/parquet/BTCUSD_{D1,H4,H1}.parquet` — canonical closed bars
- `/workspace/apex-shadow/ledgers/{CONFIG_ID}.jsonl` — append-only SHA-256 hash-chained decision ledgers
- `/workspace/apex-shadow/reports/latest_summary.{md,json}` — live vs pre-registered forecast comparison & alarms
- `/workspace/apex-shadow/heartbeat.json` — latest poll timestamp and status
- `/workspace/apex-shadow/shadow.log` — service logs

### Start / Stop / Check

```bash
cd /workspace/Project-APEX/research/live

# Start persistent auto-restarting shadow supervisor
./scripts/supervisor.sh start

# Check supervisor PID, worker PID, and latest heartbeat
./scripts/supervisor.sh status

# Print live vs pre-registered forecast report and alarms (exit code 2 on CRITICAL)
uv run --no-sync python scripts/monitor_shadow.py --write

# Inspect recent logs
tail -n 50 /workspace/apex-shadow/shadow.log

# Stop supervisor and worker cleanly
./scripts/supervisor.sh stop
```

### Verify Parity & Tests

```bash
cd /workspace/Project-APEX/research/live
uv sync --locked --extra dev --python 3.11
uv run --no-sync ruff check src/ tests/ scripts/
uv run --no-sync ruff format --check src/ tests/ scripts/
uv run --no-sync mypy src/ tests/ scripts/
uv run --no-sync pytest

# Optional: full 2025-01-01 -> latest BTC parity replay against local Gate 3 parquet
uv run --no-sync python scripts/verify_btc_parity.py
```

## Known Limitations

1. **Feed vs broker quote basis:** The public data feed uses Binance `BTCUSDT` spot klines (`data-api.binance.vision` primary, `api.binance.com` fallback). Exness `BTCUSDc` CFD quotes can differ slightly due to USDT/USD peg basis, broker spread widening during volatility spikes, and liquidity differences.
2. **Modelled execution costs:** Spread, slippage, and symmetric 5% annual BTC swap drag are modelled from `exness-standard-cent.json` rather than observed live broker ticks. Live broker spread/swap verification requires connecting an MT5 demo feed in a later phase.
3. **No order routing:** Engine 02 never places, modifies, or cancels broker orders. Virtual fills assume bar-open execution with modelled spread + slippage.

## MT5 read-only feed

`apexlive.mt5_feed.Mt5BridgeAdapter` implements `DataFeedAdapter` against the
read-only bridge on `127.0.0.1:18812`. It backfills and polls closed M15, H1,
H4 and D1 bars, converts broker server time to UTC (Exness-MT5Trial9 is UTC),
drops the forming bar, removes duplicate timestamps, reports gaps, captures the
bar spread in price units, and reconnects if the bridge drops. It never calls
`order_send`, `order_check` or any other trading function.

### Wine terminal and bridge supervisor

Runtime files stay in `/workspace/mt5` (see `/workspace/mt5/README.md`). The
supervisor only restarts the terminal or the bridge when they are down. Stopping
the supervisor leaves both running.

```bash
cd /workspace/Project-APEX/research/live

# Start the supervisor loop (checks every 30s)
./scripts/mt5_supervisor.sh start

# One-shot repair if the terminal or bridge is down
./scripts/mt5_supervisor.sh ensure

./scripts/mt5_supervisor.sh status

# Stop only the supervisor loop
./scripts/mt5_supervisor.sh stop
```

Existing start/stop scripts remain `/workspace/mt5/bridge/start_terminal.sh`,
`start_bridge.sh`, `status.sh`, `stop_bridge.sh` and `stop_terminal.sh`.

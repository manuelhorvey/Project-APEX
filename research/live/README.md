# Project APEX — Engine 02 Live Shadow (`apexlive`)

Engine 02 runs Gate 3 survivor strategies on **real-time, changing market data** with **no order placement**. BTC uses Binance public market data; FX, gold and other non-BTC candidates use a **read-only MT5 market-data connection** to an Exness demo through a local bridge that refuses every trading function. There is no trading connection. Every decision is executed against the exact same `apexbt` strategy, broker-profile, cost, and risk code as the Gate 3 backtesting harness and committed immediately to a tamper-evident SHA-256 hash-chained JSONL ledger.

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
cd research/live   # from the repository root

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
cd research/live   # from the repository root
uv sync --locked --extra dev --python 3.11
uv run --no-sync ruff check src/ tests/ scripts/
uv run --no-sync ruff format --check src/ tests/ scripts/
uv run --no-sync mypy src/ tests/ scripts/
uv run --no-sync pytest

# Optional: full 2025-01-01 -> latest BTC parity replay against local Gate 3 parquet
uv run --no-sync python scripts/verify_btc_parity.py
```

## Restart recovery

On restart, each standalone paper book combines the latest feed bars with
`<output_dir>/bars/bars.sqlite`, retaining the warmup history preceding its first ledger
decision. It replays previously recorded decisions without writing them again and restores the
`blocked_reason_codes` saved on each decision. New bars are appended to the ledger. If a recorded
bar is absent, the service first tries to fetch it from the feed; if it is still missing, that book
fails to initialize and does not append decisions. Preserve the bar store together with the
ledgers when backing up or moving a shadow run.

Corrections must be appended as new audit events; never rewrite existing ledger entries.
See the [2026-12-31 incident](../../docs/verification/shadow-restart-balance-2026-12-31.md).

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
cd research/live   # from the repository root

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

## P1-P3 shadow candidates, equal-weight portfolio and challengers

The production supervisor starts `run_shadow.py --candidates` (override with
`APEX_SHADOW_EXTRA_ARGS`). Besides the unchanged BTC T09 D1/H4/H1 reference configs it runs,
paper only and with no orders:

| Config | Feed | Sizing profile | Risk |
|---|---|---|---|
| `P1_NZDJPY_SQZ_H4_STD` | MT5 bridge (Exness Pro pricing) | exness-standard | 1%, 5d 4% / 20d 6% breaker |
| `P1_XAUUSD_T09_H4_CENT` | MT5 bridge (Exness Pro pricing) | exness-standard-cent | 1%, 5d 4% / 20d 6% breaker |
| `P2_BTCUSD_ROC_H4_CENT` | Binance public | exness-standard-cent | 1%, 5d 4% / 20d 6% breaker |
| `P3_BTCUSD_VOLEXP_H4_CENT` | Binance public | exness-standard-cent | 1%, 5d 4% / 20d 6% breaker |
| `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` | MT5 bridge | exness-standard-cent | 1%, 5d 4% / 20d 6% breaker |
| `P3_USDJPY_ORBASIA_M15_STD` | MT5 bridge | exness-standard | 1%, 5d 4% / 20d 6% breaker |
| `PORTFOLIO_EQW_M6` | Binance (BTC) + MT5 (XAU, NZDJPY, USDJPY) | mixed | 0.5% per slot, owner limits, 5d 4% / 20d 6% breaker |

Strategies are imported unchanged from the Gate 3B research files recorded in
`forecasts/shadow_candidates_p1_p3_forecast.json`. Each new ledger header records
`forecast_commit_sha` `74e68a40f4222f19bae60e06b44c57ab2f75d4fa`, its `forecast_id` and the
price source. `CHALLENGERS_M3_M4.jsonl` logs the quarterly choices of the M3 BMA skeptical and
M4 Thompson bandit allocators; they have zero capital authority.

NZDJPY is sized with the USDJPY conversion series, which is fed alongside it and never traded.

Monitor every config against its own forecast file:

```bash
cd /workspace/apex-live-run/research/live
uv run --no-sync python scripts/monitor_shadow.py --all-configs --write
# writes /workspace/apex-shadow/reports/all_configs_summary.{json,md}
```

FX, gold and yen markets close for the weekend and on 25 Dec / 1 Jan. While they are closed the
monitor reports `WARN:MARKET_CLOSED` instead of `CRITICAL:FEED_STALENESS`; a stale feed during
market hours is still critical.

Replay parity (2025-01-01 to latest, local data only):

```bash
uv run --no-sync python scripts/replay_shadow_parity.py
```

Results are stored in `reports/shadow_p1_p3_replay_parity.json`. Keep the MT5 terminal and
read-only bridge up with `./scripts/mt5_supervisor.sh start`.

## Live Safety Controls (WP-03 / WP-04)

### Rolling Drawdown Breakers (All Books)
All shadow books (including standalone T09 BTC and P1–P3 configs, plus `PORTFOLIO_EQW_M6`) enforce
both owner-approved rolling drawdown breakers (**5-day 4%** and **20-day 6%**) alongside the hard
owner limits (1% risk/trade, 2% aggregate open risk, 4 concurrent positions, 2.5% daily halt).
When an already-running ledger transitions to the new breaker configuration, a hash-chained
`config_change` event is appended without rewriting prior history. Note that pre-registered
standalone forecast bands were calibrated without rolling breakers and remain unchanged.

### Blocking Data-Quality Gate
Before every live poll decision, `apexlive.feed.evaluate_bar_data_quality` checks feed health,
OHLC invariants, clock skew (`<= 10s`), open-market gaps, and bar staleness. Any failure forces
`decision_action="NO_TRADE"` with explicit reason codes (`DQ_BAD_OHLC`, `DQ_GAP_OPEN_MARKET`,
`DQ_CLOCK_SKEW`, `DQ_STALE_FEED`, `DQ_FEED_UNHEALTHY`) logged to the hash-chained ledger.

### Kill Switch & Per-Book Suspension (Manual Resume Required)
- Global kill switch (halts all new entries across all books immediately; `--flatten` closes open paper positions):
  ```bash
  uv run --no-sync python scripts/kill_switch.py --output-dir /workspace/apex-shadow activate --reason "operator halt" [--flatten]
  uv run --no-sync python scripts/kill_switch.py --output-dir /workspace/apex-shadow status
  uv run --no-sync python scripts/kill_switch.py --output-dir /workspace/apex-shadow clear --reason "reviewed and cleared"
  ```
- Monitor `DISABLE` / `SUSPEND` recommendations automatically set per-book flags under
  `/workspace/apex-shadow/controls/suspended_books.json` and log `book_suspension` events to
  the book's ledger. Resuming a suspended/disabled book is always manual:
  ```bash
  uv run --no-sync python scripts/kill_switch.py --output-dir /workspace/apex-shadow resume-book --config-id <CONFIG_ID> --reason "reviewed"
  ```

### MT5 Bridge Isolation & Hung-Bridge Detection
- Production shadow uses port `18812`; batch/history exports use dedicated port `18813`
  (`./scripts/mt5_supervisor.sh start-batch` / `stop-batch`) so research downloads never block shadow.
- `mt5_supervisor.sh` runs an active read probe (`python -m apexlive.mt5_client --health-check`)
  with a short timeout. It leaves the bridge running when the bridge responds that the terminal
  is disconnected, and restarts the bridge only after 3 failed probes in the same cycle.

### Off-Box Ledger Backup & Anchoring (Secret Gist)
- Run `./scripts/backup_ledgers.sh backup` (also triggered automatically on shadow restarts and
  intended for daily execution) to upload all `*.jsonl` ledgers plus `heads_manifest.json` to a
  GitHub **secret gist** (its revision history serves as an append-only off-box anchor log).
- **Security note:** A GitHub secret gist is **unlisted, not private** — anyone with the URL can
  read it. Shadow ledgers contain only paper trading decisions and never any secrets or credentials.
- Verify local ledgers against the latest anchored heads (detects deletion, truncation, or rewrites):
  ```bash
  ./scripts/backup_ledgers.sh verify
  ```

### Boot Recovery
- Use `/workspace/apex-live-run/research/live/scripts/boot_start.sh` to start both the MT5
  supervisor and the shadow supervisor after a reboot.
- On hosts with `cron`, install `@reboot /workspace/apex-live-run/research/live/scripts/boot_start.sh >> /workspace/apex-shadow/boot.log 2>&1`.
  (Note: the current container environment has no `cron` or `systemd` user session, so `boot_start.sh`
  is the documented startup entrypoint.)

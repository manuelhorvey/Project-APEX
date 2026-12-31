# 01 Installation and Environment Setup

## Supported platform

APEX is developed and run on Linux. The current research host runs Debian 13 (trixie). The Python package itself is plain Python and is expected to work on other Linux distributions and macOS, but only Linux has been used for the MT5/Wine stack. Windows is not used as a host; MT5 runs under Wine (see [02](02-mt5-wine-bridge.md)).

## Required software

| Software | Version | Needed for |
| --- | --- | --- |
| [uv](https://docs.astral.sh/uv/) | 0.14.0 was used for the handover verification | Dependency management for the root package, `apexbt` and `apexlive` |
| Python | 3.11 or newer (`requires-python = ">=3.11"`); CI uses 3.11 | Everything |
| Git and GitHub CLI (`gh`) | any recent | Cloning, pull requests, off-box ledger anchors |
| Wine (WineHQ 11.23), Xvfb, Windows Python 3.11 | see [02](02-mt5-wine-bridge.md) | Only for MT5 market data |

Runtime dependencies of the root package are `pydantic`, `pydantic-settings` and `pyyaml`. Optional extras: `parquet` (`pyarrow`), `mt5` (`rpyc`, required by the default runtime MT5 feed; `uv sync --frozen --extra mt5`), `visual` (`matplotlib`).

## Install

```bash
git clone https://github.com/manuelhorvey/Project-APEX.git
cd Project-APEX
git checkout develop          # production work lives on develop; main is the foundation commit

uv sync --locked --python 3.11   # creates .venv and installs the locked dependencies plus dev tools
```

`uv sync` creates the virtual environment for you; you do not need to create one by hand.

Research engines have their own environments:

```bash
cd research/gate3/harness && uv sync --locked --extra dev --python 3.11 && cd ../../..   # apexbt backtest harness
cd research/live && uv sync --locked --extra dev --python 3.11 && cd ../..              # apexlive shadow engine
```

## Verify the installation

```bash
uv run --no-sync apex --version
uv run --no-sync apex --help
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy
uv run --no-sync pytest --cov=src/apex --cov-report=term-missing --cov-fail-under=85
```

Then validate an example settings file:

```bash
uv run --no-sync apex check-config docs/handbook/examples/settings-shadow.yaml
# Configuration valid (env=shadow, broker=exness-standard-cent)
```

## Environment variables

No variable is required for offline research, tests or replay. Variables read by the code:

| Variable | Read by | Purpose |
| --- | --- | --- |
| `APEX_<FIELD>`, `APEX_<SECTION>__<FIELD>` | `ApexSettings` (pydantic-settings, prefix `APEX_`) | Override settings such as `APEX_ENVIRONMENT` |
| `APEX_MT5_INVESTOR_PASSWORD` | MT5 bridge server (Wine side) | Account password used only if a login is requested. Never stored in files. |
| `APEX_MT5_TERMINAL` | `apex.brokers.mt5_bridge.server` | Terminal path inside Wine (default `Z:\workspace\mt5\terminal-data\terminal64.exe`) |
| `APEX_MT5_CLIENT_DIR`, `APEX_MT5_BRIDGE_HOST`, `APEX_MT5_BRIDGE_PORT`, `APEX_MT5_BATCH_BRIDGE_PORT`, `APEX_MT5_BRIDGE_TIMEOUT` | `apexlive.mt5_client` | Bridge client location and endpoint (defaults `/workspace/mt5/bridge`, `127.0.0.1`, `18812`, `18813`, `15.0` s) |
| `APEX_MT5_ROOT`, `APEX_MT5_SUPERVISOR_INTERVAL`, `APEX_MT5_HEALTH_TIMEOUT` | `research/live/scripts/mt5_supervisor.sh` | MT5 runtime root (default `/workspace/mt5`), supervisor interval (30 s), probe timeout (6 s) |
| `APEX_MT5_HEALTH_ATTEMPTS`, `APEX_MT5_HEALTH_RETRY_DELAY` | `research/live/scripts/mt5_supervisor.sh` | Main-bridge probe attempts before restart (default 3), seconds between attempts (default 5) |
| `APEX_WINE_DIR`, `APEX_WINE_BACKUP_DIR` | `scripts/apex_wine_recover.py` | Wine installation (default `/opt/wine-devel`) and persistent snapshot (default `/workspace/mt5/wine-persistent`) |
| `APEX_SHADOW_DIR` | `apex` CLI, shadow supervisor | Shadow output directory. The CLI has no built-in default; production uses `/workspace/apex-shadow`. |
| `APEX_POLL_SECONDS`, `APEX_SHADOW_EXTRA_ARGS` | `research/live/scripts/supervisor.sh` | Shadow poll interval (60 s) and extra runner arguments (default `--candidates`) |
| `APEX_LIVE_DIR` | `research/live/scripts/boot_start.sh` | Live shadow checkout (default `/workspace/apex-live-run/research/live`) |
| `APEX_PROFILES_DIR` | `apex.brokers.profiles` | Broker profile directory (default `research/brokers/profiles`) |
| `APEX_DATA_ROOT` | `apex.data.historical` | Historical data root |
| `APEX_CALENDAR__SNAPSHOT_PATH`, `APEX_CALENDAR__STALE_AFTER_SECONDS` | `apex.config.calendar_defaults` | Shared calendar snapshot path and maximum age (default 24 h) |
| `APEX_PYTHON` | `research/live/scripts/calendar_refresh.sh` | Python interpreter for the calendar refresh loop |

See [.env.example](../../.env.example) for a placeholder template. `.env` files are gitignored; APEX does not load them automatically, so export variables in the shell or service environment.

## Configuration files

There are two configuration schemas, both requiring `schema_version: "1.0"`:

- **Settings** (`ApexSettings`): validated by `apex check-config`. Example: [examples/settings-shadow.yaml](examples/settings-shadow.yaml).
- **Runtime** (`RuntimeConfig`): used by `apex run-shadow` and `apex replay`. Example: [examples/runtime-replay.yaml](examples/runtime-replay.yaml).

Both reject secret-like keys (`password`, `secret`, `api_key`, `token`, `mt5_investor_password`, `mt5_trading_password`). Details: [11 Configuration reference](11-configuration-reference.md).

## Database initialization

APEX has no database server. State is stored as files: SQLite bar stores and Parquet files for market data, JSONL hash-chained ledgers, and JSON state files (`risk_state.json`, `oms_state.json`, `heartbeat.json`, `controls/`) under the configured `monitoring.state_dir` or shadow directory. Directories are created on first run.

## Network requirements

- Binance public market data (`data-api.binance.vision`, fallback `api.binance.com`) for BTC shadow books.
- The Exness MT5 trade server, reached by the MT5 terminal, for FX, metals and other MT5 symbols.
- GitHub, for `gh` gist anchors and repository operations.
- The MT5 bridge listens only on `127.0.0.1`.

## Common installation failures

| Symptom | Cause | Fix |
| --- | --- | --- |
| `uv: command not found` | uv not installed | Install uv from the link above |
| `uv sync --locked` fails because the lock file is out of date | `pyproject.toml` changed without relocking | Do not edit the lock by hand; report it. Use `uv sync` only if you intend to update the lock. |
| Tests skip the `apexbt` parity test | `pandas` is not in the root environment | Expected; the test runs in the harness environment |
| Drift parity test skipped | `research/live/.venv` absent | Expected in CI |

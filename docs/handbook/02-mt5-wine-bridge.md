# 02 MT5, Wine and the Read-Only Bridge

Status: **Implemented**. Used for market data by the shadow and guarded demo runners. The bridge is read-only by design.

## How it fits together

Linux Python cannot load the MetaTrader5 package directly, so MT5 runs under Wine and a small RPyC server inside Wine exposes a whitelist of read-only functions on `127.0.0.1:18812`.

```mermaid
flowchart LR
  subgraph Linux
    A[apexlive shadow engine]
    B[apex.runtime feeds<br/>data_source: mt5]
    C[apexlive.mt5_client<br/>health probe]
  end
  subgraph Wine
    D[Read-only RPyC bridge<br/>127.0.0.1:18812]
    E[MT5 terminal<br/>portable]
  end
  F[(Exness MT5 demo server)]
  A --> D
  B --> D
  C --> D
  D --> E
  E --> F
```

The bridge server is version-controlled at [`src/apex/brokers/mt5_bridge/server.py`](../../src/apex/brokers/mt5_bridge/server.py). The whitelist is in [`whitelist.py`](../../src/apex/brokers/mt5_bridge/whitelist.py): `version`, `last_error`, `terminal_info`, `account_info`, symbol, tick, bar, order, position and history **read** functions, plus `order_calc_margin` and `order_calc_profit`. `order_send`, `order_check`, `market_book*`, unknown methods and dunder names are rejected on both the server and the Linux client.

## Runtime RPyC feed (`data_source: mt5`)

`apex run-shadow` and `apex run-demo` use
[`MT5RpycReadOnlyClient`](../../src/apex/brokers/mt5_bridge/rpyc_client.py)
for `data_source: mt5`. It speaks RPyC to the existing bridge at
`127.0.0.1:18812`, the same service used by `/workspace/mt5/bridge/apex_mt5.py`.
Install the dependency with `uv sync --frozen --extra mt5`; individual runs can
use `uv run --frozen --extra mt5 ...`. The demo supervisor always adds
`--extra mt5`.

- Each book fetches the closed bars for its own timeframe and passes the data
  quality gate independently. BTCUSD D1, H4 and H1 books therefore use different
  series.
- Each cycle also reads the latest tick per symbol, terminal connection state
  and account information. These reads appear as
  `readonly_market_snapshot` in `heartbeat.json` and, in demo mode,
  `status.json`, together with per-book data quality in `feeds_by_book`.
- Entries for a book are blocked when its tick is missing, invalid or older than
  30 minutes (outside expected market closures), or when the terminal is
  disconnected or the account cannot be read. In demo mode the read-only account
  must also be an allow-listed DEMO account.
- A fresh simulated run starts at the live account equity read through 18812 and
  then keeps its own simulated P&L. Demo execution continues to size from the
  demo execution bridge's live equity.
- The client permits query methods only. It does not log in, shut down the
  terminal, change MarketWatch or send orders. It refuses any port other than
  18812, including the 18813 write bridge. Connections close after every read,
  with pickling disabled. Failed reads are retried once after one second; after
  that the cycle fails closed.
- The legacy TCP JSON bridge remains available with `mt5_feed.protocol: json`.

Read-only probe (does not start or change any bridge):

```bash
uv run --frozen --extra mt5 python -c '
from apex.brokers.mt5_bridge.rpyc_client import MT5RpycReadOnlyClient
c = MT5RpycReadOnlyClient()
a = c.account_info() or {}
print({k: a.get(k) for k in ("login", "trade_mode", "equity", "currency", "server")})
print(c.symbol_info_tick("BTCUSD"))
print(c.copy_rates_from_pos("BTCUSD", "H1", 1, 2))
'
```

## Host layout (not stored in Git)

The Wine prefix, terminal and start/stop scripts live outside the repository on the research host:

| Path | Purpose |
| --- | --- |
| `/workspace/mt5/wineprefix` | Dedicated Wine prefix (WineHQ Wine 11.23 in `/opt/wine-devel`) |
| `/workspace/mt5/terminal-data` | Portable MT5 terminal actually used (`/portable`) |
| `/workspace/mt5/wineprefix/drive_c/Python311` | Windows Python 3.11 with `MetaTrader5`, `pandas`, `rpyc` |
| `/workspace/mt5/bridge` | Linux client and `start_terminal.sh`, `start_bridge.sh`, `status.sh`, `stop_bridge.sh`, `stop_terminal.sh` |
| `/workspace/mt5/bridge/win/apex_bridge_server.py` | Wine-side server copy started by `start_bridge.sh` |
| `/workspace/mt5/bridge/apex_mt5.env` | Non-secret connection settings (login, server, host, port) |
| `/workspace/mt5/logs`, `/workspace/mt5/run` | Logs (`bridge.log`, `mt5_supervisor.log`) and pid files |

These files are host runtime, not repository content. A fresh clone does not contain them.

## Installation notes recorded on the host

- Debian's Wine 10.0 cannot run the current MT5 terminal ("A debugger has been found running in your system"). WineHQ 11.23 works.
- `mt5.initialize()` under Wine timed out with IPC error -10005 until the MIT-licensed `wine-mt5-ipc-patch` was applied in memory. Re-check the patch after MetaTrader5 package updates.
- The Exness server name is not public DNS. The server list was cached once through the terminal GUI (File, Open an Account, search "Exness").
- The generic MetaQuotes MT5 installer was used.

## Start, status and stop

The MT5 supervisor in the repository keeps the terminal and bridge up and restarts a hung bridge:

```bash
cd research/live
./scripts/mt5_supervisor.sh start     # loop, checks every 30 s
./scripts/mt5_supervisor.sh ensure    # one-shot repair
./scripts/mt5_supervisor.sh status
./scripts/mt5_supervisor.sh stop      # stops only the supervisor loop; terminal and bridge keep running
```

Manual control with the host scripts:

```bash
cd /workspace/mt5/bridge
./start_terminal.sh
./start_bridge.sh      # starts the terminal if needed, then the bridge on 127.0.0.1:18812
./status.sh
./stop_bridge.sh       # bridge only
./stop_terminal.sh     # bridge and terminal
```

History exports use a separate bridge on port `18813` (`mt5_supervisor.sh start-batch` / `stop-batch`) so downloads do not block the shadow feed.

## Health probe

`mt5_supervisor.sh` does not only check that the port is listening. It runs an active read probe:

```bash
cd research/live
uv run --no-sync python -m apexlive.mt5_client --health-check
```

The probe (`check_bridge_health`) fails when `terminal_info()` is empty, when `terminal_info().connected` is `False` ("terminal reports connected=False"), or when `symbol_info_tick("BTCUSD")` returns `None`. Trading and data clients still see a disconnected terminal as unavailable and block new entries.

For the main bridge, the supervisor handles failures as follows:

- If the bridge responds that the terminal is disconnected from the broker, the supervisor logs this and leaves the bridge running. It checks again in the next cycle. The command-line probe exits with code 3 in this case; the supervisor also recognizes the same message from the older client, which exits with code 1. A prolonged disconnect still requires logging the terminal back in.
- Other failures (timeouts, connection errors, empty terminal information, missing ticks) are logged with the exit code and up to 500 characters of probe output. The supervisor retries after 5 seconds, for 3 attempts in total. Set `APEX_MT5_HEALTH_ATTEMPTS` and `APEX_MT5_HEALTH_RETRY_DELAY` to change these values. Only if every attempt fails does it log `bridge HUNG ... (read probe failed); killing and restarting` and restart the bridge.
- If the port is not listening, the supervisor starts the bridge immediately.

The `status` command still reports an unsuccessful probe, including a broker disconnect, as `HUNG`. The legacy batch-bridge commands keep their single-probe behavior. The Wine bridge uses an RPyC `ThreadedServer`, with a thread per client connection.

In the deployed shadow checkout `/workspace/apex-live-run/research/live`, update `scripts/mt5_supervisor.sh` by writing a new file and moving it into place, because Bash reads a running script incrementally. Then run `./scripts/mt5_supervisor.sh stop` and `./scripts/mt5_supervisor.sh start` there. These commands replace only the supervisor loop and leave the terminal and bridge running.

## Incident: MT5 restart without login (Dec 30, 2026)

What the logs show:

- The MT5 terminal journal (`/workspace/mt5/terminal-data/logs/20261230.log`) records the terminal starting at 03:31:48 on Dec 30 and contains no authorization line after that start.
- `/workspace/mt5/logs/mt5_supervisor.log` records repeated `bridge HUNG on port 18812 (read probe failed); killing and restarting` entries from Dec 30 06:39, and again on Dec 31 between 06:31 and 08:19.
- The next authorization in the terminal journal is on Dec 31 at 08:19:16, after the terminal was logged back in. The feed was healthy again by 08:22.

Why restarting did not help: the bridge process was answering, but the terminal behind it was not logged in to the account, so `terminal_info().connected` was `False`. The probe correctly reported failure, and the supervisor restarted the bridge, which cannot log the terminal in. Restarting the bridge therefore repeated the failure.

The earlier conversation attributes the logout to an MT5 self-update. The terminal journal lines available on the host do not themselves name an update, so treat that cause as reported rather than proven by the log.

Recovery procedure: [12 Troubleshooting and recovery](12-troubleshooting-recovery.md#mt5-terminal-not-logged-in-connectedfalse).

## Incident: broker disconnects after box pauses (Dec 31, 2026)

On Dec 31, 2026, the MT5 terminal journal recorded seven short `connection to Exness-MT5Trial9 lost` events between 13:00 and 14:56 GMT. The terminal reauthorized itself within about 1–2 seconds each time. Six of the seven followed a period of 69–290 seconds with no bridge activity, affecting the demo runner as well. After the box restart, `/tmp/sand-host.log` recorded two (untimestamped) `box pause detected` events; the second, about 286 seconds, matches the gap from 14:51:44 to 14:56:36 GMT.

The previous supervisor treated one failed probe as a hung bridge. At 13:00:50, 13:09:51, 13:41:47 and 14:51:40 GMT it killed the bridge within the same second or one second after the terminal logged the disconnect. The bridge logs show that it had been accepting and completing client connections. While the bridge restarted, clients received connection-refused errors.

Earlier that day, most supervisor restarts occurred while the terminal was logged out (06:31–08:19) or had restarted and had not yet authorized (09:49, 10:49–10:51, 14:29–14:30). The reason for the 09:46:35 restart is unknown: the previous supervisor discarded the probe output, and the terminal journal shows no disconnect at that time. Restarting the bridge did not log the terminal in.

## Time basis

MT5 bar timestamps are in broker server time. The Exness demo server used here is UTC+0, and the feed converts server time to UTC. Check the offset before using another broker.

## Demo write bridge launcher

`scripts/start_mt5_demo_write_bridge.sh` starts `scripts/mt5_demo_write_bridge_launcher.py` with the Wine Windows Python. That interpreter uses `python311._pth`, so it ignores `PYTHONPATH`. The launcher inserts the repository `src` directory into `sys.path` before running the bridge. Extra Windows dependency directories can be listed in `APEX_MT5_WINE_SITE_PACKAGES` (separated by the platform path separator). `pydantic`, `pydantic-settings` and `pyyaml` must be importable by that Windows Python.

Check the import path without binding port 18813:

```bash
python -I scripts/mt5_demo_write_bridge_launcher.py --check-import
```

`apex.risk` no longer imports `fcntl` directly. `apex.risk.filelock` uses `fcntl.flock` on POSIX and `msvcrt.locking` on Windows, including Wine.

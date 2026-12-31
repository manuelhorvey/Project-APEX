# 03 Connecting an Account Securely

Status: read-only monitoring is **implemented** and **shadow-only**. Order placement is **disabled**.

## Account types and access modes

| Mode | Meaning in APEX today |
| --- | --- |
| Demo account | The Exness MT5 demo is used as a **market-data and account-state source**. No APEX order has been sent to it. |
| Live (real-money) account | **Not supported.** No real accounts are used. |
| Read-only monitoring | **Implemented.** Quotes, bars, account info, positions, orders and history are read through the bridge whitelist. |
| Paper / shadow trading | **Implemented, shadow-only.** Decisions are simulated and written to ledgers. |
| Demo order execution | **Disabled.** `ExecutionInterlock` blocks it, the live adapter is a hard-disabled skeleton, and the bridge rejects order functions. The owner approved demo orders only after every scalping checkpoint passes; the code path is not enabled. |
| Live order execution | **Not supported.** |

Note: on the current demo login, `account_info().trade_allowed` is `True`, so the session does not behave like an investor (read-only) login. Read-only behaviour is enforced by the bridge whitelist, not by the account permission. `terminal_info().trade_allowed` reflects the terminal's Algo Trading button.

## Credentials

- Passwords are never committed, logged or written into configuration files. Both configuration loaders reject secret-like keys.
- The bridge server reads the password only from the environment variable `APEX_MT5_INVESTOR_PASSWORD`, and only when a login is requested.
- `ApexSettings` can also hold `mt5_investor_password` and `mt5_trading_password` as `SecretStr` values loaded from environment variables (`APEX_MT5_INVESTOR_PASSWORD`, `APEX_MT5_TRADING_PASSWORD`). There is no Vault client in the repository.
- Non-secret connection settings (login number, server name, host, port) may live in a local file outside Git, such as `/workspace/mt5/bridge/apex_mt5.env`.

Example (placeholders only):

```bash
export APEX_MT5_LOGIN=<demo-login-number>
export APEX_MT5_SERVER=<broker-server-name>
# Provide the password through your secret manager or shell environment.
# Never paste it into a file in the repository, a log, or a chat.
export APEX_MT5_INVESTOR_PASSWORD
```

## Connect and verify

1. Start the terminal and bridge: [02](02-mt5-wine-bridge.md#start-status-and-stop).
2. Run the health probe:
   ```bash
   cd research/live && uv run --no-sync python -m apexlive.mt5_client --health-check
   ```
3. Verify account identity, balance, equity and margin with read-only calls through the bridge client (`account_info()`). Check `login`, `server`, `trade_mode` (0 = demo), `currency`, `balance`, `equity`, `margin_free` and `leverage`.
4. Verify symbols: `symbols_get()` / `symbol_info("<symbol>")`. Broker symbol names can carry suffixes (for example cent symbols); broker profiles map canonical names to broker names ([04](04-broker-profiles.md)).
5. Verify live prices: `symbol_info_tick("<symbol>")` returns bid and ask. Check the spread against the profile.
6. Check the shadow feed health: `uv run apex status --shadow-dir /workspace/apex-shadow --json` and read `feeds`.

## Order submission, stops and reconciliation

Testing order submission, stop-loss placement and broker-side reconciliation against MT5 is **not possible** with the current code, because no component can send an order. These checks are exercised only against the simulated broker (`apex.simulation`) and the reconciler (`apex.reconciliation`). They remain open checklist items for any future demo-order enablement, which also requires the [paper-trading enablement checklist](../runbooks/paper-trading-enablement.md).

## Connection failures

See [12 Troubleshooting and recovery](12-troubleshooting-recovery.md).

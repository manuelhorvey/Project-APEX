# Runbook: One-Time MT5 Demo Micro-Order Verification (Checkpoints 8, 9, 10)

> **STATUS: SHIPPED DISABLED — DO NOT EXECUTE WITHOUT EXPLICIT OWNER APPROVAL.**
> This runbook verifies the writable MT5 **DEMO** order path on Exness demo
> account `436921728` (`Exness-MT5Trial9`, Pro, USD, reference balance
> **$54.31**). It NEVER touches a real-money account and NEVER modifies the
> running read-only shadow bridge on `127.0.0.1:18812`.
>
> **Balance update (2026-12-31):** the Pro demo balance is now **$504.31**.
> The calculations below use the earlier $54.31 reference balance. Re-read the
> current balance from MT5 and recompute sizing before any owner-approved
> verification.

---

## 1. Scope & Checkpoints Covered

This one-time verification clears the three broker-side scalping mission
checkpoints that cannot be proven by observation or simulation alone:

| Checkpoint | Requirement | Pass Criterion |
| --- | --- | --- |
| **Item 8** | Broker-side order lifecycle & reconciliation | Market micro-order submits with mandatory SL, fills on demo broker, post-submit verification confirms deal + hedging ticket, `DefaultReconciler` reports `is_clean=True` with zero discrepancies, and close confirms zero open positions. |
| **Item 9** | Protective SL placed, modified, and confirmed | Initial SL is confirmed on the broker ticket snapshot; `modify_position_sl_tp` tightens the SL; subsequent `positions_get(ticket=...)` snapshot confirms the exact new SL price. |
| **Item 10** | Broker-side emergency flatten (ADR-0007 default) | `ProtectionVerifierAdapter` flags an unprotected state, `EmergencyProtectionController` executes the re-place-then-flatten default, explicit reduce-only `close_position` closes the hedging ticket on the broker, `positions_get()` is empty, and `KillSwitch` transitions to `global_halted=True`. |

---

## 2. Cheapest-Risk Micro-Order Instrument ($54.31 Exness Pro Account)

At **$54.31** balance, the charter's **1% per-trade risk ceiling is $0.5431**.
All sizing is derived from live Exness Pro symbol specs
(`/workspace/mt5/exports/apex_symbols.json`):

| Role | Symbol | Min Lot | Value / Move at 0.01 Lot | Typical Spread Cost | Stop Distance | Max Risk (USD) | % of $54.31 | Availability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Primary** | **`BTCUSD`** | `0.01` | $0.01 per $1.00 move (`point=0.01`) | ~$0.045 (448 pts) | $40.00 | **$0.40** | **0.74%** | **24/7** |
| FX Alt 1 | `USDJPY` | `0.01` | $0.0617 / pip | ~$0.228 (3.7 pips) | 7.0 pips | **$0.43** | **0.80%** | FX market hours |
| FX Alt 2 | `AUDUSD` | `0.01` | $0.1000 / pip | ~$0.090 (0.9 pips) | 4.5 pips | **$0.45** | **0.83%** | FX market hours |

**Recommended test instrument:** `BTCUSD` at `0.01` lot with a `$40.00`
protective stop-loss (**$0.40 risk = 0.74%**, strictly <= 1%). It is the
lowest-cost, widest-stop-headroom symbol on an Exness Pro $54 account and is
tradable 24/7 without holiday/session closures.

---

## 3. Prerequisites & Required Owner Actions

Before starting, ALL of the following must be completed:

### 3.1 Explicit Owner Approval Required
The owner must explicitly approve:
1. Executing this one-time micro-order test (`BTCUSD` `0.01` lot, max risk $0.40) on Exness **DEMO** account `436921728`.
2. Providing an `owner_authorization_ref` string (e.g. `OWNER-DEMO-MICRO-2026-12-31`) for `ExecutionInterlock`.

### 3.2 Manual Owner Steps Inside MetaTrader 5
1. Confirm the MT5 terminal is logged into **Exness-MT5Trial9**, login **`436921728`**, and the window title / Account Info shows **Demo** (`trade_mode == 0`).
2. Switch the MT5 login from the read-only **investor password** to the **demo trading password** (investor credentials cannot place or modify orders).
3. Enable **AlgoTrading** in the MT5 terminal toolbar (green play icon) and verify `Tools -> Options -> Expert Advisors -> Allow algorithmic trading` is checked.
4. Confirm there are **0 open positions** and **0 pending orders** on demo account `436921728`.
5. Confirm the existing read-only shadow bridge on `127.0.0.1:18812` is healthy and untouched:
   ```bash
   /workspace/mt5/bridge/status.sh
   ```

---

## 4. Enablement Steps (Isolated Write Bridge on 127.0.0.1:18813)

The write bridge runs as a **separate process** on `127.0.0.1:18813` and
refuses every write unless all four guards pass live:
1. `APEX_DEMO_ORDERS_ENABLED=1`
2. `account_info().trade_mode == 0` (`ACCOUNT_TRADE_MODE_DEMO`)
3. `account_info().login` in `APEX_MT5_DEMO_ALLOWLIST_LOGINS` (`436921728`)
4. Valid, unexpired HMAC-SHA256 signed `IndependentRiskAuthority` decision

Start the write bridge:
```bash
export APEX_DEMO_ORDERS_ENABLED=1
export APEX_MT5_DEMO_ALLOWLIST_LOGINS=436921728
export APEX_RISK_SIGNING_KEY="<shared-hmac-key-matching-risk-authority>"
export APEX_MT5_WRITE_BRIDGE_PORT=18813

./scripts/start_mt5_demo_write_bridge.sh
```

Verify the bridge responds to `ping` and reports the expected demo account:
```bash
uv run --no-sync python -c '
from apex.execution import Mt5DemoWriteBridgeClient
c = Mt5DemoWriteBridgeClient(host="127.0.0.1", port=18813)
print("ping:", c.ping())
acct = c.account_info()
print("login:", acct["login"], "trade_mode:", acct["trade_mode"], "equity:", acct["equity"])
'
```
Expected: `ping: apex-mt5-demo-write-bridge`, `login: 436921728`, `trade_mode: 0`.
**ABORT immediately** if `trade_mode != 0` or `login != 436921728`.

---

## 5. Verification Steps & Expected Evidence

Construct `Mt5DemoBrokerAdapter` with:
- `ExecutionInterlock(ExecutionSafetyConfig(live_broker_enabled=True, owner_authorization_ref="<owner-ref>"), has_non_readonly_credentials=True)`
- `Mt5DemoAdapterConfig(allowed_logins=frozenset({436921728}))`
- `DemoExecutionCoordinator` backed by `DefaultOrderManagementSystem`, `DefaultReconciler`, `ProtectionVerifierAdapter`, `EmergencyProtectionController`, and `FileKillSwitch`.

### Step A — Checkpoint 8: Broker-Side Order Lifecycle & Reconciliation
1. Fetch live `BTCUSD` tick via `client.symbol_info_tick("BTCUSD")`.
2. Build a signed `OrderIntent` + `RiskDecision` from `IndependentRiskAuthority` for `BTCUSD`, `Side.LONG`, `OrderType.MARKET`, `lots=0.01`, `stop_price = round(ask - 40.0, 2)` (risk = $0.40 <= 1%), `target_price = round(ask + 100.0, 2)` (1:2.5 R:R).
3. Run `adapter.check_order(...)` -> expect `retcode == 0`.
4. Submit via `coordinator.submit_entry(intent, decision)`.
5. Run `coordinator.reconcile_and_verify_protection(...)`.

**Expected evidence (Item 8):**
- Returned `Order` has `status == OrderStatus.FILLED` and non-null numeric `broker_order_id` (hedging ticket).
- `adapter.fetch_fills(order.order_id)` returns >= 1 broker-verified `Fill` with deal ticket ID and fill price.
- `adapter.fetch_open_positions()` returns 1 `Position` with `position_id == broker_order_id` and `lots == 0.01`.
- `reconciliation.report.is_clean is True` and `reconciliation.action is ReconciliationAction.NONE`.
- OMS audit log records `ORDER_CREATED` -> `ORDER_FILLED` with intact hash chain.

### Step B — Checkpoint 9: Protective SL Placed, Modified, and Confirmed
1. Confirm the initial broker snapshot from Step A shows `stop_price == round(ask - 40.0, 2)` and `ProtectionVerifierAdapter` reports `ProtectionStatus.PROTECTED`.
2. Compute a strictly tighter stop `new_sl = round(initial_sl + 5.0, 2)` (monotonic improvement; respects `stops_level`).
3. Sign a modification `(OrderIntent, RiskDecision)` and call `coordinator.modify_protection(ticket_id, stop_price=new_sl, target_price=target_price, intent=mod_intent, decision=mod_decision)`.
4. Re-read `adapter.fetch_open_positions()` independently.

**Expected evidence (Item 9):**
- `modify_protection` returns a broker-verified `Position` with `stop_price == new_sl`.
- Independent `positions_get(ticket=int(ticket_id))` snapshot confirms `sl == new_sl`.
- `ProtectionVerifierAdapter.verify_position(...)` returns `ProtectionStatus.PROTECTED`.

### Step C — Checkpoint 10: Broker-Side Emergency Flatten
1. To prove the broker-side emergency flatten path without leaving an unprotected live position exposed:
   - Exercise `EmergencyProtectionController` on the open micro-position with a simulated exhausted replace budget (`max_replace_attempts=0`, `ProtectionStatus.UNPROTECTED`) so `DemoExecutionCoordinator` immediately triggers `EmergencyAction.FLATTEN_AND_HALT`.
2. Confirm the coordinator issues an explicit `reduce_only=True` `close_position` targeting the exact hedging ticket, and engages `KillSwitch.halt_all(...)`.
3. Verify a subsequent `coordinator.submit_entry(...)` raises `RiskVetoError("...HALTED...")`.

**Expected evidence (Item 10):**
- `DemoEmergencyActionRecord.action == EmergencyAction.FLATTEN_AND_HALT` and `succeeded is True`.
- `adapter.fetch_open_positions()` returns `()` (0 open positions on broker).
- `history_deals_get` shows both the opening deal and the closing deal for the hedging ticket.
- `kill_switch.status().global_halted is True`.
- Follow-up entry attempt raises `RiskVetoError`.

---

## 6. Mandatory Rollback & Cleanup (Run Immediately After Verification)

Execute every step below immediately after capturing the evidence for Items 8–10:

1. **Confirm zero open positions and zero pending orders** on demo `436921728`:
   ```bash
   uv run --no-sync python -c '
   from apex.execution import Mt5DemoWriteBridgeClient
   c = Mt5DemoWriteBridgeClient(host="127.0.0.1", port=18813)
   print("positions:", c.positions_get(), "orders:", c.orders_get())
   '
   ```
2. **Stop the isolated demo write bridge** (port `18813`):
   ```bash
   if [ -f /workspace/mt5/run/demo_write_bridge.pid ]; then
     kill "$(cat /workspace/mt5/run/demo_write_bridge.pid)" || true
     rm -f /workspace/mt5/run/demo_write_bridge.pid
   fi
   ss -tln | grep 18813 || echo "Write bridge stopped cleanly."
   ```
3. **Unset environment flags**:
   ```bash
   unset APEX_DEMO_ORDERS_ENABLED
   unset APEX_MT5_DEMO_ALLOWLIST_LOGINS
   unset APEX_RISK_SIGNING_KEY
   ```
4. **Disable AlgoTrading in MT5** (click the AlgoTrading toolbar button back to red/OFF) and optionally switch MT5 back to the read-only investor password.
5. **Confirm the read-only shadow bridge on `127.0.0.1:18812` is still running and healthy**:
   ```bash
   /workspace/mt5/bridge/status.sh
   ```
6. Archive the captured verification JSON/log evidence under `docs/audits/` or the checkpoint report and present the pass/fail table to the owner before any ongoing demo trading is authorized.

## 7. Execution Record

The runbook was executed once on 2026-12-31. Results, defects found and evidence are in [docs/verification/mt5-demo-micro-order-verification-2026-12-31.md](../verification/mt5-demo-micro-order-verification-2026-12-31.md). Item 9 passed; items 8 and 10 failed. Do not re-run without fresh owner approval.


## 8. Re-runnable driver

The verification sequence is the committed script `scripts/verify_mt5_demo_micro_order.py`, with the single-pass lifecycle in `scripts/mt5_demo_verification_sequence.py`.

Default invocation is read-only and sends no orders:

```bash
uv run --no-sync python scripts/verify_mt5_demo_micro_order.py
```

An order-sending run requires all of `--execute`, `--owner-approval-ref <fresh approval>`, and `APEX_DEMO_ORDERS_ENABLED=1`. The 2026-12-31 approval is used up.

No-retry and duplicate-safe rules:

- `ENTRY_ATTEMPTED` is appended and fsynced to the run ledger before the single entry call. A later invocation that finds that record refuses to send another entry.
- The entry intent id is fixed (`demo-micro-btcusd-entry-1`), so its MT5 comment is stable (`apex:apex-03b3c450868911d5`). If broker history already contains that comment, the driver refuses a new entry.
- Evidence is created with exclusive-create semantics. An existing evidence file for the same run id is never overwritten.
- A failed or unconfirmed entry stops the sequence. The driver does not resubmit.
- AlgoTrading disabled, a non-demo login, or existing positions or orders also refuse the entry.

Driver preflight and step events are appended to the durable order audit log (`order-audit.jsonl` under the state directory) together with OMS, coordinator and broker-call records.

The write bridge is started with `scripts/start_mt5_demo_write_bridge.sh`, which uses `scripts/mt5_demo_write_bridge_launcher.py` because Wine Python ignores `PYTHONPATH`.

Reduce-only closes of an existing ticket are matched by broker ticket and symbol, and they remain allowed while the kill switch, a drawdown halt, or a strategy suspension blocks new entries. A rerun of items 8 and 10 is still not authorized by this change.


## 9. Rerun record

The approved rerun on 2026-12-31 is recorded in [docs/verification/mt5-demo-micro-order-rerun-2026-12-31.md](../verification/mt5-demo-micro-order-rerun-2026-12-31.md). Items 8 and 10 passed. The driver accepts `--entry-intent-id` so an approved rerun can use a new entry comment. A `HISTORICAL_RUN` ledger record does not authorise a repeat of an intent that was already attempted.

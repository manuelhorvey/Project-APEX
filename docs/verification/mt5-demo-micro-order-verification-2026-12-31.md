# MT5 Demo Micro-Order Verification — 31 Dec 2026

One-time run of [the micro-order verification runbook](../runbooks/mt5-demo-micro-order-verification.md)
on Exness **DEMO** account `436921728` (`Exness-MT5Trial9`, Pro, USD), approved by the owner at
09:16 GMT ("Yes, run the one-time BTCUSD 0.01 lot demo test order with the $40 stop").
Owner authorization reference: `owner-approval-2026-12-31T09:16Z-btcusd-0.01-test`.

**Result: item 9 PASS. Items 8 and 10 FAIL** (details below). Exactly one entry order was sent.
All times are GMT (UTC).

## Result summary

| Checkpoint | Verdict | Evidence |
| --- | --- | --- |
| 8 — order lifecycle and reconciliation | **FAIL** (lifecycle OK, reconciliation not provable in-process) | Entry filled and confirmed by deal and hedging ticket, but the write bridge returned an empty `positions_get()` (bug below), so the driver stopped before reconciliation. Reconciliation re-run later was clean, but only after the OMS view was rebuilt from the broker fill. The original OMS audit chain was lost with the first process. |
| 9 — SL placed, tightened, confirmed | **PASS** | Broker SL 50712.61 confirmed on ticket 3600061697; modified to 50717.61 (+5.00, tighter); independent `positions_get(ticket=...)` read back 50717.61; protection `PROTECTED`. |
| 10 — emergency flatten and halt | **FAIL** | `EmergencyProtectionController` chose `FLATTEN_AND_HALT` and the kill switch halted, but the reduce-only close was rejected by the risk authority (`INVALID_STOP`, cause below). The position stayed open. A retry was rejected with `KILL_SWITCH_GLOBAL`. The position was closed afterwards by a separate cleanup close. |

## Pre-flight

- Before the run: login 436921728, `trade_mode=0` (demo), balance $54.31, 0 positions, 0 orders, terminal `trade_allowed=False` (AlgoTrading off).
- AlgoTrading was enabled by adding `[Experts] AllowLiveTrading=1 / Enabled=1` to `common.ini` and restarting the terminal cleanly. After the restart the terminal was not logged in; it was logged back in through the read-only bridge login call. Terminal `trade_allowed` became `True`.
- **Balance anomaly:** at 09:18:03 a deposit of **+$450.00** (`D-trial-USD-f0f4b5d8b0784f`) arrived, not from APEX. Balance was **$504.31** at entry. Planned risk $0.40 was 0.079% of equity.
- The shipped start script could not launch the write bridge under Wine: the embedded Windows Python ignores `PYTHONPATH`, and `apex.risk` imports POSIX-only `fcntl`. It was launched through a small launcher that adds the src path, Windows wheels for pydantic/pyyaml/pydantic-settings, and an `fcntl` shim (`evidence/launch_write_bridge.py`). The bridge code itself was unchanged apart from the fix below.

## Trade record

| Field | Value |
| --- | --- |
| Entry order / position ticket | 3600061697 |
| Entry deal | 3024925252, BUY 0.01 BTCUSD @ **50752.61**, 09:21:33.086 |
| Requested price | 50752.61 (ask); **slippage 0.00** |
| Spread at entry | 4.48 |
| Initial SL / TP on broker | **50712.61** / 50852.61 |
| Risk at initial SL | (50752.61 − 50712.61) × 0.01 = $0.40 |
| Entry round-trip latency (submit + post-submit verification) | 488 ms; broker setup 09:21:32.950, done 09:21:33.086 (136 ms) |
| SL modification | 09:22:43, 50712.61 → **50717.61**, latency 587 ms |
| Close order / deal | 3600066887 / 3024930445, SELL 0.01 @ **50776.77**, 09:23:18.525 (cleanup close, not the emergency path) |
| Close slippage | 0.00 vs bid 50776.77 before send; latency 474 ms |
| Commission / swap / fee | 0.00 / 0.00 / 0.00 |
| Realised P&L | **+$0.24** |
| Retcodes | `order_check` 0 (Done); entry and close filled (orders state 4 = filled) |

## Item 8 detail

- Risk authority approved 0.01 lots (decision `rdec-c41bccee7fa14f27`).
- `adapter.check_order` returned retcode 0.
- `coordinator.submit_entry` returned `FILLED`, `broker_order_id=3600061697`; `fetch_fills` returned deal 3024925252.
- `adapter.fetch_open_positions()` returned `()` although the position was open. The read-only bridge on 18812 showed ticket 3600061697 open with SL 50712.61. Cause: the write bridge called `mt5.positions_get(symbol=None, ticket=None)`, and MetaTrader5 treats explicit `None` filters as matching nothing. Fixed in this PR, with a regression test.
- The driver treated the empty list as unconfirmed and stopped without retrying. No second entry was sent.
- After the fix and a write-bridge restart, reconciliation at 09:22:43 reported `is_clean=True`, 0 discrepancies, action `NONE`, protection `PROTECTED`. The OMS local position was rebuilt from the broker-confirmed fill because the first process had exited. So item 8 is not proven end to end.

## Item 10 detail

- Step C simulated `UNPROTECTED` with `max_replace_attempts=0`. The controller returned `FLATTEN_AND_HALT`; the kill switch went to `global_halted=True`.
- The flatten failed: `Risk authority rejected intent ... INVALID_STOP`. The adapter reports the broker position's `strategy_id` as the MT5 comment (`apex:apex-03b3c450868911d5`), while the close intent carries `demo-micro-test`. `IndependentRiskAuthority._reducing_position` skips positions whose strategy differs, so the reduce-only close was treated as unmatched and rejected.
- Retry at 09:23:04 with the strategy id normalised: rejected `KILL_SWITCH_GLOBAL`, because the authority vetoes every intent, including reduce-only closes, while the global kill switch is halted. The emergency flatten therefore cannot close a position once its own halt is engaged.
- Follow-up entry attempt was blocked: `kill switch is HALTED`.
- Cleanup: the dedicated test kill switch was released at 09:23:18 only to allow a signed reduce-only close of ticket 3600061697 through `coordinator.close_position`, then re-halted. It is left **halted** (`docs/verification/evidence/demo_test_kill_switch.json`). This kill switch is a separate test file; the shadow engine kill switch was not touched (`active: false`).

## Rollback and final state

- 0 open positions, 0 pending orders (checked on both 18813 and 18812).
- Write bridge on 18813 stopped; `APEX_DEMO_ORDERS_ENABLED` unset.
- Original `common.ini` restored (sha256 `0aef596c…9c89`) and `terminal.ini` restored to its clean-stop state; terminal restarted and logged back in. Terminal `trade_allowed=False`.
- Read-only bridge 18812 healthy; shadow heartbeat `OK`, MT5 feed ok at 09:25:20.
- Final account: demo 436921728, balance **$504.55**, equity $504.55.

## Defects found

1. Write bridge `positions_get()` / `orders_get()` passed `None` filters (fixed here).
2. `scripts/start_mt5_demo_write_bridge.sh` cannot start under the Wine embedded Python (`PYTHONPATH` ignored, `fcntl` missing).
3. Emergency flatten close is rejected because broker positions carry the MT5 comment as `strategy_id`.
4. Risk authority vetoes reduce-only closes while the global kill switch is halted, so a flatten after halt cannot execute.
5. The OMS audit log is in-memory only in this wiring, so lifecycle audit evidence is lost when the process exits.

## Evidence files

`docs/verification/evidence/`: driver scripts (saved as `.py.txt` so they stay exactly as run without lint changes), JSON step logs, kill switch state and audit log.
The first driver run's JSON log was overwritten by later steps; its console output is summarised above.

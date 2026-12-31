# MT5 Demo Micro-Order Verification Rerun — 31 Dec 2026

Approved rerun of [the micro-order verification runbook](../runbooks/mt5-demo-micro-order-verification.md) on Exness **DEMO** account `436921728` (`Exness-MT5Trial9`, Pro, USD), after the order-path fixes in #64, #65, #68, #69 and #70. The owner approved one rerun at 09:31 GMT. Owner authorization reference: `owner-chat-2026-12-31T09:31Z-btc-rerun`.

**Result: items 8 and 10 PASS.** Item 9 also passed again. Exactly one entry order was sent, and it was not retried. All times are GMT (UTC).

The first run is recorded in [mt5-demo-micro-order-verification-2026-12-31.md](mt5-demo-micro-order-verification-2026-12-31.md).

## Result summary

| Checkpoint | Verdict | Evidence |
| --- | --- | --- |
| 8 — order lifecycle and reconciliation | **PASS** | Entry filled. Deal `3025011820`, hedging ticket `3600147902`, BUY 0.01 BTCUSD at 50839.35 at 09:51:06. Adapter position read returned that ticket with strategy `demo-micro-test`, mapped from comment `apex:apex-d8c961e9a7c3f575`. `DefaultReconciler` reported `is_clean=true`, action `NONE`. The persistent audit log verified (`ok`, 33 records). Replaying the log up to the close reconstructs ticket 3600147902, LONG 0.01, stop 50804.35. After the close the reconstructed open set is empty, matching the bridge position read. |
| 9 — SL placed, tightened, confirmed | **PASS** | Initial SL 50799.35 (40.00 below the 50839.35 fill). Modified to 50804.35. Independent `positions_get(ticket=3600147902)` read back `sl=50804.35`. |
| 10 — emergency flatten and halt | **PASS** | The dedicated test kill switch was halted before the emergency flatten, while ticket 3600147902 was still open. The reduce-only close named that ticket (`reduce_position_id=3600147902`) and the authority returned `APPROVED`. `FLATTEN_AND_HALT` succeeded: close order `3600147921`, deal `3025011834`, sell 0.01 at 50834.86 at 09:51:07. Bridge and adapter positions were empty afterwards. A follow-up entry decision was `HALTED` with `KILL_SWITCH_GLOBAL`. |

## Trade

| Item | Value |
| --- | --- |
| Entry intent | `demo-micro-btcusd-entry-rerun-0931` |
| Entry comment | `apex:apex-d8c961e9a7c3f575` |
| Entry order / ticket | `3600147902` |
| Entry deal | `3025011820` |
| Fill | BUY 0.01 at 50839.35, 09:51:06 |
| Initial SL / TP | 50799.35 / 50939.35 |
| Modified SL | 50804.35 |
| Close order | `3600147921` |
| Close deal | `3025011834` |
| Close | SELL 0.01 at 50834.86, 09:51:07 |
| Realised P&L | -0.04 USD, commission 0 |
| Balance | 504.55 before, 504.51 after |

## Duplicate guard

The first run was appended to the run ledger as `HISTORICAL_RUN` for intent `demo-micro-btcusd-entry-1` and comment `apex:apex-03b3c450868911d5`. The rerun used a new intent, so that historical comment did not match. The guard still refuses a second `ENTRY_ATTEMPTED` for the same intent, and still refuses an entry whose own comment is already in broker history. `ENTRY_ATTEMPTED` for the rerun intent was written before the entry call.

The rerun also halted the dedicated test kill switch before the emergency flatten, so the close was evaluated while already halted. That is stricter than the first run, where the halt was engaged by the flatten itself and the later retry was vetoed.

## Preflight and cleanup

- The 18812 read bridge accepted connections but did not answer the JSON probe used earlier. RPyC `ping` answered `apex-mt5-bridge`. The bridge process was restarted. The terminal was still logged in to demo 436921728 before the AlgoTrading restart.
- Preflight: `trade_mode=0`, login 436921728, flat, calendar `HEALTHY`.
- AlgoTrading was enabled with `[Experts] AllowLiveTrading=1` and `Enabled=1`, then the terminal was restarted and logged in. `trade_allowed` became true. The 18813 bridge was started with `APEX_DEMO_ORDERS_ENABLED=1`.
- Cleanup: account flat, 0 positions, 0 orders. 18813 stopped. `common.ini` restored to sha256 `0aef596cfa84d0cd0d1750824f1a814528714f28a749f1e50cd48e5e2ed39c89`. After restart and login, 18812 reported `trade_allowed=false`, connected, balance 504.51. Shadow heartbeat later reported overall `OK` and MT5 feed `ok`.

## Evidence files

- [evidence-rerun-20261231T0931Z.json](evidence/rerun-20261231/evidence-rerun-20261231T0931Z.json)
- [order-audit.jsonl](evidence/rerun-20261231/order-audit.jsonl)
- [run-ledger.jsonl](evidence/rerun-20261231/run-ledger.jsonl)
- [demo_test_kill_switch.json](evidence/rerun-20261231/demo_test_kill_switch.json)

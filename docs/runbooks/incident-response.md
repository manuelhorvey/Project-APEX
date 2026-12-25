# Incident Response

General order: **contain** (kill switch or suspension), **preserve evidence**
(copy ledgers, logs, heartbeat), **diagnose**, **recover**, **record**.
Never rewrite ledger history to "fix" an incident.

## Feed outage

Symptoms: `FEED_STALENESS` alarm, `feed_health.<feed>.ok = false`, stale bars.
1. Confirm it is not a weekend/holiday closure (FX/metals). Crypto stale > 2.5x
   the bar duration is always an outage.
2. Decisions for the affected feed are suspended; confirm with
   `uv run apex kill-switch status --shadow-dir /workspace/apex-shadow`.
3. Check network access to the public data source; for MT5 see "Bridge hang".
4. After recovery, review missed bars in the ledger, then resume manually:
   `uv run apex resume <CONFIG_ID> --shadow-dir /workspace/apex-shadow --reason "feed recovered"`.

## Bridge hang

Symptoms: MT5 bridge port is listening but a read probe times out.
1. The MT5 supervisor performs a read-only probe and restarts a hung bridge.
2. If it does not recover, restart the MT5 supervisor (see
   [restart-boot-recovery.md](restart-boot-recovery.md)).
3. The bridge is read-only; never enable order functions to "test" it.

## Breaker trip

Symptoms: rolling 5-day drawdown >= 4% or 20-day >= 6%, or daily drawdown >= 2.5%.
1. These are owner limits enforced by the independent risk authority; new
   entries halt automatically.
2. Do not override. Review the trades that caused the loss and the ledger.
3. Daily halt clears at the next trading-day reset; rolling breakers clear when
   the rolling drawdown recovers. Record the event.

## Kill switch

Engage (halts new entries for every book):
```bash
uv run apex kill-switch engage --shadow-dir /workspace/apex-shadow --reason "<why>"
```
Investigate. Release only after the cause is resolved and recorded:
```bash
uv run apex kill-switch release --shadow-dir /workspace/apex-shadow --reason "<resolution>"
```
A corrupted kill-switch file is treated as ENGAGED (fail closed).

## Ledger mismatch

Symptoms: `verify-ledgers` reports an invalid chain, truncation, rewrite or a
missing ledger.
1. Engage the kill switch.
2. Copy the current ledgers and the anchor gist revisions to an evidence folder.
3. Compare the local ledger with the latest anchored copy
   (`heads_manifest.json` plus ledger copies in the gist).
4. Restore only from an anchored copy, following
   [backup-restore.md](backup-restore.md), and record the restore as an incident.
5. Release the kill switch only after verification passes against all anchors.

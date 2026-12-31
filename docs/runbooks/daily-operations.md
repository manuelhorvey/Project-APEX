# Daily Operations

Cadence: automated health check every 4 hours; operator review daily; summary to
the owner every Monday.

## 1. Service and feed health

```bash
uv run apex status --shadow-dir /workspace/apex-shadow --json
```

- Exit code 0 = healthy. Exit code 1 = a ledger is invalid, the heartbeat or a
  feed is UNHEALTHY, or the kill switch is engaged.
- Heartbeat older than 10 minutes is UNHEALTHY (the engine polls every 60 s).
- Check `feed_health.binance` and `feed_health.mt5`. FX/metals showing no new
  bars over a weekend or on 25 Dec / 1 Jan is expected; crypto is 24/7.

## 2. Ledger integrity and anchors

```bash
uv run apex verify-ledgers --shadow-dir /workspace/apex-shadow --gist
```

This verifies every hash chain and compares it with **every** revision of the
off-box anchor gist. Any `TRUNCATION_DETECTED`, `REWRITE_DETECTED`,
`MISSING_LEDGER` or `INVALID_CHAIN` is an incident: go to
[incident-response.md](incident-response.md#ledger-mismatch).

## 3. Backup / anchor

```bash
uv run apex backup --shadow-dir /workspace/apex-shadow --backend gist
```

The command refuses to anchor if any ledger fails verification.

## 4. Drift against pre-registered forecasts

Review the monitor report for each shadow config. Rules (pre-registered in
`research/live/forecasts/shadow_candidates_p1_p3_forecast.md`):

| Alarm | Severity | Action |
| --- | --- | --- |
| DRAWDOWN_BREACH | CRITICAL | Disable new entries pending review |
| RETURN_DEGRADATION | WARN | Flag; disable if still below p05 at the 60d/90d check |
| TRADE_FREQ_ANOMALY | WARN | Flag; disable if caused by implementation/feed mismatch |
| WIN_RATE_ANOMALY | INFO | Record only |
| FEED_STALENESS | CRITICAL | Suspend decisions for the affected feed |
| LEDGER_INVALID | CRITICAL | Stop that ledger's run and investigate |

Suspensions are lifted only by an explicit manual `apex resume`.

## 5. Record

Note anomalies, actions and the verify-ledgers result in the operations log.

## Economic calendar

Run `apex calendar status` from the `src/apex` checkout to verify that the
economic-calendar snapshot is fresh. If it is stale or missing, new entries are
blocked. See [the calendar runbook](economic-calendar.md).

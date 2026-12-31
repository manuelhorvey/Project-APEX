# APEX Demo Trading Runner — Dry-Run Verification Report (31 Dec 2026)

End-to-end verification of the `exness_pro_demo_8book` runner before any live
demo enablement.

The separate owner-approved BTCUSD micro-order rerun passed checkpoint items
8, 9 and 10 at 09:51 GMT on 31 December 2026
(PR #73, `2d3e1a6`; [rerun report](mt5-demo-micro-order-rerun-2026-12-31.md)).
Continuous demo trading still requires its own owner authorization.
 **No broker orders were sent.** Port `18813` remained stopped
and MT5 terminal `trade_allowed` remained `False` throughout. All times UTC (GMT).

## Dry Run A — Full `broker_mode: demo` Replay Against Fake MT5 Write Bridge

- **Window:** `2026-12-17T04:00Z` to `2026-12-31T04:00Z` (85 H4 cycles, 14 days)
- **Data:** Real Exness historical parquet bars (`/workspace/apex-shadow/bars/parquet/`)
- **Starting equity:** `$504.55` (Exness Pro profile, account allow-list `436921728`)
- **Configuration:** 8 Core books (Asian ORB excluded), equal weight,
  `allow_opposite_symbol_positions: false`, `max_positions_per_symbol: 2`,
  `trade_management_enabled: false`, ADR-0012 3.5% min-lot exception enabled.

### Summary Metrics

| Metric | Value |
| --- | --- |
| Cycles run | 85 |
| Signals emitted | 264 |
| Intents proposed | 33 |
| Orders submitted & filled (fake MT5) | 6 / 6 |
| Hash-chained `order_audit.jsonl` | **VALID** (27 records) |
| Scalping horizon gate | **VETOED** (`QUANT_EVIDENCE_REGISTRY_NO_APPROVED_PAIRS`) |

### Observed Would-Be Orders, Sizing, Risk % and Vetoes

| Timestamp (UTC) | Book | Symbol | Horizon | Side | Lots | Risk ($) | Risk (%) | Verdict / Reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-17 12:00 | `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` | USDJPY | INTRADAY | SHORT | 0.11 | 4.96 | 0.98% | **REJECTED** (`LEVERAGE_EXCEEDED`) |
| 2026-12-18 12:00 | `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` | USDJPY | INTRADAY | LONG | 0.03 | 3.96 | 0.78% | **APPROVED** (filled, SL verified) |
| 2026-12-18 20:00 | `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` | USDJPY | INTRADAY | SHORT | 0.03 | 0.00 | 0.00% | **APPROVED** (`reduce_only=True` exit) |
| 2026-12-20 04:00 | `T09_BTC_D1_CENT` | BTCUSD | SWING | LONG | 0.01 | 16.64 | 3.30% | **APPROVED** (`APPROVED_MIN_LOT_EXCEPTION`) |
| 2026-12-21 00:00 | `T09_BTC_D1_CENT` | BTCUSD | SWING | SHORT | 0.01 | 0.00 | 0.00% | **APPROVED** (`reduce_only=True` exit) |
| 2026-12-21 00:00 | `T09_BTC_D1_CENT` | BTCUSD | SWING | SHORT | 0.01 | 16.08 | 3.25% | **REJECTED** (`MIN_LOT_EXCEPTION_LIMIT_REACHED`) |
| 2026-12-21 04:00 | `T09_BTC_D1_CENT` | BTCUSD | SWING | SHORT | 0.01 | 16.00 | 3.17% | **APPROVED** (`APPROVED_MIN_LOT_EXCEPTION`) |
| 2026-12-21 12:00 | `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` | USDJPY | INTRADAY | SHORT | 0.06 | 4.94 | 0.98% | **REJECTED** (`AGGREGATE_RISK_CAP`) |
| 2026-12-22 12:00 | `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` | USDJPY | INTRADAY | LONG | 0.05 | 4.27 | 0.85% | **REJECTED** (`AGGREGATE_RISK_CAP`) |
| 2026-12-22 20:00 | `T09_BTC_D1_CENT` | BTCUSD | SWING | LONG | 0.01 | 0.00 | 0.00% | **APPROVED** (`reduce_only=True` exit) |

Skipped signals: `T09_BTC_H4_CENT:below_min_lot` (63), `T09_BTC_D1_CENT:below_min_lot` (31, stops > 3.5% cap), `T09_BTC_D1_CENT:position_already_open` (13). After the 2026-12-22 BTCUSD exit realized a local -$9.80 delta against static fake-broker equity, the reconciler raised `EQUITY_DRIFT_WARNING` (1.94%) and engaged the global kill switch as designed.

## Dry Run B — Live Read-Only Data (18812) Routed to Simulated Broker

- **Timestamp:** `2026-12-31T10:00Z` (GMT)
- **Live account read via 18812:** login `436921728`, `trade_mode: 0` (DEMO), equity `$504.51`, `terminal.trade_allowed: false`, port `18813` stopped.
- **Bars ingested:** 480 live bars (`BTCUSD` H4, `NZDJPY` H4, `XAUUSD` H4, `USDJPY` M15).
- **DQ Gate:** `BTCUSD: PASS`, `USDJPY: PASS`; `NZDJPY: BLOCKED (DQ_GAP_OPEN_MARKET)`, `XAUUSD: BLOCKED (DQ_GAP_OPEN_MARKET)` (New Year's Eve holiday session gap).
- **Calendar:** `CALENDAR_HEALTHY`.
- **Signals / Intents / Orders:** `T09_BTC_D1_CENT` emitted flat (`direction: 0`); 0 intents proposed, 0 simulated orders, `reconciliation_ok: true`, `halted: false`.
- **Scalping gate:** `allowed: false` (`QUANT_EVIDENCE_REGISTRY_NO_APPROVED_PAIRS`, sha256 `bab98ff8...a8c73`).

## Defects Caught & Operational Finding

1. **Fixed in this PR:** `ApexPipeline` now syncs local OMS positions on confirmed demo reduce-only closes and emergency `FLATTEN_AND_HALT` actions, and scopes `feed_stale` in protection verification to symbols that actually have open positions (preventing weekend FX/Gold closures from false-triggering emergency flattens on open 24/7 `BTCUSD` positions).
2. **Blocker found at the time, since resolved by the RPyC feed adapter:** `src/apex/runtime/feeds.py` defaults to `apex.brokers.mt5_bridge.MT5ReadOnlyClient` (TCP JSON-RPC), whereas the live read-only bridge on `127.0.0.1:18812` (`/workspace/mt5/bridge/apex_mt5.py`) speaks **RPyC**. Wire an RPyC read-only client adapter into `build_configured_feeds` before unattended `data_source: mt5` demo enablement.

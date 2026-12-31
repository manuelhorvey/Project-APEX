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

## Initial Dry Run B — Live Read-Only Data (18812) Routed to Simulated Broker

- **Timestamp:** `2026-12-31T10:00Z` (GMT)
- **Live account read via 18812:** login `436921728`, `trade_mode: 0` (DEMO), equity `$504.51`, `terminal.trade_allowed: false`, port `18813` stopped.
- **Bars ingested:** 480 live bars (`BTCUSD` H4, `NZDJPY` H4, `XAUUSD` H4, `USDJPY` M15).
- **DQ Gate:** `BTCUSD: PASS`, `USDJPY: PASS`; `NZDJPY: BLOCKED (DQ_GAP_OPEN_MARKET)`, `XAUUSD: BLOCKED (DQ_GAP_OPEN_MARKET)` (historical Christmas closure gaps; see the repeated run below).
- **Calendar:** `CALENDAR_HEALTHY`.
- **Signals / Intents / Orders:** `T09_BTC_D1_CENT` emitted flat (`direction: 0`); 0 intents proposed, 0 simulated orders, `reconciliation_ok: true`, `halted: false`.
- **Scalping gate:** `allowed: false` (`QUANT_EVIDENCE_REGISTRY_NO_APPROVED_PAIRS`, sha256 `bab98ff8...a8c73`).

## Repeated Dry Run B — Built-in RPyC Feed, 15 Minutes

- **Window:** 2026-12-31 10:26:14 to 10:41:14 GMT, 16 cycles at 60-second intervals.
- **Path:** default `build_configured_feeds` RPyC adapter (PR #81) →
  `run_shadow_loop` → `ApexPipeline`, eight-book Exness Pro demo profile,
  `broker_mode: simulated`, separate state directory
  `/workspace/apex-demo-dryrun-b/full/`. The process allowed network connections
  only to `127.0.0.1:18812`.
- **Account:** login 436921728, DEMO, USD; live balance and equity
  `$504.51` in every cycle. The simulated pipeline started at that equity.
- **Data:** 1,800 distinct closed bars per cycle (300 each for BTCUSD D1, H4
  and H1, NZDJPY H4, XAUUSD H4 and USDJPY M15), plus a changing tick for all
  four symbols each cycle. No feed read errors.
- **Data quality:** 6 of 8 books passed in all 16 cycles: the five BTCUSD books
  and USDJPY London ORB M15. NZDJPY H4 and XAUUSD H4 were blocked in all
  16 cycles with `DQ_GAP_OPEN_MARKET`, although their latest bars and ticks
  were current:
  - NZDJPY H4: Thursday 2026-12-24 20:00 → Sunday 2026-12-27 20:00 GMT
    (Christmas closure through the weekend).
  - XAUUSD H4: Thursday 2026-12-24 16:00 → Sunday 2026-12-27 20:00 GMT,
    and Friday 2026-11-27 16:00 → Sunday 2026-11-29 20:00 GMT
    (day after US Thanksgiving; the normal weekend rule starts at Friday 17:00).
  - The gate scans all 300 bars and did not classify these gaps as expected
    closures. It was left fail-closed. These two books will remain blocked
    until the gaps age out of the 300-bar history or the session rules are
    updated.
- **Decisions:** 48 flat signals (16 each from BTCUSD T09 D1, BTCUSD T09 H4 and
  BTCUSD volatility expansion H4). The other healthy books emitted no signal.
  0 order intents, 0 risk decisions, 0 simulated orders and 0 simulated fills.
- **Calendar:** `CALENDAR_HEALTHY` in all cycles. Scalping remained vetoed.
- **Halts:** none. The kill switch stayed off.
- **Reconciliation:** clean in all 16 cycles, 0 discrepancies. The simulated
  broker and the actual demo account both had 0 positions; the actual account
  also had 0 pending orders.
- **Safety:** no broker orders were sent, terminal `trade_allowed` was
  `False` in every cycle, and 18813 remained stopped.

## Defects Caught & Operational Finding

1. **Fixed in this PR:** `ApexPipeline` now syncs local OMS positions on confirmed demo reduce-only closes and emergency `FLATTEN_AND_HALT` actions, and scopes `feed_stale` in protection verification to symbols that actually have open positions (preventing weekend FX/Gold closures from false-triggering emergency flattens on open 24/7 `BTCUSD` positions).
2. **Blocker found at the time, since resolved by the RPyC feed adapter:** `src/apex/runtime/feeds.py` defaults to `apex.brokers.mt5_bridge.MT5ReadOnlyClient` (TCP JSON-RPC), whereas the live read-only bridge on `127.0.0.1:18812` (`/workspace/mt5/bridge/apex_mt5.py`) speaks **RPyC**. Wire an RPyC read-only client adapter into `build_configured_feeds` before unattended `data_source: mt5` demo enablement.

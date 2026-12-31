# Wave 2 Stream 4 — Execution, Simulation (WP-10) & Reconciliation (`exec`)

| Field | Value |
| --- | --- |
| Stream | `exec` (Wave 2 Stream 4) |
| Branch | `feat/apex-exec` |
| Owned packages | `src/apex/execution/**`, `src/apex/simulation/**`, `src/apex/reconciliation/**` |
| Companion report | `docs/engineering/streams/exec-simulation-report.md` |
| Safety invariant | Live/demo broker order execution is **HARD-DISABLED** by `ExecutionInterlock` |

## 1. Implemented Architecture

### `apex.execution` (Layer 6)
- **`verification.py` (`RiskDecisionVerifier`, `sign_risk_decision`, `compute_risk_decision_signature`):** Fail-closed HMAC-SHA256 cryptographic verification binding `RiskDecision` (`decision_id`, `intent_id`, `verdict`, `approved_lots`, `decided_at`) to `OrderIntent` (`strategy_id`, `symbol`, `side`, `order_type`, `lots`). Rejects unapproved, unsigned, tampered, mismatched, oversized, or stale decisions with `RiskVetoError`.
- **`store.py` (`OmsStateStore`, `JsonOmsStateStore`, `InMemoryOmsStateStore`, `build_audit_event`, `verify_audit_chain`):** Atomic JSON persistence (`tmp_path.replace(path)`) of open orders, order history, fills, positions, idempotency maps, and SHA-256 hash-chained `LedgerEvent` audit logs.
- **`oms.py` (`DefaultOrderManagementSystem`, `OmsLifecycleState`, `TrackedOrder`, `generate_client_order_id`):**
  - Accepts ONLY `OrderIntent` + verified approved `RiskDecision`.
  - Deterministic idempotent `client_order_id` per `intent_id` (replays never double-submit to broker).
  - Full 7-state lifecycle (`NEW`, `ACCEPTED`, `PARTIALLY_FILLED`, `FILLED`, `CANCELLED`, `REJECTED`, `EXPIRED`), mapped cleanly onto frozen domain `OrderStatus`.
  - Local `Position` book maintenance (open, scale-in weighted average entry, partial close, full close, flip).
  - Structured logging, correlation IDs, and `MetricsRegistry` counters.
- **`mt5_write_bridge.py` (`Mt5DemoWriteBridgeService`, `Mt5DemoWriteBridgeServer`, `Mt5DemoWriteBridgeClient`):** Separate write-capable MT5 DEMO bridge (default `127.0.0.1:18813`, refuses read-only port `18812`) exposing only `order_send`, `order_check`, `modify_position_sl_tp`, `close_position`, and `cancel_order` plus read-only verification queries. Enforces four live guards on every write: `APEX_DEMO_ORDERS_ENABLED=1`, `account_info.trade_mode == DEMO`, allow-listed login, and a valid, unexpired HMAC-SHA256 signed `IndependentRiskAuthority` decision.
- **`mt5_demo_adapter.py` (`Mt5DemoBrokerAdapter`):** Writable MT5 DEMO broker adapter shipped hard-disabled behind `ExecutionInterlock`. Supports market and pending orders, SL/TP modification, explicit `reduce_only=True` closes, cancellation, MT5 comment idempotency keys, mandatory SL on entries, MT5 retcode classification, partial fills, post-submit broker verification, and hedging-mode per-ticket position tracking. Integrated with `DefaultOrderManagementSystem`, `DefaultReconciler`, `ProtectionVerifierAdapter`, and `EmergencyProtectionController` via `apex.runtime.DemoExecutionCoordinator`.
- **`live_adapter.py` (`Mt5LiveBrokerAdapter`, `ReadOnlyMt5Bridge`):**
  - Defense-in-depth skeleton: (1) calls `ExecutionInterlock.assert_live_allowed()` first — raises `ExecutionInterlockError` in every default path; (2) rejects order operations on read-only MT5 bridges with `BrokerError`; (3) raises `NotImplementedError` in Wave 2 pending explicit owner approval for WP-11 demo paper trading.

### `apex.simulation` (Layer 6 — WP-10)
- **`models.py`:** `PriceBasis` (`MID`/`BID`/`ASK`) with exact parity to `apexbt.costs`, `InstrumentSimSpec`, `SpreadSlippageModel`, `FixedLatencyModel`, `LogNormalLatencyModel`, and `SwapCalculator` (including 7-day symbols like `BTCUSD` with no Wednesday triple-swap double-charging).
- **`simulator.py` (`RealisticExecutionSimulator`):** Deterministic seeded order simulator supporting bar `spread` column or broker profile fallback, bid/ask price basis, slippage + volatility + jitter + weekend-gap multiplier, log-normal latency + adverse drift, multi-bar partial fills, `MARKET`/`LIMIT`/`STOP` orders, and realistic rejections (`min_lot`, `lot_step`, `max_lot`, `stops_level`, `market_closed`, stochastic `reject_rate`).
- **`broker_adapter.py` (`LocalSimulatedBrokerAdapter`):** In-process `SimulatedBrokerAdapter` backed by `RealisticExecutionSimulator`, tracking simulated orders, fills, positions, and equity.

### `apex.reconciliation` (Layer 6)
- **`snapshot.py`:** Strictly read-only `BrokerSnapshotProvider` protocol, `BrokerStateSnapshot`, `StaticBrokerSnapshotProvider`, and `AdapterBrokerSnapshotProvider`.
- **`reconciler.py` (`DefaultReconciler`, `ReconciliationThresholds`, `ReconciliationAction`, `ReconciliationOutcome`):** Compares local OMS positions, open orders, and equity against read-only broker truth; classifies discrepancies (`INFO`/`WARNING`/`CRITICAL`) including ghost positions, missing positions, side/size/price/stop mismatches, unknown/missing/mismatched orders, and tiered equity drift; dispatches `AlertEvent`s and triggers `KillSwitch.halt_all(...)` on critical mismatches.

## 2. Verification & Coverage

- Tests added:
  - `tests/unit/test_execution_oms.py` (unit + failure-mode tests for verifier, OMS, persistence, audit chain, and hard-disabled `Mt5LiveBrokerAdapter`)
  - `tests/unit/test_simulation_engine.py` (unit + parity + failure-mode tests for price basis, spread, slippage, latency, partial fills, rejections, 7-day swaps, determinism, and `LocalSimulatedBrokerAdapter`)
  - `tests/unit/test_reconciliation_engine.py` (unit + failure-mode tests with fabricated position, order, and equity mismatches + halt escalation)
  - `tests/integration/test_exec_sim_recon_pipeline.py` (end-to-end Risk verification -> OMS -> SimulatedBroker -> JSON reload -> Reconciler -> ghost-position HALT)
- Local checks: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, and `uv run pytest --cov=src/apex` all passing with **96.20% branch coverage** across `src/apex`.

## 3. Needs Contract Change (for Director Batching)

No frozen files were modified. One optional minor domain enhancement is noted for future contract batching:
- **`apex.domain.OrderStatus.EXPIRED`:** Currently `OrderStatus` has 6 states (`PENDING`, `SUBMITTED`, `PARTIALLY_FILLED`, `FILLED`, `CANCELLED`, `REJECTED`). `apex.execution` works around this cleanly via `OmsLifecycleState.EXPIRED` (mapping domain `Order.status` to `OrderStatus.CANCELLED` while preserving `EXPIRED` in `TrackedOrder.lifecycle_state` and `ORDER_EXPIRED` audit events). Adding `OrderStatus.EXPIRED` to `src/apex/domain/types.py` in a future director batch would eliminate that mapping.

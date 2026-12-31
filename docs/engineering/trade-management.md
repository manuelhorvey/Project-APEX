# Project APEX — Advanced Trade Management Subsystem

- **Package:** `src/apex/trade_management` (Layer 4, ADR-0007)
- **Simulation Harness:** `src/apex/simulation/trade_management.py` (Layer 6)
- **Research Parity Hook:** `src/apex/trade_management/apexbt_adapter.py` + `research/gate3/harness/src/apexbt/engine.py` (`trade_management_hook=None` default OFF)
- **ADR:** [ADR-0007](../decisions/0007-trade-management.md)

## 1. Architecture & Authority Separation

`apex.trade_management` sits at **Layer 4** (same tier as `apex.portfolio`):
- **Allowed imports:** `domain`, `config`, `observability`, `data`, `brokers`, `governance`, `strategies`, `regimes`.
- **Forbidden imports:** `risk`, `execution`, `reconciliation`, `simulation`, `monitoring`, `cli`.
- **Proposal-only authority:** Rules emit immutable, deterministic, idempotent `ManagementProposal` objects (SHA-256 `proposal_id`). Every proposal must be approved and HMAC-SHA256 signed by an independent modification evaluator before execution. In the runtime pipeline that evaluator is `IndependentRiskAuthority` (`evaluate_modification`, `verify_modification_signature`). The simulation harness and the `apexbt` hook use `ModificationRiskGate` by default and accept an injected `IndependentRiskAuthority`.
- **Broker snapshot truth:** Local state advances **only** when a subsequent broker snapshot confirms the new stop, target, or volume.

## 2. Configuration Reference

### 2.1 `PolicyConfig` & `build_policy_from_config`

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `policy_id` | `str` | `"default"` | Unique policy identifier recorded in audit events |
| `policy_version` | `str` | `"1.0.0"` | Semantic version |
| `min_step_ticks` | `int` | `1` | Minimum stop/target improvement in ticks to avoid churn |
| `min_step_atr_frac` | `float` | `0.0` | Minimum stop improvement as a fraction of ATR |
| `min_modify_interval_seconds` | `float` | `0.0` | Minimum cooldown between consecutive non-close modifications |
| `allow_target_widening` | `bool` | `False` | Default `False`: targets may only tighten or remain unchanged |
| `rules` | `tuple[Mapping, ...]` | `()` | Ordered declarative rule specs |

Supported `type` values in `PolicyConfig.rules`:
`initial_stop`, `breakeven`, `fixed_trail`, `percent_trail`, `atr_trail`, `chandelier`, `swing_trail`, `psar`, `profit_lock`, `partial_close`, `multi_tp`, `dynamic_target`, `time_stop`, `volatility_regime`, `event_risk`.

### 2.2 `EmergencyConfig` (Owner-Approved Default, 2026-12-25)

| Field | Default | Description |
| --- | --- | --- |
| `max_replace_attempts` | `2` | Maximum attempts to re-place a missing/regressed protective stop |
| `replace_timeout_seconds` | `15.0` | Short confirmation window before escalating to flatten + halt |
| `halt_on_unexpected_exposure` | `True` | Halt new entries immediately on any unexpected broker position |

## 3. Formulas & Invariants

Let $E$ be entry price, $S_0$ initial stop, $R = |E - S_0|$ initial risk per unit, $S_c$ confirmed broker stop, $A_t$ causal ATR at bar close $t$, $X_t$ favorable extreme since entry, and $C_t$ best close since entry.

- **Monotonic Stop Invariant:**
  - LONG: $S_{\text{new}} \ge \max(S_0, S_c)$
  - SHORT: $S_{\text{new}} \le \min(S_0, S_c)$
- **Cost-Buffered Break-Even:**
  - LONG: $S_{\text{BE}} = E + c_{\text{rt}} + b_{\text{extra}}$
  - SHORT: $S_{\text{BE}} = E - c_{\text{rt}} - b_{\text{extra}}$
  - where $c_{\text{rt}} \ge 0$ is accrued/expected round-trip cost in price units. Even at cost-buffered break-even, weekend gaps or slippage can still produce a net loss.
- **Fixed-Distance Trail:** $X_t \mp d$ (or $C_t \mp d$)
- **Percentage Trail:** $X_t (1 \mp p)$ for $0 < p < 1$
- **ATR Trail:** $X_t \mp k A_t$ (or $C_t \mp k A_t$)
- **Chandelier Exit ($N, k$):** $\max_{i \in [t-N+1, t]} H_i - k A_t$ (LONG); $\min_{i \in [t-N+1, t]} L_i + k A_t$ (SHORT)
- **Causal Swing / Structure Trail ($L, R_{\text{bars}}, b$):** Latest pivot low/high at index $i \le t - R_{\text{bars}}$ strictly confirmed by $L$ left bars and $R_{\text{bars}}$ right bars, offset by $b$. Optional `require_structure_break=True` requires latest close to break the most recent opposing confirmed pivot.
- **Causal Parabolic SAR:** Wilder recursive update $\text{SAR}_{t} = \text{SAR}_{t-1} + \alpha_{t-1}(\text{EP}_{t-1} - \text{SAR}_{t-1})$ clamped to prior two bars' extremes, strictly on closed bars $\le t$.
- **Profit-Lock Steps:** Given `((trigger_r, lock_r), ...)`, when $\text{MFE}_R \ge \text{trigger}_r$, propose $E \pm \text{lock}_r \cdot R$.
- **Partial Close Lot Normalisation:** Clamped to $[0, \text{confirmed\_lots}]$, floored to `lot_step`, requires closed chunk $\ge \text{min\_lot}$ AND remaining residual either $0$ or $\ge \text{min\_lot}$. Position size can **never** increase.
- **Dynamic Volatility-Scaled Target:** $E \pm k_{\text{base}} A_t \cdot \text{clip}(1 / \text{vol\_ratio}, s_{\min}, s_{\max})$. Tightens/keeps by default (`allow_widening=False`).
- **Broker Distance & Tick Normalisation:** Stops round toward the protective side (`ceil` for LONG, `floor` for SHORT); targets round conservatively (`floor` for LONG, `ceil` for SHORT). Any level within `max(stops_level_price, freeze_level_price)` of the closing-side quote (`bid` for LONG, `ask` for SHORT) is suppressed (`NO_CHANGE`, never loosened).
- **Deterministic Tie-Breaking:** `CLOSE` dominates all other actions (lowest `priority`, then lexicographical `rule_id`). Multiple `MOVE_STOP` proposals merge by most protective valid stop (`max` LONG / `min` SHORT).

## 4. State Machine & Operational Behaviour

States: `PENDING_PROTECTION`, `OPEN_INITIAL`, `BREAKEVEN`, `TRAILING`, `PARTIAL_TAKEN`, `MODIFY_PENDING`, `UNPROTECTED`, `UNVERIFIED`, `EMERGENCY`, `CLOSING`, `CLOSED`.

1. `PositionStateStore` persists all managed positions atomically (`tmp -> fsync -> replace`) with a SHA-256 checksum. Tampered or corrupted state raises `StateCorruptionError` (fail closed).
2. `ProtectionVerifierAdapter` inspects every broker snapshot. A broker position with `stop_price <= 0`, `None`, or non-finite is classified `UNPROTECTED` (closing the Phase 1 reconciler gap). Missing broker positions adopt `CLOSED`; unknown broker positions trigger `UNEXPECTED`.
3. `EmergencyProtectionController` implements the owner-approved default:
   - Attempt to re-place the protective stop up to `max_replace_attempts` within `replace_timeout_seconds`.
   - If not confirmed via broker snapshot (or broker disconnected / feed stale / unexpected exposure), emit a `CLOSE` flatten proposal through the risk gate, set `halt_new_entries=True`, and emit `CRITICAL` alerts + ledger audit events.
4. The modification evaluator (`IndependentRiskAuthority.evaluate_modification`, same checks as `ModificationRiskGate`) blocks non-protective modifications (`MOVE_TARGET`, `PARTIAL_CLOSE`) when `halted` or `daily_loss_limit_reached`, while **always** permitting protective `MOVE_STOP` and `CLOSE`.

## 5. Assumptions, Limitations & Known Risks

- **Paper / Simulated Only:** Live broker execution remains hard-disabled by `ExecutionInterlock`. Broker-side stop placement and emergency flattening are verified against `TradeManagedSimulatedBroker` and failure-injection tests, not against a live MT5 account.
- **Gap & Slippage Risk:** Server-side stops and cost-buffered break-even stops do not guarantee fill price across weekend gaps, liquidity vacuums, or flash events.
- **Economic Calendar Feed:** `EventRiskRule` and `EconomicCalendarProvider` remain available with `StaticCalendarProvider` / `NullCalendarProvider` for tests and replay. The runtime and scalping layers use the shared local snapshot by default; `apex calendar refresh` downloads the public ForexFactory weekly export. See [economic calendar](economic-calendar.md).
- **Domain Promotion (done 2026-12-31):** The shared contract types (`ManagementAction`, `PositionMgmtState`, `ProtectionStatus`, `EmergencyAction`, `BrokerSpecView`, `QuoteView`, `BrokerPositionView`, `ManagedPosition`, `MarketView`, `EventRiskWindow`, `EconomicCalendarProvider`, `NullCalendarProvider`, `StaticCalendarProvider`, `ManagementProposal`, `ModificationDecision`, `TradeManagementAuditEvent`, `make_proposal_id`) are defined in `apex.domain.trade_management` and re-exported unchanged from `apex.trade_management.types`. `ManagementContext` stays in `apex.trade_management.types` because it references `RegimeState` from `apex.regimes`, which the domain layer may not import.
- **Empirical Evidence Gate:** Implementing a rule does not imply it improves net risk-adjusted return. Every mechanism must pass Phase 3 quantitative evaluation (walk-forward, realistic costs, multiple-testing controls) before enabling on any shadow or paper strategy.

## 6. Empirical evaluation status (2026-12-31)

The canonical Phase 3 evaluation is recorded in
`research/trade_management/reconciliation/RESULTS.md`, with the reconciliation
of the two 162-run designs in
`research/trade_management/reconciliation/RECONCILIATION.md`. It evaluates the
production rules at documented defaults on the 9 shadow candidates through the
`apexbt` hook, with 4 walk-forward folds on development data, corrected WP-07
costs and observed spreads. No rule beat the initial-stop baseline under the
adoption screen, so `trade_management_enabled` remains default `False`.

## 7. Modification risk routing (2026-12-31)

- The modification checks and `ModificationRiskGate` are defined in
  `apex.domain.trade_management_modification`; the invariant helpers are in
  `apex.domain.trade_management_invariants`. `apex.trade_management.protection`
  and `apex.trade_management.invariants` re-export them unchanged.
- `IndependentRiskAuthority.evaluate_modification` delegates to a
  `ModificationRiskGate` keyed with the authority signing key, so decisions and
  signatures are identical to the former gate with the same key. The
  `halted` flag is still supplied by the caller; the method does not read the
  kill switch itself.
- `PipelineTradeManager` uses the injected authority. The runtime pipeline
  injects its in-process `IndependentRiskAuthority`. When `risk.mode == "ipc"`,
  the remote authority has no modification RPC, so the pipeline injects a
  separate local `IndependentRiskAuthority` built with the pipeline signing
  key, broker profile and kill switch.
- If no authority is injected, `PipelineTradeManager`,
  `TradeManagedSimulatedBroker` and `ApexBtTradeManagementHook` fall back to
  `ModificationRiskGate` (the hook and the simulation package cannot both be
  assumed to hold an authority; the hook lives in `apex.trade_management`,
  which may not import `apex.risk`).

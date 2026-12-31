# Project APEX — Trade-Management Technical Design (Phase 1, Deliverable C)

Status: design only. Nothing implemented, committed or pushed. Interface sketch: `design_stubs.py` (not committed anywhere).
Inputs: brief §§8–12, ADR-0005 layering, `docs/engineering/standards.md`, audit findings (`audit.md`), research (`research.md`).

## 1. Goals and non-goals
- Manage every open position from entry to close through explicit, deterministic, causal policies, with a valid **NO CHANGE** outcome.
- Every change to protection or size is a *proposal*; the independent risk authority approves, resizes or rejects it; execution applies it; protection is confirmed only from broker state.
- Never widen a stop beyond the initial risk; never remove a stop without a confirmed replacement; never assume a requested stop exists.
- Research and production must evaluate a policy identically (parity).
- Non-goals for this phase: live execution, broker access, changing owner risk limits (1% / 2% / 2.5% / 4% / 6% / 1:2.5 stay as they are), changing pinned shadow strategy code or its pre-registered forecasts.

## 2. Placement in the architecture
New subpackage **`apex.trade_management`** at **Layer 4** (same tier as `apex.portfolio`):
- may import L0–L3: `domain`, `config`, `observability`, `data`, `brokers` (specs: tick size, stops/freeze level, lot step), `governance`, `strategies` (metadata only), `regimes` (causal `RegimeState`).
- must **not** import `apex.risk`, `apex.execution`, `apex.reconciliation`, `apex.simulation`, `apex.cli`. It produces proposals; it never approves or sends anything.
- `apex.risk` (L5) gains a modification-evaluation entry point. To avoid risk importing L4, the proposal/decision dataclasses live in **`apex.domain`** (L0) — a small prerequisite contract PR, since shared foundation files are frozen during parallel streams. Alternative if domain must stay frozen: define them in `apex.risk.interfaces` and let trade_management import `apex.risk.interfaces` only (data types, no authority), which needs an ADR-0005 amendment. Recommended: domain.
- `apex.execution` (L6) gains modify-protection / partial-close / close operations that accept only a verified signed modification decision.
- `apex.reconciliation` (L6) gains per-position protection verification.
- `tests/unit/test_architecture_boundaries.py::ALLOWED_IMPORTS` must register `trade_management`, and `risk`/`execution`/`reconciliation` allowances updated. Today an unregistered subpackage fails `test_all_subpackages_registered_in_boundary_map`.

Flow per closed bar (and on broker events):
```
strategy Signal -> portfolio OrderIntent -> risk.evaluate -> execution (entry, initial SL/TP attached server-side)
closed bar / broker event
  -> reconciliation: broker snapshot -> ProtectionStatus per position
  -> trade_management.evaluate(position_state, market_view, regime, protection) -> [ManagementProposal] or NO_CHANGE
  -> risk.evaluate_modification(proposal, verified position, protection) -> signed ModificationDecision
  -> execution.apply_modification(proposal, decision) -> broker ack (not yet trusted)
  -> reconciliation confirms new SL/TP/volume from broker snapshot -> state machine advances
  -> ledger event (original, proposed, approved, broker result, confirmed state, reason, timestamps)
```

## 3. Core concepts

### 3.1 Position management state (per position, keyed by broker position id / OMS position id, never by strategy-internal state — see audit TM-D6)
Fields: position id, strategy id, symbol, side, initial lots, current lots (confirmed), entry price (confirmed fill), initial stop, initial target, initial risk per unit R = |entry − initial stop|, current confirmed stop, current confirmed target, pending modification (id, requested values, sent_at), best favourable price (high for long / low for short) and best close, MFE/MAE in R, bars held, partial exits done, accrued costs estimate, protection status, state.

### 3.2 States
| State | Meaning |
| --- | --- |
| `PENDING_PROTECTION` | Entry filled; initial SL not yet confirmed on broker snapshot. |
| `OPEN_INITIAL` | Initial SL (and optional TP) confirmed. |
| `BREAKEVEN` | Confirmed stop at nominal or cost-buffered break-even. |
| `TRAILING` | Confirmed stop beyond break-even, managed by a trailing rule. |
| `PARTIAL_TAKEN` | At least one partial close confirmed; remainder keeps its protection state (sub-state flag + protection level). |
| `MODIFY_PENDING` | A modification was sent; awaiting broker confirmation. Previous confirmed stop remains the trusted protection until confirmed. |
| `UNPROTECTED` | Broker snapshot shows no SL, or SL worse than the last confirmed SL. |
| `UNVERIFIED` | Broker state cannot be read (disconnect, stale snapshot) or disagrees with local state. |
| `EMERGENCY` | Risk authority emergency response in progress. |
| `CLOSING` | Full close requested, not yet confirmed. |
| `CLOSED` | Broker confirms no position; exit reason recorded. |

### 3.3 Transitions
- `PENDING_PROTECTION → OPEN_INITIAL` when snapshot shows SL equal to approved initial stop (within tick tolerance). `PENDING_PROTECTION → UNPROTECTED` if no SL after confirmation timeout.
- `OPEN_INITIAL → BREAKEVEN` on confirmed BE modification; `OPEN_INITIAL/BREAKEVEN → TRAILING` on confirmed trailing modification that is beyond BE.
- any protected state `→ PARTIAL_TAKEN` on confirmed partial close (volume reduced on broker).
- protected state `→ MODIFY_PENDING` on send; `MODIFY_PENDING → previous/new state` on confirmation; `MODIFY_PENDING → protected previous state` on rejection (old stop still confirmed present); `MODIFY_PENDING → UNVERIFIED` on timeout/disconnect.
- any `→ UNPROTECTED` / `UNVERIFIED` from protection verification; both `→ EMERGENCY` by risk authority; `EMERGENCY → CLOSING/CLOSED` or `→ OPEN_*` only after protection is re-confirmed.
- any `→ CLOSING → CLOSED` on strategy exit, stop/target hit, time/session exit, emergency close, or external close detected by reconciliation.
- `CLOSED` if broker reports position gone while local thinks open (external close / stop hit): adopt broker truth, record reason from deal history when available.

Monotonic protection invariant: for a long, confirmed stop is non-decreasing; for a short, non-increasing. Enforced in trade_management (proposal filter), risk (validation) and reconciliation (detect broker-side regression).

## 4. Policy engine

`TradeManagementPolicy` (Protocol): given a `ManagementContext` (position state, causal market view up to the closed bar, regime, spread/quote, broker spec, portfolio risk snapshot, protection status), returns a list of `ManagementProposal`s or an empty list (NO CHANGE).

A policy is a composition of **rules**. Each rule is a pure, deterministic, causal component:

| Rule family | Components | Output |
| --- | --- | --- |
| Activation | `RMultipleActivation(k)`, `AtrMoveActivation(k)`, `StructureActivation`, `AfterPartialActivation` | boolean gate |
| Break-even | `BreakEvenStop(activation, buffer=nominal/cost_buffered)` | MOVE_STOP |
| Trailing | `FixedDistanceTrail`, `AtrTrail(period, k, anchor=close/extreme)`, `ChandelierTrail(n, k)`, `SwingTrail(pivot_left, pivot_right, buffer)`, `PercentTrail`, `SarTrail(step, max)`, `ProfitLockTrail(steps)` | MOVE_STOP |
| Profit taking | `PartialExit(activation, fraction)`, `MultiTargetLadder(levels)` | PARTIAL_CLOSE |
| Targets | `DynamicTarget(rule)` — may only tighten or keep; widening requires a separately validated policy flag, default forbidden | MOVE_TARGET |
| Time/condition | `MaxBarsExit`, `SessionEndExit`, `WeekendExit`, `StaleExit`, `VolatilityShockExit`, `RegimeInvalidationExit` | CLOSE |

Composition rules:
1. Evaluate all rules on the same snapshot; collect proposals.
2. Close proposals dominate modification proposals.
3. Stop proposals are merged by **most protective valid stop** (max for long, min for short), then clamped so the stop never loosens relative to the confirmed stop and never goes beyond the initial stop on the loss side.
4. Normalise to tick size (round toward the protective side only if it does not loosen; otherwise to nearest valid tick that does not loosen), check broker stops level and freeze level against the current closing-side quote; if invalid, emit NO CHANGE with reason `BROKER_DISTANCE` (do not push the stop further away).
5. Suppress modifications smaller than `min_step` (ticks or fraction of ATR) and within `min_modify_interval` to avoid churn.
6. If nothing survives, NO CHANGE.

Causality: rules see only closed bars ≤ t. A modification decided at close t is applied before bar t+1 and can trigger during bar t+1. Swing pivots are confirmed only after `pivot_right` later bars have closed.

Break-even levels:
- Nominal BE = entry price.
- Cost-buffered BE (long) = entry + (entry-side adverse cost + expected exit adverse cost + commission per unit + accrued swap if negative + conversion) expressed in price units; short symmetric. Costs come from the same cost model as `apexbt.costs` / `apex.simulation.models` so research and production agree. Even at cost-buffered BE, gaps and slippage can cause a net loss; the ledger records realised result.

## 5. Interfaces to portfolio, risk and execution

### 5.1 Proposals (domain types)
`ManagementProposal`: proposal_id (deterministic hash of position id, bar timestamp, rule id, requested values → idempotent), position_id, strategy_id, symbol, action ∈ {MOVE_STOP, MOVE_TARGET, PARTIAL_CLOSE, CLOSE, NO_CHANGE}, requested_stop, requested_target, close_lots, reason_code, rule_id, policy_id, policy_version, decided_at (bar close), based_on_confirmed_stop, correlation_id.

### 5.2 Risk authority
New method `RiskAuthority.evaluate_modification(proposal, position_view, protection, portfolio_state) -> ModificationDecision`:
- Reject MOVE_STOP that loosens the confirmed stop, or that is worse than the initial stop.
- Allow stops on the profit side of entry (unlike entry validation, audit TM-D5). Do not apply the entry 1:2.5 R:R rule to modifications.
- Check stops/freeze level vs current quote; reject stale proposals (older than one bar) and duplicates (same proposal_id already decided → return the stored decision).
- PARTIAL_CLOSE: validate close_lots on lot step, ≥ min lot, remaining ≥ min lot (else convert to CLOSE or reject per policy), never increases exposure.
- CLOSE is risk-reducing: allowed even when halted, unless it would increase exposure.
- Emergency override: if protection is UNPROTECTED/UNVERIFIED or daily/rolling limits are hit, risk may replace the policy's proposal with its emergency action.
- Kill switch / suspension respected.
- Signs `ModificationDecision` with HMAC-SHA256 over authority_id, decision_id, proposal_id, position_id, action, approved_stop, approved_target, approved_close_lots, verdict, decided_at, reasons — binding the decision to the exact modification, analogous to `sign_decision` for entries.

### 5.3 Execution
Extend OMS/adapter (simulated only in this programme stage): `modify_position_protection(position_id, sl, tp, decision)`, `close_position_partial(position_id, lots, decision)`, `close_position(position_id, decision)`. Each verifies the signature and binding, uses proposal_id as idempotency key, records the broker acknowledgement, and **does not** update the confirmed stop; confirmation comes only from reconciliation. `Mt5LiveBrokerAdapter` stays hard-disabled behind `ExecutionInterlock`; the read-only bridge continues to reject order functions.

### 5.4 Portfolio
Portfolio construction continues to own entries and strategy exits. Strategy flat/opposite exits become CLOSE proposals with priority over TM modifications. Aggregate open risk after a stop tightening is recomputed from the confirmed stop (tightening can only reduce open risk).

## 6. Broker-side protection verification
- Protective SL/TP are expected to be held **server-side** by MT5 once confirmed. Local/terminal-side trailing is not relied upon.
- After every entry, modification, partial close, reconnect and restart, and periodically, fetch a read-only broker snapshot (`positions_get` is on the read-only whitelist) and compare **per broker position id**: SL present and > 0, SL equals last confirmed/approved SL within tick tolerance, SL not worse than last confirmed, volume equals expected after partials, TP as expected.
- Status: `PROTECTED`, `PROTECTED_MISMATCH` (SL differs but not worse), `UNPROTECTED` (no SL or worse SL), `UNVERIFIED` (snapshot unavailable/stale), `MISSING` (position gone), `UNEXPECTED` (unknown position).
- Fixes required in existing reconciler (exec stream, merged to develop in PR #18): flag broker SL = 0 as UNPROTECTED (TM-D1); compare per position, not aggregated by symbol (TM-D2); treat missing protection as CRITICAL (TM-D3); never substitute fill price for a missing stop (TM-D4).
- Hedging vs netting: the Exness Pro snapshot reports `margin_mode = hedging`, so positions are per ticket; netting accounts must map by symbol and net side. Design keys on broker position id where available.

## 7. Emergency response (owned by risk authority; parameters are operational, not changes to owner loss limits)
Proposed default, needing owner acknowledgement before any demo use:
1. UNPROTECTED and broker reachable: one attempt to (re)attach the last confirmed stop if valid under stops/freeze rules; if not confirmed on the next snapshot → close the position.
2. UNVERIFIED (cannot read broker state): block all new entries and modifications for the affected symbol/book, alert CRITICAL, retry snapshot with backoff; if unverified beyond `unverified_timeout` and broker reachable for closing → close; if not reachable → keep alerting, escalate to owner (cannot act safely).
3. Unexpected exposure: halt new entries, alert, do not auto-close positions APEX did not open without owner decision (the owner trades the demo manually).
4. Daily/rolling loss limits: existing behaviour (halt entries; flatten only if configured).

## 8. Failure handling (brief §12)

| Scenario | Detection | Safe response | Log / alert |
| --- | --- | --- | --- |
| Stop modification rejected | Broker reject code; next snapshot shows old SL | Keep previous confirmed stop as protection; state returns to previous; retry at most `max_retries` on later bars if still valid; if old SL absent → UNPROTECTED → emergency | `TM_MODIFY_REJECTED`, WARNING |
| Stop modification delayed | No confirmation within `modify_timeout` | Stay MODIFY_PENDING; trusted stop = previous confirmed; no duplicate send (idempotent id); on timeout → verify via snapshot | `TM_MODIFY_DELAYED`, WARNING |
| Position closed externally | Snapshot lacks position | Mark CLOSED (external), cancel pending modifications, reconcile P&L from deals | `TM_EXTERNAL_CLOSE`, INFO/WARNING |
| Broker disconnected | Snapshot/quote failures | UNVERIFIED; block entries/modifications; retry with backoff; emergency rules §7 | CRITICAL |
| Terminal restarted | Supervisor/health check; reconnect | On reconnect run full reconciliation before any TM action; rebuild state from broker snapshot + persisted TM state; persisted state integrity checked | WARNING/CRITICAL |
| Data feed stale | Data-quality gate (fail-closed) | NO CHANGE from market-driven rules; protective broker stops remain; time-based exits deferred until data fresh unless risk decides otherwise | `DQ_*`, WARNING |
| Price gaps through stop | Fill beyond stop / stop_gap | Accept broker fill; record gap loss; never assume stop price | INFO |
| Spread suddenly expands | Spread vs rolling median threshold | Defer tightening modifications that would fall inside spread/stop distance; do not loosen; evaluate spread-triggered stop-outs on correct quote side | WARNING |
| Partial closure fails | Reject or volume unchanged on snapshot | Keep previous lots and protection; recompute remaining risk from confirmed volume; retry policy-limited | WARNING |
| Internal state differs from broker | Reconciliation mismatch | Broker is truth for existence, volume, SL/TP; adopt broker values if protective; if broker worse/unprotected → emergency | CRITICAL if protection affected |
| Unexpected position exposure | Broker position unknown locally | Halt entries for symbol, alert; owner decision for manual trades | CRITICAL |
| Daily loss limit reached | Risk daily DD tracker | Existing halt of new entries; TM may still tighten/close (risk-reducing); flatten only per existing config | per risk |

All events go to the hash-chained ledger with correlation id, original stop, new stop, reason, timestamps, broker result and confirmed state.

## 9. Configuration schema (Pydantic v2, `schema_version`)
```yaml
schema_version: 1
trade_management:
  enabled: false            # default off: baseline behaviour unchanged
  policies:
    P1_XAUUSD_T09_H4_CENT:
      policy_id: xau_ratchet_atr
      version: 1.0.0
      rules:
        - type: atr_trail
          atr_period: 14
          k: 2.0
          anchor: close      # mirrors existing close-based trail, but as a ratcheting stop
      min_step_ticks: 1
      min_modify_interval_bars: 1
    P1_NZDJPY_SQZ_H4_STD:
      policy_id: nzd_be_cost
      rules:
        - type: breakeven
          activation: {type: r_multiple, k: 1.0}
          buffer: cost_buffered
  protection:
    confirm_timeout_s: 30
    modify_timeout_s: 30
    unverified_timeout_s: 120
    max_retries: 2
    snapshot_max_age_s: 10
  partials:
    allow_convert_to_full_close_if_remainder_below_min: true
```
Validation: unknown rule types rejected; k > 0; fractions in (0, 1); policy bound to strategy id and version; config hash recorded in ledger and governance registry. Enabling any non-baseline policy for shadow/paper requires governance transition with evidence.

## 10. Backtest integration and parity
- Add an optional hook to `apexbt.engine.BacktestEngine` (and the `apexlive` shadow engine) : `trade_manager: TradeManagementHook | None = None`. When `None`, the engine path is byte-for-byte unchanged (regression: all existing results and parity tests reproduce).
- Hook timing per bar t: (1) at open, apply modifications approved at close t−1; (2) process pending entries; (3) intrabar stop/target checks using the **current** stop/target, stop-first if both touched, gap fills at open; (4) at close, update MFE/MAE and call the policy; proposals pass through the same risk modification checks; approved modifications become pending for t+1.
- Partial closes realise P&L on the closed fraction with the same cost functions; remaining lots keep protection.
- The production `apex.trade_management` rules are the single implementation; the harness hook calls them through a thin adapter (or the rules are parity-tested against a harness copy). Parity test: identical trades, exits, stop histories and equity for harness vs production policy runner on shared fixtures, for baseline and each policy.
- Record per trade: MFE, MAE (in R), stop-adjustment history, premature-exit flag (baseline would have won / reached target after the managed exit), exit reason.
- Intrabar data: with OHLC only, the order of high/low is unknown; use lower-timeframe bars (M15 for H4/H1 where available) as a sensitivity check.

## 11. Quantitative evaluation plan (brief §11)

### 11.1 Variants per candidate (pre-declared)
1. Baseline: original strategy, no advanced TM (hook off).
2. Break-even only: cost-buffered BE at +1.0R (sensitivity +0.5R, +1.5R).
3. Trailing only: ATR trail k ∈ {2.0, 3.0} from best extreme (Chandelier-style); for XAU T09 and BTC ROC also the ratcheting version of their existing close-based trail.
4. Partial profit only: 50% at +1.5R, remainder unchanged (only where lot size permits).
5. Dynamic TP only: volatility-scaled target (target = m·ATR at entry, m ∈ {2.5, 4} in R terms) or removal of fixed target in favour of trail — declared per candidate.
6. BE + trailing.
7. BE + partial.
8. Combined: BE + trail + time stop for stale trades.
9. Regime-aware: trail width / BE activation conditional on causal regime label (e.g. wider trail in TRENDING_HIGH_VOL, no BE in TRENDING).
Candidate-specific pruning (from research): trend candidates (BTC T09, XAU, ROC) prioritise 3/6/9; target/session candidates (NZDJPY, USDJPY ORBs) prioritise 2/4/7 plus time stop; VOLEXP prioritises time-stop sensitivity.

### 11.2 Grids and trial counting
- Small pre-declared grids: BE activation {0.5, 1.0, 1.5}R; ATR trail k {2.0, 2.5, 3.0}; Chandelier n {22} k {3.0}; partial fraction {0.5}; time stop relative to candidate horizon. Count every (candidate × variant × grid point × cost scenario reported as selection) in the trials ledger for DSR; PBO via CSCV across the variant matrix per candidate. No grid expansion after seeing results without logging it as new trials.

### 11.3 Metrics
Net expectancy, net profit, profit factor, Sharpe, Sortino, max drawdown, drawdown duration, average win/loss, win rate, average R, **MFE capture** (realised R / MFE R for trades with MFE > 0), **MAE reduction** vs baseline, stop-out frequency, **premature-exit frequency** (managed exit closed a trade that baseline later closed better by > threshold), trade duration, transaction costs, slippage, turnover, modification count per trade, unprotected-time (sim), plus paired difference vs baseline with stationary-bootstrap CI.

### 11.4 Protocol
- Development period only (≤ 2024-12-31). Walk-forward: anchored or rolling folds as in existing `run_walk_forward`; parameters chosen **in-sample only** per fold, evaluated out-of-fold; compare fold-selected TM vs baseline out-of-fold.
- Rolling-window evaluation of paired differences.
- Realistic costs: corrected WP-07 cost model, Exness profile specs, swap; cost stress ×1.5 and ×2 (`run_cost_sensitivity`), plus extra stop slippage.
- Monte Carlo: trade resampling / stationary bootstrap of daily returns (`monte_carlo_trade_resampling`, `bootstrap_sharpe_ci`).
- Multiple testing: DSR with total trials, White RC / Hansen SPA of variants vs baseline, CSCV PBO.
- Regime splits: causal regime labels (trend/range × vol, stress) — report per regime, no regime-specific selection after the fact.
- Parameter sensitivity neighbourhood: reject knife-edge improvements.
- Holdout 2025+: already viewed → contaminated; report only as consistency check, never as independent evidence. True out-of-sample evidence comes from forward shadow after the policy is locked and committed.
- Acceptance (proposed, to pre-register): adopt a TM policy only if out-of-fold paired improvement in net risk-adjusted return is positive with bootstrap CI excluding zero **or** drawdown/tail metrics improve materially without loss of net expectancy beyond a pre-set tolerance, survives ×2 costs, is not knife-edge, and does not increase premature exits beyond a pre-set bound. Otherwise keep baseline.

## 12. Testing plan for implementation phase
- Unit: each rule (long/short symmetry, tick rounding, monotonicity, NO CHANGE), BE cost buffer, partial lot rounding.
- Property-based: confirmed stop never loosens; stop never worse than initial; proposals idempotent; deterministic given inputs.
- Integration: policy → risk modification → simulated execution → reconciliation confirmation; harness vs production parity.
- Failure injection: every §8 scenario on the simulated broker, including broker SL removed, delayed ack, duplicate requests, restart with persisted state.
- Regression: hook off reproduces all existing results exactly; pinned shadow code hashes unchanged.

## 13. Open decisions for the owner
1. Approve adding `apex.trade_management` to ADR-0005 layer map and proposal types to `apex.domain`.
2. Acknowledge the emergency-response defaults in §7 before any demo use.
3. Approve pushing trade-management work to GitHub (currently local only, per the brief).

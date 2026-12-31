# Stream: Trade Management (`feat/apex-trade-management`)

- **Owner-approved:** commits, push, PR, merge into `develop` (2026-12-25)
- **Emergency default:** re-place protective stop; if unconfirmed within short timeout/attempts, flatten via risk authority and halt new entries
- **Safety:** `ExecutionInterlock` hard-disabled; no broker access; account risk limits unchanged

## Checklist
- [x] Step 1: ADR-0007, ADR-0005 boundary map update, `hypothesis` dev dep, stream tracker
- [x] Step 2: `src/apex/trade_management` core types, invariants, rules, composite policy
- [x] Step 3: Per-position state machine, persistence, protection verification & emergency controller
- [x] Step 4: Simulation integration (`apex.simulation.trade_management`) + `apexbt` parity adapter (default OFF)
- [x] Step 5: Unit, property-based, integration, regression, and failure-injection tests (coverage >= 90%, ruff/mypy strict)
- [x] Step 6: Documentation (`docs/engineering/trade-management.md` + runbook section)
- [x] Step 7: Merge `origin/develop`, full CI checks, open PR, merge into `develop`

## Section note for the operational handbook (2026-12-31)

For the handbook agent to link from `docs/handbook/`:

- Trade management is implemented and tested, and it is **off by default**
  (`trade_management_enabled: false`).
- The canonical Phase 3 evaluation
  (`research/trade_management/reconciliation/RESULTS.md`) found no
  trade-management rule that beat the baseline of the initial stop only under
  the adoption screen (4 walk-forward folds on development data, corrected
  WP-07 costs, paired bootstrap, DSR at N=324 and N=42,338). The
  recommendation is to keep it off by default for every candidate.
- `event_risk` was evaluated with no calendar attached to the `apexbt` hook,
  so it was a no-op there; the result says nothing about event-risk exits with
  the default economic calendar.
- The two earlier 162-run designs and why the canonical study was chosen are
  described in `research/trade_management/reconciliation/RECONCILIATION.md`.
  The original design and plan are in
  `research/trade_management/preregistration/`.
- Update 2026-12-31: shared trade-management contract types moved to
  `apex.domain.trade_management`; `apex.trade_management.types` re-exports
  them unchanged. `ManagementContext` stays in `apex.trade_management.types`.
- Update 2026-12-31: runtime modification decisions are evaluated by
  `IndependentRiskAuthority.evaluate_modification`. With `risk.mode == "ipc"`
  the pipeline uses a separate local `IndependentRiskAuthority` with the
  pipeline signing key, because the IPC authority has no modification RPC.
  Simulation and the `apexbt` hook default to `ModificationRiskGate` and accept
  an injected authority. Gate and invariant code now lives in `apex.domain`
  and is re-exported from `apex.trade_management`.
- Update 2026-12-31: follow-up for `event_risk` and `time_stop` pre-registered in [`research/trade_management/followup_event_time/PREREGISTRATION.md`](../../../research/trade_management/followup_event_time/PREREGISTRATION.md).
- Update 2026-12-31: follow-up results for `event_risk` and `time_stop` are in [`research/trade_management/followup_event_time/RESULTS.md`](../../../research/trade_management/followup_event_time/RESULTS.md). Neither rule beat the initial-stop baseline on any book (0 of 63 configurations adopted); `event_risk` is partially tested because of JPY calendar gaps. Trade management stays off.

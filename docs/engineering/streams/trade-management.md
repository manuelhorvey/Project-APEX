# Stream: Trade Management (`feat/apex-trade-management`)

- **Owner-approved:** commits, push, PR, merge into `develop` (2026-12-25)
- **Emergency default:** re-place protective stop; if unconfirmed within short timeout/attempts, flatten via risk authority and halt new entries
- **Safety:** `ExecutionInterlock` hard-disabled; no broker access; account risk limits unchanged

## Checklist
- [x] Step 1: ADR-0007, ADR-0005 boundary map update, `hypothesis` dev dep, stream tracker
- [x] Step 2: `src/apex/trade_management` core types, invariants, rules, composite policy
- [x] Step 3: Per-position state machine, persistence, protection verification & emergency controller
- [ ] Step 4: Simulation integration (`apex.simulation.trade_management`) + `apexbt` parity adapter (default OFF)
- [ ] Step 5: Unit, property-based, integration, regression, and failure-injection tests (coverage >= 90%, ruff/mypy strict)
- [ ] Step 6: Documentation (`docs/engineering/trade-management.md` + runbook section)
- [ ] Step 7: Merge `origin/develop`, full CI checks, open PR, merge into `develop`

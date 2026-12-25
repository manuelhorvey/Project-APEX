# Paper-Trading (Demo) Enablement Checklist

**Requires explicit owner approval.** Until then execution remains
hard-disabled behind `apex.execution.ExecutionInterlock`, and the MT5
connection stays read-only.

Do not proceed unless every box is checked and the owner has approved in writing.

- [ ] At least 90 days of prospective shadow results inside the pre-registered
      forecast bands (promotion rule in the strategy registry).
- [ ] Stages 5 (out-of-sample validation) and 6 (execution simulation) evidence
      completed and referenced.
- [ ] Execution simulator (WP-10) results reviewed: spread, slippage, latency,
      rejections, margin.
- [ ] Order manager and reconciliation tested against the simulated broker.
- [ ] Risk authority enforces 1% / 2% / 2.5% owner limits and 4% / 6% breakers;
      kill switch tested.
- [ ] Ledger verification and off-box anchors pass.
- [ ] Read-only investor password in use for monitoring where applicable.
- [ ] Registry transition to DEMO_PAPER recorded with acceptance criteria,
      evidence, approver and owner approval reference
      (`apex registry transition ... --to DEMO_PAPER --owner-approval-ref ...`).
- [ ] Explicit written owner approval reference recorded.

# Release readiness and PHASE-09 status, 2026-12-31

Status record. It does not authorize promotion of `develop` to `main`, a runtime
cut-over, or any order placement. Promotion to `main` needs explicit owner approval.

Assessed against `develop` at `bf4477d` plus the 2025-to-present dual-run committed
with this record. Criteria are the ten production-readiness acceptance criteria in
[Deliverable B, section 9](../audits/DELIVERABLE-B-READINESS-SCORECARD.md#9-production-readiness).

## Release-readiness table

| # | Main-release criterion | Result | Evidence |
| --- | --- | --- | --- |
| 1 | Owner-ratified Gate 5 specification | Unmet | Gate 4 and Gate 5 are recorded as not started ([Deliverable A](../audits/DELIVERABLE-A-INDEPENDENT-SYSTEM-AUDIT.md)). No ratification record exists. |
| 2 | At least one strategy through Stages 5-8 with recorded evidence | Unmet | Deliverable A records "Combined DSR >= 0.95 validation: 0 strategies pass". Scalping walk-forward rounds are NO TRADE (0 of 85 pairs, PR #53; round 3 0 of 44, PR #76). |
| 3 | Dual-run parity artefacts for the production runtime | Unmet | Post-fix rerun at `23996d0` committed and reproduced by a verification rerun ([results](../../research/dual_run/results/exness-2025-to-present/PARITY_FINDINGS.md)). Look-ahead fill timing (PR #93) and 2024-2026 metals holiday closures (PR #95) are fixed: mean signal alignment rose from 0.9953 to 0.9980, and BTC D1/H4 have 0 signal and 0 position-count mismatches. Aggregate status remains `divergence` on 9 of 9 books. Signal directions still differ on BTC H1 (143, all on DQ blocks after a missing bar), XAUUSD H4 (30) and USDJPY M15 (7 and 5, all on DQ blocks after missing bars). The 30 XAUUSD mismatches trace to a fixed-length runtime window that stops the strategy's shadow stop/target sync (`bar_idx > _entry_bar_idx` never holds once the window is capped at 400 bars). Other remaining differences: runtime equity not marked to market, cost/swap and stop-anchor differences, differing risk vetoes (currency exposure cap, min lot, leverage) and drawdown-halt handling. ADR-0006 gate 1 is not met: signal directions do not all match, and the remaining differences are not accepted by the owner. |
| 4 | Trade management remains OFF, or enabled only after the empirical gate | Met | Canonical 162-cell evaluation (PR #61): 0 of 162 adopted. Follow-up (PR #87): 0 of 63 adopted. `trade_management_enabled` default is `False` (`src/apex/runtime/config.py`). |
| 5 | Live data, contract specs, and calendar source sufficient for the intended books | Unmet | 2024–2026 metals holiday closures are now listed in `broker_holiday_calendar.json` (PR #95; 0 DQ gaps on XAUUSD H4). However, genuine missing open-market bars remain in the historical Exness parquet files (BTC H1 2025-08-23 10:00 UTC; USDJPY M15 2025-01-03 11:45–12:45 UTC and 2024-10-15 16:00–18:30 UTC), which intentionally stay fail-closed. |
| 6 | Demo execution implemented, reconciled, and owner-authorized; live capital still a later decision | Met for demo | MT5 DEMO order path live on demo 436921728 after owner approval at 10:44 GMT on 2026-12-31 ([capabilities](CAPABILITIES.md)). Real-money execution remains hard-locked. |
| 7 | Operational resilience demonstrated on the host | Partially met | Restart and boot recovery merged (PR #85). No committed soak or long-run stability evidence for the demo runner. |
| 8 | Security findings closed | Met for the High findings | PR #31 remediated Phase 8 High findings P8-H1, P8-H2 and P8-H3. No later independent re-audit is committed. |
| 9 | `develop` promoted to `main` only with explicit owner approval, with documentation matching the promoted SHA | Unmet | `origin/main` is foundation-only at `375f662`. No owner approval for promotion is recorded. |
| 10 | CI green on the release SHA | Met on `develop` at assessment; must be rechecked on the release SHA | Required checks lint/type/test, apexbt and apexlive passed on the merges into `develop` up to `bf4477d`. |

**Verdict: not releasable to `main`.** Criteria 1, 2, 3, 5 and 9 are unmet, and criterion 7 is only partially met.

## PHASE-09 status

PHASE-09 in the [task registry](../governance/task-registry.json) is "Fedora / Wine / MT5 / Vault host connection and owner-gated main promotion".

| Item | Registry status | Current evidence |
| --- | --- | --- |
| APEX-OPS-HOST: connect host, read-only probe | Blocked (B-MT5-HOST) | The MT5 terminal and read-only and demo write bridges run on this Linux box under Wine; the demo runner uses the read-only RPyC feed (PR #81). The registry blocker text ("local machine is not connected") is out of date, but no registry status change is made here. |
| APEX-REL-MAIN: promote develop to main | Blocked (B-MAIN) | Still blocked: owner approval not recorded, and criteria 1, 2, 3 and 5 above are unmet. |
| PHASE-09 acceptance: no secrets or parquet committed | Met | Parquet stays gitignored; no credentials are committed. |
| PHASE-09 acceptance: MT5 bridge remains read-only | Met for the read-only bridge | Demo orders use the separate write bridge on port 18813, restricted to demo login 436921728. |
| PHASE-09 acceptance: WP-11 stays blocked until written owner approval | Superseded for demo only | Owner approved continuous demo trading on 436921728 at 10:44 GMT on 2026-12-31. |

## Related status updates in this change

- PHASE-07 / APEX-TM-162: the 162 trade-management backtests are complete (PR #61); 0 of 162 adopted; trade management stays off.
- PHASE-08 / APEX-DUALRUN: the 2025-to-present dual-run is committed; result `divergence`.

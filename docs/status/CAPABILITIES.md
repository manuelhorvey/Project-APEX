# APEX capability matrix

Verified on 2026-12-31 against `origin/develop` at `76f7c2b`. This matrix is deliberately conservative. "Implemented" means code exists. "Tested" means automated tests cover it. "Shadow-only" means it runs without broker order placement. "Not started" means no implementation is in Git.

Demo order execution is enabled only for Exness demo account 436921728 after the owner approval at 10:44 GMT on 2026-12-31. Real-money execution remains hard-locked.

| Capability | Status | Evidence / notes |
| --- | --- | --- |
| Historical data loading, SQLite bar store, fail-closed data-quality gate | Implemented, tested | `src/apex/data`; duplicate and out-of-order bars rejected (#38). |
| Read-only MT5 bridge and Binance public feed adapters | Implemented, tested | `src/apex/data`, `src/apex/brokers/mt5_bridge`. |
| `data_source` selects feeds for `apex run-shadow` (historical, MT5 read-only, Binance public) | Implemented, tested with fakes | PR #47. Not yet exercised against the live bridge in CI by design. |
| Strategies, regime classifier, equal-weight selection, portfolio construction | Implemented, tested, shadow-only | `src/apex/strategies`, `regimes`, `selection`, `portfolio`. |
| Mean-reversion diversifiers, Tier-1 shadow profiles, pre-trade hygiene | Implemented, tested, shadow-only (opt-in) | PR #40. |
| Inverse-volatility and ERC portfolio sizing | Implemented, tested, shadow-only (opt-in) | PR #37. |
| Independent risk authority with charter limits as hard ceilings | Implemented, tested | ADR-0008, PR #42. Hard rolling halts at 5-day 4% / 20-day 6%. |
| Decision expiry, corrupt risk-state halt, explicit reduce-only closes, calendar fail-closed status | Implemented, tested | PR #45. |
| OMS with HMAC-verified risk decisions, WP-10 simulator, simulated broker | Implemented, tested, shadow-only | `src/apex/execution`, `src/apex/simulation`. |
| Reconciliation, including unprotected-position detection | Implemented, tested | PR #24. |
| Kill switch and durable risk state | Implemented, tested | `src/apex/risk`. |
| `apex.runtime` pipeline, `apex run-shadow`, `apex replay` | Implemented, tested, shadow-only | PRs #21, #36, #38. |
| Economic calendar adapter and runtime entry gate | Implemented, tested | PRs #23, #26, #38. PR #48 (ADR-0011) adds `apex calendar refresh` from the public ForexFactory export and makes the snapshot the default entry gate; missing or stale snapshots block entries. |
| Trade management | Implemented, tested, default OFF | ADR-0007, PR #24. |
| Empirical 162-run trade-management evaluation results | Complete; 0 of 162 adopted | Canonical evaluation committed in PR #61 (`research/trade_management/reconciliation/RESULTS.md`); follow-up PR #87 adopted 0 of 63. Trade management stays default OFF. |
| Drift monitor (`ForecastBandDriftMonitor`) | Implemented, tested as a library | Not invoked by `ApexPipeline` (docstring corrected in #47). |
| Hash-chained ledgers, anchoring, heartbeat, alerts | Implemented, tested | `src/apex/monitoring`. |
| Dual-run harness (`apex.runtime` vs `apexbt`/`apexlive`) | Implemented, tested; 2025-to-present run committed with result `divergence` | PR #28. Results: [`research/dual_run/results/exness-2025-to-present/`](../../research/dual_run/results/exness-2025-to-present/PARITY_FINDINGS.md). Post-fix rerun (`23996d0`, after PR #93 fill timing & PR #95 holiday calendar): mean signal alignment 0.9980, 0/723 and 0/4342 position mismatches on BTC D1/H4; residual divergences still block ADR-0006 cut-over, including 30 XAUUSD H4 signal mismatches from a fixed-length runtime window, unmarked runtime equity, stop-anchor, cost/swap, risk-veto and DD-halt differences, and DQ blocks on missing bars. |
| Drift parity CI job | Added, non-required | PR #54. |
| Scalping decision layer | Implemented, shadow/observation default | ADR-0009, ADR-0010, PRs #43, #46. Owned by a separate workstream. |
| Visual analytics | Implemented, tested | PR #35. |
| MT5 DEMO order path (write bridge, `Mt5DemoBrokerAdapter`, `DemoExecutionCoordinator`) | Implemented, tested, live on demo 436921728 | Owner-approved continuous demo trading started at 10:49 GMT on 2026-12-31. Guards remain: demo environment, owner authorization, `APEX_DEMO_ORDERS_ENABLED=1`, DEMO trade mode, allow-listed login, signed risk decision. |
| Live broker order execution | Not started (hard-locked) | `Mt5LiveBrokerAdapter` is a locked skeleton. |
| Scalping walk-forward edge test | Research results committed; verdict NO TRADE | PR #53, [`research/scalping/results/RESULTS.md`](../../research/scalping/results/RESULTS.md): 0 of 85 strategy×symbol pairs passed the pre-registered criteria. Owned by the scalping workstream. |
| Scalping evidence registry | Implemented, tested; 0 of 85 pairs approved | PR #57, `src/apex/scalping/evidence.py` and `research/scalping/evidence_registry.json`. A missing, corrupt or tampered registry fails closed. All scalping setups remain vetoed. |
| Exness Pro demo balance | $504.51 equity on 2026-12-31 | Previously $54.31, then $504.31. The committed walk-forward and minimum-lot feasibility results were measured at $54.31. Scalping rounds 1-3 remain NO TRADE. |
| Cut-over from `apexlive` to `apex.runtime` | Not started | Proposed in ADR-0006, gated on dual-run parity. |
| Live-trading readiness | Failed | `docs/audits/DELIVERABLE-B-READINESS-SCORECARD.md`. No strategy has passed the gates. |

| Holiday data-quality calendar | Implemented, tested | PR #84 + 2024–2026 metals historical update. `src/apex/data/broker_holiday_calendar.json` lists 2024–2026 Good Friday, Juneteenth, Independence Day, Thanksgiving early closes, Christmas 2026, and New Year 2026/27. Genuine missing open-market bars (e.g. BTC H1 2025-08-23 10:00, USDJPY M15 2025-01-03 11:45–12:45) stay fail-closed. |
| Scalping paper tracker | Running, read-only | `research/scalping/paper_tracker.py`, ledger `/workspace/apex-scalp-paper`. No orders. |

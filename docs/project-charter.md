# Project Charter: Project APEX

| Field | Value |
| --- | --- |
| Project | Project APEX |
| Repository | https://github.com/manuelhorvey/Project-APEX |
| Owner and approving authority | manuelhorvey |
| Status | Research Gates 1–3C complete and independently audited (2026-12-25). Wave 2 production package (`src/apex`) closed on `develop` at `57c758f` (PRs #13–#20). Current `develop` is `8d302b2` (PRs #21–#24: runtime, drift-test fix, calendar adapter, default-OFF trade-management wiring and reconciler unprotected-stop check). `main` remains foundation-only (`375f662`). Live paper shadow is exploratory and unvalidated. Simulated execution, OMS, reconciliation, runtime, and trade management exist; live/demo broker execution stays hard-locked. No strategy validated; no demo or live trading authorized. Resume: [HANDOVER.md](../HANDOVER.md). |
| Version of this charter | 0.3 (hard risk ceilings, 2026-12-31) |

## 1. Objective

Build a robust, evidence-driven, adaptive, multi-asset systematic quantitative trading research platform, and later a separately governed execution layer for MetaTrader 5 (MT5). The platform should be based on documented evidence, realistic validation and explicit risk control, not on claimed returns.

The goal is not the most complicated system or the highest historical return. The goal is a robust, efficient, risk-controlled and reproducible system with a defensible basis for operating across different market conditions.

## 2. Approach

Research proceeds through five approval gates:

1. **Gate 1: Global scouting.** Build a research catalogue and source catalogue of documented strategies and methods.
2. **Gate 2: Evidence and elimination.** Critically evaluate candidates and narrow to the serious ones.
3. **Gate 3: Quantitative benchmarking.** Independently test the strongest candidates under consistent, realistic conditions.
4. **Gate 4: System synthesis.** Combine complementary strategies into a regime-aware, multi-strategy architecture and compare it with its components.
5. **Gate 5: Final ratification.** Produce the definitive specification, validation report, risk rules and implementation blueprint, subject to explicit owner approval.

The intended direction, subject to evidence, is a regime-aware multi-strategy system rather than a single universal indicator strategy. Research, risk management and execution are kept architecturally separate. A C++ execution layer may be evaluated independently later; no technology choice for execution is assumed now.

## 3. Scope

In scope for the current stage:

- Repository foundation, documentation and governance.
- Gate 1 research: discovery, cataloguing and source recording.

Later stages, each requiring separate approval:

- Evidence evaluation, benchmarking, synthesis and ratification (Gates 2–5).
- Implementation of data, regime, strategy, portfolio, risk, execution and monitoring components.
- Backtesting and validation experiments.

## 4. Deployment constraints

These constraints describe the intended deployment target. They are requirements that any future system must satisfy; they are not evidence that any strategy can satisfy them.

| Constraint | Value |
| --- | --- |
| Execution platform | MetaTrader 5 (MT5) |
| Reference account size | USD 500 |
| Risk per trade | 1% of account equity |
| Minimum reward-to-risk ratio | 1 : 2.5 |
| Maximum concurrent positions | 4 |
| Maximum aggregate open risk | 2% of account equity (single minimum-lot exception admission: up to 4.5% total) |
| Minimum-lot risk exception | Max 3.5% of equity at broker min lot, max 1 concurrent account-wide (never applies to scalping; approved 2026-12-31) |
| Daily drawdown ceiling | 2.5% |
| Rolling 5-day drawdown breaker | 4% (halt new entries; approved 2026-12-25; restored 2026-12-31) |
| Rolling 20-day drawdown breaker | 6% (halt new entries; approved 2026-12-25; restored 2026-12-31) |
| Timeframes under consideration | D1, H4, H1, M15 |

The risk limits in this table are hard ceilings for src/apex configuration. Configuration may make them tighter but cannot loosen them. On 2026-12-31 (08:33 GMT), the owner decided: "Restore the hard 4% / 6% halts", reversing the soft-scaling defaults introduced by PR #39. Non-hard rolling drawdown actions are rejected. See [ADR-0008](decisions/0008-restore-hard-rolling-drawdown-halts.md).

On 2026-12-31 (09:22 GMT), the owner approved a bounded **minimum-lot risk exception** ([ADR-0012](decisions/0012-minimum-lot-risk-exception.md)): a single non-scalping trade may be sized at the broker minimum lot when that risks between 1% and 3.5% of equity (`risk.min_lot_exception_max_risk_pct <= 3.5`, `risk.min_lot_exception_max_concurrent <= 1`). It counts fully toward aggregate open risk, with the aggregate admission check raised only for that single exception trade to `max(2%, exception_risk + other_open_risk <= 4.5%)`. All other trades remain at 1%, daily 2.5% / 5-day 4% / 20-day 6% hard halts are unchanged, and scalping is excluded.

On a USD 500 reference account, 1% risk per trade is USD 5, and 2% aggregate open risk is USD 10. Whether broker minimum lot sizes, contract specifications and spreads allow these limits to be respected on every instrument is an open question to be checked during later gates, not assumed.

### Instrument universe

| Group | Instruments |
| --- | --- |
| Forex majors | EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD |
| Forex minors and crosses | EURGBP, EURJPY, EURCHF, EURAUD, EURNZD, EURCAD, GBPJPY, GBPCHF, GBPAUD, GBPCAD, GBPNZD, AUDJPY, AUDCHF, AUDCAD, AUDNZD, NZDJPY, NZDCHF, NZDCAD, CADJPY, CADCHF, CHFJPY, plus other liquid broker-supported crosses where appropriate |
| Metals | XAUUSD (gold), XAGUSD (silver) |
| Energy | USOIL/WTI, UKOIL/Brent, NATGAS |
| Crypto | BTCUSD |

Actual symbol names, contract sizes, trading hours and costs depend on the broker and must be verified against the broker's MT5 specifications before any testing that depends on them.

## 5. Owner authority

- The repository owner, manuelhorvey, is the sole approving authority for gates, scope changes, implementation, experiments, pushes to the remote repository and any trading activity.
- Git initialization and repository setup were authorized separately from strategy implementation, experiments and trading operations, which each require their own approval.
- Silence is not approval.
- No agent or contributor may expand the scope of a task without permission.

## 6. Out of scope

Repository initialization and infrastructure work do not authorize any of the following. Each requires separate, explicit owner authorization:

- Designing unvalidated trading rules as final specifications.
- Implementing trading strategies.
- Running large-scale quantitative experiments.
- Downloading or purchasing datasets.
- Modifying broker configurations.
- Connecting to live trading accounts.
- Compiling or deploying an EA.
- Placing market or pending orders.
- Activating automated execution.

In addition, the following are never permitted without explicit authorization: pushing to or otherwise changing the remote repository; overwriting, deleting, resetting or force-pushing existing work; and committing broker credentials, account data or private datasets. Nothing in this repository is financial advice, and unverified or invented results, citations or performance claims are never acceptable.

## 7. Success criteria

- Every research claim is traceable to a recorded source.
- Strategies are judged on robustness, repeatability, risk control and realistic execution after costs, not on headline returns.
- Decisions are documented, including rejected options and the reasons for rejection.
- If no strategy or combination meets the acceptance requirements, the project recommends further research rather than manufacturing a winner.

## 8. Disclaimer

Nothing in this project is financial advice. Trading leveraged instruments involves substantial risk of loss.

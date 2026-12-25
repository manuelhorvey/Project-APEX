# Deliverable B — Live-Trading Readiness Scorecard

| Field | Value |
| --- | --- |
| Programme | Project APEX Independent System Audit & Live-Trading Readiness Programme |
| Deliverable | B — Readiness Scorecard |
| Audit pin | `origin/develop` at `eaf0e4209ecc858761eb897268253490a4dd94d1` |
| Audit date | 2026-12-25 (UTC) |
| Companion | [`DELIVERABLE-A-INDEPENDENT-SYSTEM-AUDIT.md`](DELIVERABLE-A-INDEPENDENT-SYSTEM-AUDIT.md) |

This scorecard covers the nine required readiness categories. Each category states **Evidence**, **Acceptance Criteria**, **Current Result** (exactly one of the seven audit statuses), and **Outstanding Work**.

Statuses: `VERIFIED COMPLETE`, `PARTIALLY COMPLETE`, `DOCUMENTED ONLY`, `NOT IMPLEMENTED`, `FAILED`, `NOT TESTED`, `NOT VERIFIABLE`.

No overall completion percentage is assigned. Category results are independent. A passing CI job does not raise a category to live-trading readiness.

Box-run items cited below are **box-run evidence outside CI**. This audit VM did not re-hash those parquet files or re-execute the 162-run or dual-run jobs. Dual-run empirical parity remains `NOT TESTED`.

---

## Scorecard summary

| # | Category | Current Result |
| --- | --- | --- |
| 1 | Research maturity | `PARTIALLY COMPLETE` |
| 2 | Strategy maturity | `FAILED` |
| 3 | Statistical validation | `FAILED` |
| 4 | Live data readiness | `PARTIALLY COMPLETE` |
| 5 | Execution readiness | `NOT IMPLEMENTED` |
| 6 | Risk governance | `PARTIALLY COMPLETE` |
| 7 | Operational resilience | `PARTIALLY COMPLETE` |
| 8 | Security | `PARTIALLY COMPLETE` |
| 9 | Production readiness | `FAILED` |

**Programme verdict:** live-trading readiness is `FAILED`. Research and simulated engineering have advanced. Validated strategies, empirical trade-management evidence, dual-run parity, paper-trading authorization, and a live execution path are not in place.

---

## 1. Research maturity

### Evidence

- Gate 1 catalogue: 77 entries, 9 families (`research/strategy-catalogue/gate1-catalogue.json`, `gate1-catalogue.md`).
- Gate 2 synthesis advanced 11 class-1 candidates conditionally and eliminated 53 entries (`research/reports/synthesis/gate2/gate2-final.md`). Independent Gate 2 audit: 66 CONFIRM, 11 CHALLENGE, 0 OVERTURN (`research/reports/independent-reviews/gate2/audit.md`).
- Gate 3, 3B, and 3C reports, harness, and independent 3B audit are committed under `research/gate3/`, `research/gate3b/`, `research/gate3c/`.
- Gate 2 synthesis README still records the synthesis as “not yet owner-accepted” (`research/reports/synthesis/gate2/README.md`).
- Charter Gates 4 (system synthesis) and 5 (final ratification) have no deliverable trees (`docs/project-charter.md`; `README.md`).
- Research governance forbids fabricated figures (`docs/governance/research-governance.md`).
- `apexbt` validation module implements walk-forward, DSR, White RC, Hansen SPA, CSCV PBO, and purged CV (`research/gate3/harness/src/apexbt/validation.py`). Harness pytest on this VM: `56 passed in 8.71s`.

### Acceptance Criteria

Research maturity for this programme requires:

1. Gates 1–3C artefacts committed, independently reviewed where the programme required it, and traceable to recorded sources.
2. Gates 4–5 completed and owner-ratified before a system is treated as specified for production.
3. Holdout contamination labelled; no new unlabelled holdout claims.
4. Research claims distinguished from live results.

### Current Result

**`PARTIALLY COMPLETE`**

Gates 1–3C research artefacts are present and were independently audited at Gates 2 and 3B. Gates 4–5 are not started. Gate 2 owner acceptance is still recorded as outstanding in the synthesis README. Research maturity supports continued investigation. It does not support a ratified production system.

### Outstanding Work

- Obtain explicit owner acceptance (or recorded rejection) of the Gate 2 synthesis.
- Execute Gate 4 system synthesis only after the owner authorizes that gate.
- Execute Gate 5 ratification only after Gate 4 and explicit owner approval.
- Keep 2025–2026 holdout figures labelled as previously viewed / contaminated where the reports already say so.
- Truth-up research-facing README language that still describes `develop` at `8d302b2`.

---

## 2. Strategy maturity

### Evidence

- Lifecycle registry: 87 candidates; BACKTEST VALIDATED 0; OUT-OF-SAMPLE VALIDATED 0; EXECUTION SIMULATED 0; SHADOW MODE 9; PAPER TRADING 0 (`research/registry/strategy_registry.md`).
- Registry rule: “A strategy must never skip stages.” The same file records that 9 strategies + 1 portfolio allocator + 2 zero-authority challengers are in SHADOW MODE despite 0 strategies passing Stage 5.
- Shadow label: `SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed)`.
- Gate 3 A-trend: T09 on Cent is MARGINAL because DSR `0.18–0.39` is below `0.95` (`research/gate3/strategies/A-trend/report.md`).
- Gate 3B Z-audit overturned NZDJPY and GBPJPY ADMIT-CANDIDATE labels to WATCHLIST and recommended 0 strategies for OUT-OF-SAMPLE VALIDATED (`research/gate3b/Z-audit/audit.md`).
- Gate 3C: equal-weight matched or beat adaptive selectors tested; CSCV PBO 0.7284 on the 13 primary Cent breaker-ON configs; recommendation that no adaptive selector clears the bar to replace equal weight (`research/gate3c/selection/report.md`).
- Production ports of the nine shadow configs exist in `src/apex/strategies/factory.py`.
- WP-10 report is labelled exploratory and “NOT validated for live/demo capital” (`docs/engineering/streams/exec-simulation-report.md`).
- Promotion from shadow to paper requires ≥90 days of prospective in-band results, stages 5–6 evidence, and owner approval (`research/registry/strategy_registry.md`; `docs/runbooks/paper-trading-enablement.md`).
- Pre-registered forecast files exist under `research/live/forecasts/`. Prospective 90-day band outcomes were not observable on this audit VM.

### Acceptance Criteria

Strategy maturity for live-trading readiness requires:

1. At least one strategy at Stage 5 OUT-OF-SAMPLE VALIDATED under the combined DSR ≥ 0.95 rule, without skipping stages.
2. Stage 6 EXECUTION SIMULATED evidence reviewed, not merely a simulator implementation.
3. Stage 7 shadow completed for at least 90 prospective days inside pre-registered forecast bands.
4. No promotion to PAPER TRADING without written owner approval.
5. Equal-weight or any other allocator treated as unvalidated until the same bars are met.

### Current Result

**`FAILED`**

No strategy has passed Stage 5. The active shadow set skipped Stages 5–6. Paper trading count is 0. Prospective 90-day in-band evidence is `NOT TESTED` on this VM. Strategy code existing in the registry is implementation, not maturity.

### Outstanding Work

- Keep the exploratory shadow label until Stages 5–6 are actually passed.
- Do not promote any candidate on contaminated holdout Sharpe figures.
- Complete and record the 90-day prospective shadow evaluation against the committed forecast bands.
- Re-run the USDJPY London ORB holdout after the DST fix before treating that config as holdout-evaluated (`research/registry/strategy_registry.md` notes the holdout was not re-run).
- Align registry Stage 6 counts with the WP-10 report’s exploratory status, without treating WP-10 as validation.

---

## 3. Statistical validation

### Evidence

- Documented pass bar: combined DSR ≥ 0.95 (`research/registry/strategy_registry.md`).
- Gate 3B Z-audit: 0 / 80 cells pass; combined trials N = 37,018; highest empirical combined DSR 0.0000 (`research/gate3b/Z-audit/audit.md`).
- Gate 3C: `N_total = 42,356`; 0 / 60 pass; max combined DSR 0.217 (`research/gate3c/selection/report.md`).
- Gate 3C holdout `2025-01-01 → 2026-11-12` labelled CONTAMINATED.
- `apexbt` contains DSR, White RC, Hansen SPA, CSCV PBO, walk-forward, and purged CV (`research/gate3/harness/src/apexbt/validation.py`).
- Trade-management empirical gate requires walk-forward, realistic costs, and multiple-testing controls (`docs/engineering/trade-management.md` §5).
- Committed 162-run manifest: `"completed_runs": 0`, `"status": "0/162"`, `"performance_claim": null` (`research/trade_management/preregistered_manifest.json`).
- Box-run evidence outside CI: first `run_162_study.py` parquet execution completed 162/162 with verified hashes, but managed only the first signal per file (`trade_count = 1`), emitted no Sharpe/return/max DD/profit factor/costs/walk-forward, used `fixed_trail` `distance_price=0.0`, ran `event_risk` with no event feed, did not load auxiliary `USDJPY` for `P1_NZDJPY_SQZ_H4_STD`, and hardcoded `DEFAULT_SPEC` `tick_size=0.01`, `digits=2`. Six of nine strategies entered before July 2021 on daily-bar-only stretches. **No trade-management variant clears the empirical gate.**
- Code corroboration of those harness limits: `research/trade_management/engine.py` (first-signal break, `trade_count = 1`, `performance_claim: None`, `DEFAULT_SPEC`); `spec.py` (`fixed_trail` distance 0.0; NZDJPY `aux_symbol: USDJPY`); `data.py` (loads only the primary parquet); `EventRiskRule` returns `None` when `ctx.event_calendar is None` (`src/apex/trade_management/rules.py`).
- Dual-run harness merged at `eaf0e420`. Box-run evidence: 2025-to-present Exness dual-run currently executing; results not in. Empirical parity: `NOT TESTED`.
- This audit did not recompute DSR figures; they are quoted from committed reports.

### Acceptance Criteria

Statistical validation for live-trading readiness requires:

1. Combined DSR ≥ 0.95 after cumulative multiple-testing correction, on a pre-declared protocol.
2. Walk-forward and a clean prospective sample; contaminated holdouts labelled and not reused as fresh OOS proof.
3. Realistic costs, including broker-measured spreads and swaps where those costs affect the claim.
4. Trade-management variants evaluated on full trade sequences with walk-forward, costs, and multiple-testing controls before any enablement.
5. `apex.runtime` versus `apexbt`/`apexlive` dual-run parity on 2025-to-present Exness bars, with committed hashed artefacts.
6. No performance claim from synthetic CI smoke runs.

### Current Result

**`FAILED`**

The strategy multiple-testing bar is unmet. The trade-management empirical gate is unmet. Dual-run empirical parity is `NOT TESTED` / in progress and is not claimed. CI synthetic 162-run and dual-run tests demonstrate harness determinism only.

### Outstanding Work

- Treat current shadow candidates as statistically unvalidated.
- Rebuild the 162-run study so it evaluates full trade sequences, costs, walk-forward, and multiple-testing controls; exclude or separately label pre-July-2021 daily-bar-only intraday history.
- Keep `trade_management_enabled` default `False` until a variant clears the documented gate.
- Complete the in-progress dual-run; publish hashed artefacts; mark parity only from those artefacts.
- Recompute or re-state Gate 3/3B/3C figures after live Standard/Cent cost measurement, without silently replacing committed historical results.

---

## 4. Live data readiness

### Evidence

- Production feeds: Binance public klines, historical loader, SQLite bar store, fail-closed quality gate, read-only MT5 feed (`src/apex/data/`).
- MT5 bridge is read-only (`src/apex/brokers/mt5_bridge/whitelist.py`).
- Bulk parquet is gitignored; Git contains only three harness fixtures (`git ls-files '*.parquet'`; `.gitignore`).
- Gate 3 manifest and quality report are tracked; bars are not (`research/gate3/data/manifest.json`, `QUALITY.md`).
- This audit VM had no Exness parquet tree and no `/workspace/mt5` host.
- Box-run evidence outside CI: Exness MT5 demo `436921728` / `Exness-MT5Trial9` read-only historical pull completed for 21 instruments × 4 timeframes (84 parquet files), 0 NaNs, 0 OHLC inversions, 0 duplicates, SHA-256 verified, 2025-01-01 to 2026-12-24/25. Caveat: pre-July-2021 MT5 H4/H1/M15 files contain only 1 daily bar per day; NATGAS intraday from 2022-03-20. Expansion to 34 instruments (13 additional FX crosses) and live contract specs is in progress.
- Engine 02 README: BTC shadow uses Binance BTCUSDT; Exness BTCUSD CFD basis can differ; costs modelled from profiles (`research/live/README.md`).
- Calendar adapter can load caller-supplied JSON/CSV snapshots; runtime wiring landed in PR #26; no authorized live vendor calendar is shipped (`docs/engineering/economic-calendar.md`).
- Gate 3B Z-audit: FX crosses lacked tick-spread sidecars; WTI holdout switched data source (`research/gate3b/Z-audit/audit.md`).

### Acceptance Criteria

Live data readiness requires:

1. Broker-native historical bars for the traded universe and timeframes, with recorded hashes and quality checks.
2. Intraday history that is actually intraday for the evaluation window; daily-bar-only stretches excluded or labelled.
3. Live or recently captured contract specs, spreads, and swaps for Standard and Cent.
4. A read-only live feed path that fails closed on stale, gapped, or inverted bars.
5. Auxiliary series required by a strategy (for example USDJPY for NZDJPY conversion) available to every consumer that sizes or converts.
6. An authorized economic-calendar snapshot if event-risk rules are enabled.
7. Datasets kept out of Git.

### Current Result

**`PARTIALLY COMPLETE`**

Read-only feed and quality-gate code exist. A box-run 21-instrument 2025-to-present Exness pull is reported complete, with a material pre-July-2021 intraday caveat. The 34-instrument expansion and live contract specs are unfinished. This VM could not re-verify the parquet set. CI has no Exness bars. Calendar live source is absent.

### Outstanding Work

- Finish the 34-instrument expansion and live contract-spec capture; publish hashes locally, not in Git.
- Keep the pre-July-2021 daily-bar-only caveat and NATGAS 2022-03-20 start date attached to every study that uses those files.
- Load auxiliary USDJPY wherever NZDJPY conversion or squeeze evaluation requires it.
- Capture Standard/Cent spreads and swaps from MT5.
- Restore local parquet for CI-adjacent research boxes without committing bars.
- Configure an authorized calendar snapshot before enabling event-risk in runtime.
- Re-verify host MT5 read-only connectivity on the research machine; this VM could not.

---

## 5. Execution readiness

### Evidence

- `ExecutionInterlock` defaults to simulated mode unless live flag, owner authorization ref, and non-read-only credentials are all present (`src/apex/execution/interfaces.py`).
- `ApexPipeline` refuses `LIVE_BROKER` and `live_broker_enabled=True` (`src/apex/runtime/pipeline.py` L187–197).
- Runtime executes through `LocalSimulatedBrokerAdapter` and `RealisticExecutionSimulator`.
- `Mt5LiveBrokerAdapter` is a hard-locked skeleton: interlock, read-only bridge refusal, then `NotImplementedError` (`src/apex/execution/live_adapter.py`).
- OMS requires a verified HMAC-SHA256 risk decision (`src/apex/execution/oms.py`, `verification.py`).
- Reconciler flags unprotected stops as `UNPROTECTED_POSITION` (`src/apex/reconciliation/reconciler.py`).
- CLI has no order commands (`src/apex/cli/main.py`).
- Dual-run safety asserts simulated-only execution (`research/dual_run/safety.py`).
- WP-10 simulator and exploratory report exist; the report states results are a consistency check (`docs/engineering/streams/exec-simulation-report.md`).
- Paper-trading checklist is unchecked (`docs/runbooks/paper-trading-enablement.md`).
- Root pytest on this VM with live venv present: `369 passed, 1 skipped`. That demonstrates simulated execution tests, not live fills.
- Live MT5 order placement, reject handling, and stop confirmation: `NOT TESTED`.

### Acceptance Criteria

Execution readiness for live or demo trading requires:

1. Explicit written owner authorization and a completed paper-trading checklist.
2. A live adapter that can submit, modify, and cancel orders, with broker snapshot confirmation.
3. OMS, risk signatures, reconciliation, and unprotected-stop handling proven against the demo broker, not only the simulator.
4. WP-10 (or successor) execution-simulation review accepted as Stage 6 evidence.
5. Dual-run parity between runtime and reference engines on the intended data.
6. Read-only investor credentials for monitoring; trading credentials only after authorization.
7. Interlock remaining fail-closed until every prior item is true.

### Current Result

**`NOT IMPLEMENTED`**

Simulated OMS, WP-10, and reconciliation are implemented. Live/demo order routing is intentionally unimplemented and locked. That lock is the correct current state. It is not execution readiness for trading.

### Outstanding Work

- Keep the interlock, pipeline refusal, and read-only bridge in force.
- Do not implement writable order routing until the owner authorizes WP-11 / demo paper trading in writing.
- After authorization, implement the live adapter against a non-read-only bridge, with snapshot-confirmed stops.
- Complete dual-run parity before treating `apex.runtime` as execution-equivalent to the research engines.
- Review WP-10 as exploratory Stage 6 input, not as live-fill proof.
- Enable OMS decision-age checks if live routing is later added (`pipeline.py` currently sets `max_decision_age_seconds=None`).

---

## 6. Risk governance

### Evidence

- Charter limits: USD 500 reference, 1% per trade, 1:2.5 minimum R:R, 4 concurrent positions, 2% aggregate open risk, 2.5% daily halt, 4% / 5-day and 6% / 20-day rolling breakers (`docs/project-charter.md` §4).
- `RiskLimitsConfig` defaults match those charter numbers (`src/apex/config/settings.py`).
- `IndependentRiskAuthority` enforces per-trade and aggregate sizing, position count, daily halt, rolling breakers, and R:R when a target is present (`src/apex/risk/authority.py`).
- `require_target_for_rr` defaults to `False`; missing targets skip the R:R check unless that flag is set (`settings.py` L55; `authority.py` L839–843).
- Kill switch, durable hashed risk state, and optional IPC exist (`src/apex/risk/kill_switch.py`, `state.py`, `ipc.py`).
- Trade management proposes modifications only; runtime wiring defaults OFF (`src/apex/runtime/trade_management.py`; `trade_management_enabled=False`).
- Equal-weight selector is authoritative; Bayesian and bandit challengers have zero authority (`src/apex/selection/`; handover/README descriptions corroborated by `src/apex/selection/selectors.py` and shadow challenger logging).
- Risk unit, failure, and parity tests ran in the root pytest recorded for this audit.
- Live-account enforcement: `NOT TESTED`.
- Trade-management empirical gate: `FAILED` (category 3).

### Acceptance Criteria

Risk governance for live-trading readiness requires:

1. Owner limits enforced on every book, including rolling breakers.
2. Independent authority that can veto or resize; OMS that refuses unsigned or mismatched decisions.
3. Kill switch and durable state that survive restart and fail closed on corruption.
4. R:R policy explicit: either require a target or document why some strategies omit one.
5. Trade management remaining OFF until the empirical gate is cleared, and never bypassing the risk authority.
6. Challenger models remaining zero-authority unless the owner changes that rule.
7. Evidence that limits hold on the intended broker’s lot, stop, and margin specs.

### Current Result

**`PARTIALLY COMPLETE`**

Simulated risk governance is implemented and tested against the charter defaults. Live-account enforcement is untested. Strict R:R is optional by default. Trade management is correctly default-OFF after a failed empirical gate. Min-lot feasibility on USD 500 remains an open broker-spec question in the charter.

### Outstanding Work

- Keep owner limits unchanged unless the owner amends the charter.
- Decide whether `require_target_for_rr` should be true for any future paper book.
- Re-check min-lot and stops-level feasibility on live Standard/Cent specs once those specs are captured.
- Keep trade management default OFF.
- After any future demo enablement, prove kill-switch, breakers, and unprotected-stop halt against the demo broker.

---

## 7. Operational resilience

### Evidence

- Runbooks: daily operations, incident response, restart/boot recovery, backup/restore, release, paper-trading enablement (`docs/runbooks/`).
- Hash-chained ledgers, optional local anchoring, heartbeat writes in `ApexPipeline` (`src/apex/monitoring/`; `pipeline.py`).
- Engine 02 supervisor, monitor, kill switch, DQ gating, and hang-detection tests (`research/live/`; `research/live/tests/test_live_safety.py`). Live pytest on this VM: `54 passed in 24.02s`.
- Restart scripts exist under `research/live/scripts/`. Host execution was not observable on this VM.
- Pipeline docstring lists DriftMonitor; `pipeline.py` does not instantiate it.
- Dual-run 2025-to-present parity: `NOT TESTED` / in progress.
- Live Engine 02 process, `/workspace/apex-shadow` ledgers, and off-box backups: `NOT VERIFIABLE` on this VM.
- Calendar fail-safe exists for a configured but unassessed snapshot; unconfigured runtime uses `NullCalendarProvider` (`docs/engineering/economic-calendar.md` §7.1).
- Two operational engines remain: Engine 02 and `apex.runtime`.

### Acceptance Criteria

Operational resilience for live-trading readiness requires:

1. Supervised processes with heartbeat, restart-after-reboot, and hung-feed detection on the actual host.
2. Hash-chained ledgers verified on a schedule, with off-box anchors.
3. Drift monitoring against pre-registered forecast bands on the running engine.
4. Incident runbooks exercised, including kill switch, feed outage, and ledger mismatch.
5. A single designated production runtime, or demonstrated parity between coexisting engines.
6. Fail-closed data-quality and calendar behaviour on the live feed.
7. Documented recovery that operators can follow without Git-only assumptions.

### Current Result

**`PARTIALLY COMPLETE`**

Code, tests, and runbooks for paper-shadow operations exist. Host process state, backup execution, 90-day monitor history, and dual-run parity were not demonstrated on this audit. Drift monitoring is not wired into `ApexPipeline`. Resilience for live trading is not established.

### Outstanding Work

- Verify Engine 02 and any `apex.runtime` shadow on the research host: heartbeat, supervisor, restart, DQ halt, bridge hang.
- Execute backup/restore and ledger verification against live ledgers; store anchors off-box.
- Wire drift monitoring into `apex.runtime` or correct the pipeline docstring and operate drift on the designated engine.
- Finish dual-run; use the result to choose or reconcile the two engines.
- Keep runbooks paper-only until the paper-trading checklist is complete.
- Truth-up runbook path notes if host layout has changed; this audit did not modify runbooks.

---

## 8. Security

### Evidence

- Secrets policy: never commit credentials; load from environment (`SECURITY.md` handling section; `.gitignore`).
- `ApexSettings` uses `SecretStr` for MT5 passwords; runtime config rejects secret keys (`src/apex/config/settings.py`; `src/apex/runtime/config.py`).
- MT5 bridge reads `APEX_MT5_INVESTOR_PASSWORD` (`src/apex/brokers/mt5_bridge/server.py`).
- Bridge whitelist blocks order RPCs (`whitelist.py`).
- CI `permissions: contents: read`; security job runs `pip-audit --strict` (`.github/workflows/ci.yml`). GitHub security check on `eaf0e420`: success. This VM `pip-audit`: `No known vulnerabilities found` for prod and dev exports.
- No Vault client in the repository.
- `SECURITY.md` scope line still says the project “contains no broker connections, no execution code”; supported versions still say only `main` is maintained. Both statements lag `develop`.
- Prior independent audit (`docs/status/AUDIT-2026-12-25.md`) recorded: saved MT5 credential was the trading password (L-08); unexplained demo trade (L-09); GitHub token had `delete_repo` (L-20). Those host facts were `NOT VERIFIABLE` on this VM.
- No secrets were observed in the pinned Git tree during this audit’s file inspection. A full secret-scan of Git history was not re-run as a dedicated tool beyond `.gitignore` and source review.

### Acceptance Criteria

Security for live-trading readiness requires:

1. No credentials, account numbers, or private datasets in Git.
2. Read-only investor credentials for any monitoring connection until trading is authorized.
3. Order RPCs impossible on the monitoring bridge.
4. CI dependency audit clean; least-privilege workflow permissions.
5. Operator security policy matching the actual presence of broker and execution code.
6. Host findings from prior audits closed or re-verified.
7. Secret storage appropriate to the host (environment and/or vault), with rotation after any suspected exposure.

### Current Result

**`PARTIALLY COMPLETE`**

Repository controls for secrets, read-only MT5 access, interlock, and CI audit are in place and were observed. Policy text is stale. Vault is absent. Prior host credential and token findings were not re-verified here. Security is adequate for a locked research repository; it is not closed for a trading host.

### Outstanding Work

- Update `SECURITY.md` so it describes the current read-only bridge, simulated execution, and hard-locked live adapter (documentation stream; this PR does not edit that file).
- Re-verify on the research host that monitoring uses an investor password and that no unauthorized demo orders can be sent.
- Investigate or close the earlier unexplained demo-trade finding on that host.
- Confirm GitHub token scopes remain least-privilege.
- Add a Vault client only if the owner wants more than environment/`SecretStr`.
- Keep API keys for any future calendar vendor out of Git and out of runtime YAML.

---

## 9. Production readiness

### Evidence

- `origin/main` is foundation-only at `375f662f54266e575b473cbed23c4a06c3fb3997`. Production work is on `develop` at `eaf0e420`.
- No Git tags. No released versions (`SECURITY.md` supported-versions section; `git tag -l` empty).
- CI on the pin: four jobs successful (lint/type/test, pip-audit, apexbt, apexlive).
- This VM: `uv run ruff check .` → `All checks passed!`; `uv run mypy` → `Success: no issues found in 149 source files`; `uv run pytest` CI-equivalent → `366 passed, 4 skipped`; with live venv → `369 passed, 1 skipped`; coverage 90.06% CI-equivalent and 90.30% with live venv.
- `HANDOVER.md`, README, CHANGELOG, and task registry still describe `8d302b2` and pre-#26/#27/#28 blockers.
- ADR-0006 vacant (`docs/decisions/README.md`).
- Paper-trading checklist unchecked. Live execution locked. No strategy validated.
- Dual-run empirical parity `NOT TESTED`. Trade-management gate `FAILED`.
- Gates 4–5 not started.

### Acceptance Criteria

Production readiness requires all of the following, not a subset:

1. Owner-ratified Gate 5 specification.
2. At least one strategy through Stages 5–8 with recorded evidence.
3. Dual-run parity artefacts for the production runtime.
4. Trade management either remaining OFF or enabled only after the empirical gate.
5. Live data, contract specs, and calendar source sufficient for the intended books.
6. Demo execution implemented, reconciled, and owner-authorized; live capital still a later decision.
7. Operational resilience demonstrated on the host.
8. Security findings closed.
9. `develop` promoted to `main` only with explicit owner approval, with documentation matching the promoted SHA.
10. CI green on the release SHA. CI green is necessary and insufficient.

### Current Result

**`FAILED`**

The repository is a working research/`develop` integration line with passing CI. It is not a production trading system. `main` is not a release of APEX. Documentation lag, missing ratification, failed statistical and trade-management gates, untested dual-run parity, and locked execution keep production readiness closed.

### Outstanding Work

- Complete categories 2–8 outstanding work before any production claim.
- Truth-up handover documents to the then-current `develop` SHA.
- Leave ADR-0006 vacant until the owner approves a decision.
- Promote to `main` only after owner approval.
- Do not treat this scorecard, CI, or shadow logs as production authorization.

---

## Cross-cutting notes

1. **CI is not live evidence.** The recorded ruff, mypy, pytest, coverage, pip-audit, apexbt, and apexlive results show engineering checks passed on this pin.
2. **Box-run 162/162 is not a passed study.** Deterministic completion with hashes does not satisfy walk-forward, costs, or multiple-testing controls.
3. **Dual-run parity is `NOT TESTED`.** PR #28 delivered the harness. The 2025-to-present Exness comparison is in progress; results are not in.
4. **Safety locks are working.** Hard-locked execution is a verified control. It is not a substitute for strategy validation.
5. **No weighted overall percentage is given.** Combining these nine categories into one number would hide the failed validation and unimplemented execution gates.

Companion detail, finding-level statuses, and command transcripts: [`DELIVERABLE-A-INDEPENDENT-SYSTEM-AUDIT.md`](DELIVERABLE-A-INDEPENDENT-SYSTEM-AUDIT.md).

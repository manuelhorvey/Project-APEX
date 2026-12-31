# Project APEX Handover

## Status refresh: 2026-12-31

Verified on 2026-12-31 against `origin/develop` at `76f7c2b` (PR #54). The sections below this refresh were written on 2025-12-25 against `8d302b2` and are kept as history. Where they disagree with this refresh, this refresh is current. The capability matrix is [`docs/status/CAPABILITIES.md`](docs/status/CAPABILITIES.md).

**Safety invariant (unchanged):** live and demo broker order execution remain hard-locked behind `apex.execution.ExecutionInterlock`. Live order sending stays disabled. PR #55 added an MT5 DEMO order path that is shipped disabled behind the interlock and four write-bridge guards; it has not been executed.

### Merged since the 2025-12-25 handover

| PR | Summary |
| --- | --- |
| #25 | Handover, task registry, README/charter updates |
| #26 | Local calendar snapshots wired into settings, pipeline and CLI |
| #27, #30 | Trade-management 162-run harness and costed evaluation (results committed later in PR #61) |
| #28 | Read-only dual-run harness: runtime vs `apexbt`/`apexlive` |
| #29, #33, #34 | Audits |
| #31 | Random signing keys, intent-bound signatures, simulated flatten |
| #35 | Visual analytics |
| #36, #38 | Ghost positions, JPY FX, calendar entry gate, PnL fixes |
| #39 | Relaxed rolling drawdown defaults (superseded by #42) |
| #40 | Tier-1 shadow profiles, mean reversion, pre-trade hygiene |
| #42 | Owner decision 2026-12-31 08:33 GMT: hard 4% / 6% rolling halts restored; charter limits are hard ceilings (ADR-0008) |
| #43, #46 | Scalping decision layer (ADR-0009) and capital-aware sizing (ADR-0010) |
| #44, #49, #50 | Research pre-registration and documentation protocol |
| #48 | Public economic calendar as the default entry gate (ADR-0011) |
| #45 | Decision expiry, corrupt risk-state halt, no default modification signing key, explicit `reduce_only`, calendar fail-closed status |
| #47 | `data_source` selects historical, read-only MT5 bridge or Binance public feeds for `apex run-shadow` |
| #51 | Coverage for hygiene, mean reversion, portfolio sizing and pipeline |
| #52 | Operational handbook and documentation synchronization gate |
| #53 | Scalping 4-fold walk-forward edge test and hashed results |
| #55 | MT5 DEMO write bridge, demo adapter and coordinator, shipped disabled; demo micro-order verification runbook |
| #54 | Capabilities matrix, ADR-0006 cut-over plan, HANDOVER and registry refresh, drift-parity CI job |
| #56 | Capital-aware sizing wired into the scalping execution pipeline |
| #57 | Scalping evidence registry: 0 of 85 pairs approved |

### Scalping research and demo account

- The scalping walk-forward verdict is **NO TRADE**: 0 of 85 strategy×symbol pairs passed the pre-registered criteria ([`research/scalping/results/RESULTS.md`](research/scalping/results/RESULTS.md)).
- PR #57 added the scalping evidence registry, which holds 0 approved pairs out of 85. All scalping setups remain vetoed.
- The Exness Pro demo balance is now **$504.31** (previously $54.31), as reported on 2026-12-31. The committed scalping results were measured at $54.31. The higher demo balance does not change the NO TRADE verdict or authorize broker orders.

### Corrections to the 2025-12-25 text

- Risk: the charter limits are hard configuration ceilings. Looser values and non-hard rolling actions are rejected; tighter values are allowed.
- Calendar: the adapter is wired into runtime and CLI (#26, #38). PR #48 (ADR-0011) made a refreshed public ForexFactory snapshot the default entry gate; a missing, stale or uncovered snapshot blocks new entries, and `CycleReport.calendar_status` reports the calendar state (#45).
- Feeds: `apex run-shadow` honours each book's `data_source`. Live sources are read-only.
- Drift: `DriftMonitor` is not invoked by `ApexPipeline`.
- ADR-0006 is written as a Proposed cut-over plan from `research/live` `apexlive` to `src/apex` runtime, gated on dual-run parity.
- README refresh is owned by the documentation stream and is not changed here.

### feat/apex-integration retirement

- The uncommitted `src/apex/runtime/pipeline.py` diff and the untracked `research/live/scripts/dual_run_apex_parity.py` from the integration worktree were archived on 2026-12-31 in `/workspace/apex-archive/apex-integration-2026-12-31/`.
- Assessment: the remote branch `feat/apex-integration` (`9ad1414`) is not protected. Its runtime content landed through PR #21. The archived pipeline diff adds a close path inferred from `risk_usd == 0.0` and an opposite-side position, which conflicts with the explicit `reduce_only` semantics from PR #45, plus an optional `record_cycle_events` switch. Its ghost-position cleanup is covered by PR #36. The archived parity script is superseded by the dual-run harness from PR #28. Nothing was ported.
- The remote branch `feat/apex-integration` was deleted at 09:20 GMT on 2026-12-31. The archive remains at `/workspace/apex-archive/apex-integration-2026-12-31/`.

### Still open

- Committed 2025-to-present dual-run parity results (gate for ADR-0006).
- Committed 162-run trade-management results.
- `feat/apex-integration` was deleted at 09:20 GMT on 2026-12-31 and archived at `/workspace/apex-archive/apex-integration-2026-12-31/`.
- `main` remains foundation-only pending owner approval.

---


Verified on 2026-12-25 against `origin/develop` at `8d302b2edd4e3ff2b89d463eed67fb816e01e134`. Wave 2 closed at `57c758f` (PR #20). Wave 1 streams then merged PRs #21–#24. Re-run [Verification](#6-verification) before treating a later commit as equivalent.

Machine-readable work tracking: [`docs/governance/task-registry.json`](docs/governance/task-registry.json). Architecture decisions: [`docs/decisions/`](docs/decisions/).

**Safety invariant:** live and demo broker order execution remain hard-locked behind `apex.execution.ExecutionInterlock`. `ApexPipeline` refuses `LIVE_BROKER` mode. Nothing in this repository is authorized to place orders.

## 1. Git topology

| Ref | SHA | Role |
| --- | --- | --- |
| `origin/main` | `375f662f54266e575b473cbed23c4a06c3fb3997` | GitHub default branch. Foundation only: `chore(repo): initialize project structure`. |
| `origin/develop` | `8d302b2edd4e3ff2b89d463eed67fb816e01e134` | Integration branch. Merge commit for PR #24. PRs #1–#24 are merged here. |
| Wave 2 close | `57c758fcbef41225a489b328f141b3d87463da32` | Merge commit for PR #20. Historical baseline used by the Phase 1 audit. |
| `origin/feat/apex-integration` | `9ad14141a0335edde3f3959eb38601c4ae5b27f7` | Historical unmerged tip. Its runtime work was rebased and landed as PR #21. Do not merge this unrebased branch. |

Facts that follow from that topology:

- Production work lives on `develop`. `main` remains foundation-only.
- At the Phase 1 audit, `feat/apex-integration` was 1 commit ahead of merge-base `7b18e4c` (PR #19) and 11 commits behind `57c758f`, so it did not contain trade management. PR #21 replayed that work onto `develop` and preserved PR #20.
- No Git tags exist. No pull requests were open at this verification.

Merged pull requests into `develop` (Wave 2 and Wave 1):

| PR | Title | Merge commit |
| --- | --- | --- |
| #13 | feat: APEX production package foundation (wave 2) | `c12a871` |
| #14 | feat(monitoring): monitoring, governance and operational CLI (wave 2 stream 5) | `cd1f52d` |
| #15 | feat(data,brokers): implement feeds, bar store, DQ gate, broker profiles, and read-only MT5 bridge | `3c94d5f` |
| #16 | feat(risk): implement independent risk authority, kill switch, durable state, and IPC | `fc761ce` |
| #17 | feat(alpha): implement strategies, regimes, selection, and portfolio packages | `befe357` |
| #18 | feat(execution): implement OMS, WP-10 execution simulator, and state reconciliation | `d83f0fe` |
| #19 | feat(core): wave 2 contract batch | `7b18e4c` |
| #20 | feat(trade-management): implement enterprise trade-management & capital-protection subsystem (ADR-0007) | `57c758f` |
| #21 | feat(integration): rebase apex.runtime, CLI shadow/replay, and XAUUSD session fix onto develop | `784ff83` |
| #22 | fix(tests): pass frozen timestamp to apexlive in drift parity test | `cb9e152` |
| #23 | feat(trade-management): add economic calendar adapter and safe event-risk policies | `46257f4` |
| #24 | feat(runtime): wire trade management (default OFF) and close reconciler sl=0 gap | `8d302b2` |

PRs #1–#12 (research gates, live shadow, audit fixes) are also merged on `develop`. GitHub Actions CI on `8d302b2` completed successfully.

## 2. Component status on current `develop`

Research Gates 1–3C are complete and independently audited. No strategy has passed the cumulative multiple-testing bar. Shadow candidates remain labelled **SHADOW MODE — exploratory**. See [`docs/status/AUDIT-2026-12-25.md`](docs/status/AUDIT-2026-12-25.md).

### 2.1 Strategies, regimes, selection, portfolio

Present under `src/apex/strategies`, `src/apex/regimes`, `src/apex/selection`, and `src/apex/portfolio`.

- Nine live-shadow candidates plus portfolio replica `BTC_T09_H4_STOP3`.
- `CausalTrendVolRegimeClassifier`.
- `EqualWeightSelector` is authoritative. Bayesian and bandit challengers have zero authority.
- `EqualWeightPortfolioConstructor` emits `OrderIntent` objects only.
- Stream notes: [`docs/engineering/streams/alpha.md`](docs/engineering/streams/alpha.md).

### 2.2 Data and brokers

Present under `src/apex/data` and `src/apex/brokers`. Fail-closed quality gate, SQLite bar store, Binance public feed, historical loader, read-only MT5 feed and bridge.

PR #21 added `EXNESS_METALS_SCHEDULE` so Exness XAUUSD/XAGUSD Friday 22:00 / Sunday 20:00 boundary bars are not treated as weekend closures.

Stream notes: [`docs/engineering/streams/data.md`](docs/engineering/streams/data.md).

### 2.3 Risk authority and hard-locked live adapter

`IndependentRiskAuthority` enforces owner limits: 1% per trade, 2% aggregate open risk, 4 concurrent positions, 2.5% daily drawdown halt, 4% / 5-day and 6% / 20-day rolling breakers, minimum 1:2.5 reward-to-risk when a target is present.

`ExecutionInterlock` defaults to simulated mode. `Mt5LiveBrokerAdapter` remains a hard-locked skeleton. Stream notes: [`docs/engineering/streams/risk.md`](docs/engineering/streams/risk.md), [`docs/engineering/streams/exec.md`](docs/engineering/streams/exec.md).

### 2.4 Execution, simulation, reconciliation

OMS requires a verified HMAC-SHA256 `RiskDecision`. `RealisticExecutionSimulator` implements WP-10. The exploratory report is [`docs/engineering/streams/exec-simulation-report.md`](docs/engineering/streams/exec-simulation-report.md); those figures are consistency checks, not a validation claim.

PR #24 closed the earlier `sl=0` gap: `DefaultReconciler` now flags any open local or broker position whose stop is missing, non-finite, or not strictly positive as `UNPROTECTED_POSITION` (CRITICAL).

### 2.5 Trade management

`apex.trade_management` (ADR-0007, PR #20) includes composable rules, state machine, persistence, protection verifier, and the owner-approved emergency default (re-place stop; flatten and halt if unconfirmed). The `apexbt` hook defaults to `None` (OFF).

PR #24 wired trade management into `ApexPipeline` behind `trade_management_enabled`, which defaults to `False` on both `ApexSettings` and `RuntimeConfig`. Enabling it does not unlock live execution.

Engineering reference: [`docs/engineering/trade-management.md`](docs/engineering/trade-management.md).

### 2.6 Runtime integration

PR #21 landed `src/apex/runtime/` on `develop`:

- `ApexPipeline` wires data → quality gate → strategies/regime → selection → portfolio → risk → OMS → simulated broker → reconciler → ledger/monitoring.
- CLI commands `apex run-shadow` and `apex replay`.
- Fixture end-to-end tests in `tests/integration/test_runtime_e2e.py`.
- Pipeline refuses `LIVE_BROKER`.

Trade management is wired default OFF (PR #24). Still missing: committed 2025-to-present `apex.runtime` dual-run artefacts versus `apexbt`/`apexlive`. The Engine 02 file `research/live/reports/shadow_p1_p3_replay_parity.json` is a different comparison. The running paper shadow remains Engine 02 (`research/live`).

Integration checklist: [`docs/engineering/streams/integration.md`](docs/engineering/streams/integration.md).

### 2.7 Monitoring, governance, CLI

Hash-chained ledgers, anchoring, drift monitor, supervisor, model registry, operational CLI, and [`docs/runbooks/`](docs/runbooks/). PR #22 fixed the drift parity test so both sides use one frozen timestamp.

### 2.8 Economic calendar

PR #23 added `src/apex/trade_management/calendar.py` and [`docs/engineering/economic-calendar.md`](docs/engineering/economic-calendar.md).

- Snapshot feeds: JSON, CSV, in-memory, optional HTTPS, composite.
- `EconomicCalendarAdapter` implements `EconomicCalendarProvider`.
- Fail-safe default treats an unassessed calendar as an active HIGH window.
- Null/Static providers remain for tests.

The adapter is wired into `apex.runtime`, the default scalping execution agent and the CLI. `apex calendar refresh` writes a cached local snapshot from ForexFactory's free public weekly export; runtime and scalping use it by default and block entries if it is missing or older than 24 hours (configurable). No downloaded data or credentials are stored in the repository. See [the calendar runbook](docs/runbooks/economic-calendar.md). The separate research shadow engine in `research/live` does not consume this snapshot.

### 2.9 MT5 / Wine / Vault versus local runtime

In Git: read-only MT5 bridge, feeds, research export scripts, and `research/live/scripts/*.sh`. Secrets load from environment variables or the owner's vault via `SecretStr`. There is no Vault client in the repository.

Not in Git and not present on this verification VM: historical parquet/raw datasets, Fedora 43 / Wine / MT5 host runtime, `/workspace/mt5`.

## 3. Verified tests and coverage

Environment: `uv` 0.14.0, CPython 3.11.18.

### 3.1 Current `develop` (`8d302b2`)

| Check | Result |
| --- | --- |
| `uv run --no-sync ruff check .` | All checks passed |
| `uv run --no-sync ruff format --check .` | 413 files already formatted |
| `uv run --no-sync mypy` | Success: no issues found in 143 source files |
| Root pytest, `research/live/.venv` absent (CI-equivalent) | **324 passed, 2 skipped**, **90.17%** coverage |
| Root pytest, `research/live/.venv` present | **325 passed, 1 skipped**, **90.43%** coverage |
| `apexbt` | **56 passed** |
| `apexlive` | **54 passed** |

Skipped tests:

- Always: `tests/integration/test_trade_management_apexbt_parity.py` when pandas is absent from the root environment.
- CI-equivalent only: drift parity helper skips when `research/live/.venv` is absent.

The clock-sensitivity bug in `test_monitoring_drift.py` was reproduced on `57c758f` and is fixed on current `develop` by PR #22.

### 3.2 Historical Wave 2 baseline (`57c758f`)

Recorded by the Phase 1 audit and re-run during this stream, CI-equivalent root job:

- **244 passed, 2 skipped**, **90.60%** coverage
- `apexbt` 56 passed; `apexlive` 54 passed
- With `research/live/.venv` present, the drift parity test failed because production pinned `now=2026-12-25 18:00 UTC` while `apexlive` used wall-clock time (`FEED_STALENESS` on `T09_BTC_H1_CENT`)

## 4. Open blockers and missing artefacts

| ID | Blocker | Evidence on current `develop` |
| --- | --- | --- |
| B-162 | Closed: the canonical 162-cell trade-management evaluation is committed (PR #61). | 0 of 162 adopted; follow-up PR #87 adopted 0 of 63. `trade_management_enabled` stays default `False`. |
| B-PARQUET | Historical parquet/raw datasets are gitignored and local-only. | `.gitignore`; Gate 3 manifest is tracked, bars are not. |
| B-CALENDAR | Calendar adapter exists (PR #23) but is not wired into runtime/CLI, and no authorized live snapshot source is configured. | [`docs/engineering/economic-calendar.md`](docs/engineering/economic-calendar.md) §7. |
| B-DUALRUN | Committed, result `divergence`. | [`research/dual_run/results/exness-2025-to-present/PARITY_FINDINGS.md`](research/dual_run/results/exness-2025-to-present/PARITY_FINDINGS.md). Parity is not achieved; ADR-0006 gate 1 is not met. |
| B-MT5-HOST | Fedora 43 / Wine / MT5 / Vault local machine is not connected. | Scripts exist; host runtime does not. |
| B-ADR-0006 | ADR slot `0006` is vacant. | [`docs/decisions/README.md`](docs/decisions/README.md). |
| B-MAIN | `main` is still foundation-only. | Promotion requires owner approval. |
| B-LIVE | Live/demo execution remains hard-locked. | `ExecutionInterlock`; [`docs/runbooks/paper-trading-enablement.md`](docs/runbooks/paper-trading-enablement.md). |

Also missing as cited files: `audit.md` (ADR-0007) and `design.md` (trade-management history). Do not invent replacements.

## 5. ADR-0006

ADRs `0001`–`0005` and `0007` exist. Slot `0006` is empty.

The only in-repo reference is the unchecked PR C item in [`docs/engineering/streams/integration.md`](docs/engineering/streams/integration.md). No ADR-0006 title or decision text was committed. This handover does **not** invent an architectural decision for that slot. ADR-0005 and ADR-0007 remain the production-architecture records.

## 6. Verification

```bash
git fetch origin main develop
git rev-parse origin/main origin/develop
# expect main=375f662… develop=8d302b2… at this handover

uv sync --locked --python 3.11
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy
uv run --no-sync pytest --cov=src/apex --cov-report=term-missing --cov-fail-under=85
```

On `8d302b2`, CI-equivalent pytest (no `research/live/.venv`) is **324 passed, 2 skipped**, **90.17%**. With the live venv present: **325 passed, 1 skipped**, **90.43%**.

```bash
cd research/gate3/harness && uv sync --locked --extra dev --python 3.11 && uv run --no-sync pytest
cd research/live && uv sync --locked --extra dev --python 3.11 && uv run --no-sync pytest
```

Expect 56 and 54 passed.

## 7. Prioritized next actions

Do not redo Wave 2 package work or the already-merged Wave 1 streams (runtime rebase, drift-clock fix, calendar adapter, trade-management wiring, reconciler `sl=0` fix).

1. Land this documentation truth-up onto `develop`.
2. Done: the economic calendar is wired into runtime/CLI and uses the public ForexFactory weekly export by default ([ADR-0011](docs/decisions/0011-public-economic-calendar.md)). Keep Null/Static providers for tests. Never commit API keys.
3. Done: the 162 trade-management backtests are committed (PR #61); 0 of 162 adopted. Keep `trade_management_enabled` default OFF.
4. Done: `apex.runtime` 2025-to-present dual-run artefacts are committed; result `divergence`. Resolve the runtime fill-timing and DQ holiday-gap findings before any ADR-0006 cut-over.
5. Restore local parquet datasets from recorded sources. Do not commit parquet.
6. Connect the owner's Fedora / Wine / MT5 host with the existing read-only scripts. Document local paths. Add Vault authentication only if the owner wants more than environment/`SecretStr`.
7. Promote `develop` to `main` only with explicit owner approval. WP-11 demo paper trading remains blocked on the paper-trading checklist.
8. Author ADR-0006 only if the owner approves a decision for that slot.

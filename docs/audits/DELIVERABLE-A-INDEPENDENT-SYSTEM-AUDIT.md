# Deliverable A — Independent System Audit

| Field | Value |
| --- | --- |
| Programme | Project APEX Independent System Audit & Live-Trading Readiness Programme |
| Deliverable | A — Independent System Audit |
| Audit pin | `origin/develop` at `eaf0e4209ecc858761eb897268253490a4dd94d1` |
| Pin subject | `feat(research): add read-only dual-run comparison harness (#28)` |
| GitHub default branch | `origin/main` at `375f662f54266e575b473cbed23c4a06c3fb3997` (foundation only) |
| Audit date | 2026-12-25 (UTC) |
| Auditor stance | Read-only inspection of the pinned `develop` tree, plus recorded verification commands on this audit VM |
| Companion | [`DELIVERABLE-B-READINESS-SCORECARD.md`](DELIVERABLE-B-READINESS-SCORECARD.md) |

This audit distinguishes **implemented**, **partially implemented**, **documented**, **proposed**, **missing**, and **unverified** components. Documentation, unit tests, CI passes, and backtests are treated as engineering evidence. They are not treated as live profitability or live execution reliability.

Every finding uses exactly one of these statuses: `VERIFIED COMPLETE`, `PARTIALLY COMPLETE`, `DOCUMENTED ONLY`, `NOT IMPLEMENTED`, `FAILED`, `NOT TESTED`, `NOT VERIFIABLE`.

No overall completion percentage is assigned.

---

## Status vocabulary

| Status | Meaning in this audit |
| --- | --- |
| `VERIFIED COMPLETE` | The claimed capability is present in the pinned tree and was confirmed by inspection and/or a recorded command. |
| `PARTIALLY COMPLETE` | Some required pieces exist; a material remainder is missing, default-off, or not empirically closed. |
| `DOCUMENTED ONLY` | The claim lives in prose, a runbook, or a stale document, without matching current-tree behaviour or without host evidence. |
| `NOT IMPLEMENTED` | The capability is absent from the pinned tree. |
| `FAILED` | The capability was exercised or evaluated and did not meet its documented gate. |
| `NOT TESTED` | The capability exists or is in progress, but the required empirical test has not produced a result. |
| `NOT VERIFIABLE` | The claim cannot be independently confirmed from this audit VM or from Git at the pin. |

---

## Evidence classes used in this audit

| Class | What it is | What it is not |
| --- | --- | --- |
| Git / source | Files and commits reachable at `eaf0e4209ecc858761eb897268253490a4dd94d1` | Live host state |
| CI | GitHub Actions check runs on that SHA | Live trading evidence |
| Audit-VM commands | `uv run ruff check .`, `uv run mypy`, `uv run pytest`, plus supporting checks recorded below | Broker connectivity |
| Committed research reports | Gate 1–3C artefacts under `research/` | Fresh out-of-sample proof |
| Box-run evidence | Owner-supplied, labelled results from a research box **outside CI**. This VM did not re-execute those pulls or studies. | Independently re-hashed parquet on this VM |

### Box-run evidence (outside CI; not fabricated by this audit)

The following items were supplied as verified external box-run evidence. They are recorded here as **box-run evidence outside CI**. This audit VM had no Exness parquet tree, no MT5 host, and no dual-run output directory, so the parquet hashes and 162-run checkpoint files were **not re-verified on this VM**.

1. **Exness MT5 demo historical pull (read-only).** Account `436921728` / server `Exness-MT5Trial9`. Completed for 21 instruments × 4 timeframes = 84 parquet files. Reported quality: 0 NaNs, 0 OHLC inversions, 0 duplicates, SHA-256 verified, coverage 2025-01-01 to 2026-12-24/25. Caveat: pre-July-2021 MT5 H4/H1/M15 files contain only 1 daily bar per day; NATGAS intraday starts 2022-03-20. Expansion to 34 instruments (13 additional FX crosses) and live contract specs is in progress.
2. **First execution of PR #27 `research/trade_management/run_162_study.py`.** Completed 162/162 runs deterministically with verified hashes. Critical gaps observed on that box run: the harness manages only the first signal per file (`trade_count = 1`); `performance_claim: null`; no Sharpe, return, max drawdown, profit factor, costs, or walk-forward; 6/9 strategies entered before July 2021 on daily-bar-only stretches; `fixed_trail` defaulted to `distance_price=0.0` (no-op); `event_risk` had no event feed; `P1_NZDJPY_SQZ_H4_STD` auxiliary `USDJPY` was not loaded; `DEFAULT_SPEC` hardcoded `tick_size=0.01`, `digits=2`. Therefore **no trade-management variant clears the empirical gate**, and `trade_management_enabled` remains `False`.
3. **PR #28 dual-run.** `research/dual_run/` merged at `eaf0e420`. The 2025-to-present Exness dual-run is currently executing. Results are not in. Dual-run empirical parity is `NOT TESTED` / in progress. This audit does not claim parity.

---

## 1. Executive verdict

**Project APEX at `eaf0e420` is a research and paper-shadow platform with a hard-locked live execution path. It is not ready for demo or live trading, and it is not a statistically validated trading system.**

| Question | Answer | Status | Evidence |
| --- | --- | --- | --- |
| Can the repository place live or demo MT5 orders today? | No. Live routing is hard-locked, the pipeline refuses `LIVE_BROKER`, and the MT5 bridge is read-only. | `VERIFIED COMPLETE` (as a safety lock) | `src/apex/execution/interfaces.py`; `src/apex/runtime/pipeline.py` L187–197; `src/apex/brokers/mt5_bridge/whitelist.py`; `tests/unit/test_execution_interlock.py` |
| Has any strategy passed the documented combined DSR ≥ 0.95 bar? | No. Registry stage 5 count is 0. | `FAILED` | `research/registry/strategy_registry.md`; `research/gate3b/Z-audit/audit.md`; `research/gate3c/selection/report.md` |
| Has trade management passed its empirical evidence gate? | No. Box-run 162/162 execution did not produce gate metrics, and no variant cleared the gate. | `FAILED` | Box-run evidence item 2; `docs/engineering/trade-management.md` §5; `src/apex/config/settings.py` `trade_management_enabled=False` |
| Has `apex.runtime` 2025-to-present Exness dual-run parity been shown? | No. Harness is merged; empirical run is in progress; no committed parity artefacts. | `NOT TESTED` | `eaf0e420`; `docs/engineering/dual-run-harness.md`; `git ls-files research/dual_run` (code only) |
| Can the system be trusted with real money today? | No. | `FAILED` (live-trading readiness) | Sections 6–9 of this deliverable |

CI success on this pin shows that the recorded lint, type, unit, and research-package tests passed. CI success is not evidence of live profitability or live execution reliability.

---

## 2. Verified current project state

### 2.1 Git topology

| Finding | Status | Evidence |
| --- | --- | --- |
| Audit pin is `origin/develop` `eaf0e4209ecc858761eb897268253490a4dd94d1` | `VERIFIED COMPLETE` | `git fetch origin develop`; `git rev-parse origin/develop` |
| `origin/main` remains foundation commit `375f662f54266e575b473cbed23c4a06c3fb3997` | `VERIFIED COMPLETE` | `git rev-parse origin/main` |
| No Git tags exist | `VERIFIED COMPLETE` | `git tag -l` (empty) |
| PRs #25–#28 landed on `develop` after the handover pin `8d302b2` | `VERIFIED COMPLETE` | `git log 8d302b2..eaf0e420`: #25 `755294b`, #26 `0022ec9`, #27 `9aa85b3`, #28 `eaf0e42` |
| GitHub Actions on `eaf0e420` completed successfully for all four CI jobs | `VERIFIED COMPLETE` | Check runs: Lint/type-check/test; Security dependency audit; Gate 3 harness; Engine 02 live shadow — all `conclusion: success` |

Post-handover merges on the pin:

| PR | Merge / commit | Subject |
| --- | --- | --- |
| #25 | `755294b` | Handover documentation truth-up at `8d302b2` |
| #26 | `0022ec9` / `6bcdd03` | Wire economic calendar adapter into settings, pipeline, and CLI |
| #27 | `9aa85b3` / `a59a318` | Deterministic 162-run trade-management harness |
| #28 | `eaf0e42` | Read-only dual-run comparison harness |

### 2.2 Recorded verification commands (this audit VM)

Environment observed: `uv 0.9.18`, CPython `3.11.14`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`. Install: `uv sync --locked --python 3.11`.

| Command | Observed output | Status |
| --- | --- | --- |
| `uv run ruff check .` | `All checks passed!` | `VERIFIED COMPLETE` |
| `uv run ruff format --check .` | `447 files already formatted` | `VERIFIED COMPLETE` |
| `uv run mypy` | `Success: no issues found in 149 source files` | `VERIFIED COMPLETE` |
| `uv run pytest` with `research/live/.venv` absent (CI-equivalent root job) | `366 passed, 4 skipped, 8 warnings in 7.47s` | `VERIFIED COMPLETE` |
| `uv run pytest --cov=src/apex --cov-report=term-missing --cov-fail-under=85` with live venv absent | `366 passed, 4 skipped`; `Total coverage: 90.06%`; `Required test coverage of 85% reached` | `VERIFIED COMPLETE` |
| `uv run pytest` with `research/live/.venv` present | `369 passed, 1 skipped, 8 warnings in 10.28s` | `VERIFIED COMPLETE` |
| Coverage pytest with live venv present | `369 passed, 1 skipped`; `Total coverage: 90.30%` | `VERIFIED COMPLETE` |
| `pip-audit` on exported prod and dev locks | `No known vulnerabilities found` (both) | `VERIFIED COMPLETE` |
| `research/gate3/harness` ruff / mypy / pytest | ruff passed; `Success: no issues found in 23 source files`; `56 passed in 8.71s` | `VERIFIED COMPLETE` |
| `research/live` ruff / mypy / pytest | ruff passed; `Success: no issues found in 33 source files`; `54 passed in 24.02s` | `VERIFIED COMPLETE` |

CI-equivalent skips observed when `research/live/.venv` was absent:

- `tests/integration/test_trade_management_apexbt_parity.py:22: could not import 'pandas': No module named 'pandas'`
- `tests/unit/test_dual_run_harness.py:492: research/live/.venv is required before CLI load checks`
- `tests/unit/test_dual_run_harness.py:547: research/live/.venv is absent; runtime-only and metrics checks ran`
- `tests/unit/test_monitoring_drift.py:51: research/live environment not synced`

With the live venv present, the remaining skip was the pandas-dependent apexbt parity test, because the root environment still lacked pandas.

Eight `DeprecationWarning`s were emitted for `Passing extended_limits directly to IndependentRiskAuthority`.

`HANDOVER.md` still records CI-equivalent pytest at `8d302b2` as **324 passed, 2 skipped**, **90.17%**. That figure is historical. Current observed counts on `eaf0e420` are the table above.

### 2.3 Documentation versus pin

| Finding | Status | Evidence |
| --- | --- | --- |
| `HANDOVER.md` is pinned to `8d302b2` and still lists calendar runtime wiring, 162-run tree, and dual-run harness as open in the pre-#26/#27/#28 sense | `PARTIALLY COMPLETE` | `HANDOVER.md` header and §4 B-CALENDAR / B-162 / B-DUALRUN |
| `README.md` and `CHANGELOG.md` still describe `develop` at `8d302b2` and omit PRs #26–#28 | `PARTIALLY COMPLETE` | `README.md` Current status; `CHANGELOG.md` Unreleased |
| `docs/governance/task-registry.json` `verified_against.sha` is `8d302b2`; PHASE-07 still says `0/162`; APEX-CAL-WIRE still `Pending` | `PARTIALLY COMPLETE` | `docs/governance/task-registry.json` |
| `docs/engineering/trade-management.md` §5 still says the calendar adapter is not wired into runtime or CLI | `DOCUMENTED ONLY` (stale relative to PR #26) | `docs/engineering/trade-management.md` L79; contradicted by `src/apex/runtime/calendar.py` and `tests/integration/test_runtime_calendar_wiring.py` |
| `SECURITY.md` still says the project “contains no broker connections, no execution code” | `DOCUMENTED ONLY` (stale) | `SECURITY.md` L5; contradicted by `src/apex/execution/`, `src/apex/brokers/mt5_bridge/` |
| ADR slot `0006` remains vacant | `NOT IMPLEMENTED` | `docs/decisions/README.md`; no `docs/decisions/0006-*.md` |

This audit does not modify those files. Parallel documentation work owns them.

### 2.4 What this VM could not see

| Item | Status | Evidence |
| --- | --- | --- |
| Bulk historical parquet / raw datasets | `NOT VERIFIABLE` on this VM | `.gitignore` ignores `*.parquet` except three harness fixtures; `git ls-files '*.parquet'` lists only those three fixtures; no Exness tree under `/workspace` on this VM |
| Fedora 43 / Wine / MT5 / Vault host runtime | `NOT VERIFIABLE` | Host paths referenced in `research/live/README.md` and `src/apex/brokers/mt5_bridge/server.py`; host not present here |
| Live Engine 02 process, heartbeat, and current ledgers | `NOT VERIFIABLE` | Runtime artefacts documented as living under `/workspace/apex-shadow/`, which is absent on this VM |
| Box-run parquet SHA-256 set and 162-run checkpoint files | `NOT VERIFIABLE` on this VM | Box-run evidence items 1–2; files not in Git and not on this VM |
| Dual-run 2025-to-present Exness results | `NOT TESTED` | Box-run evidence item 3; no `dual_run_parity.json` in Git |

---

## 3. Implemented versus planned capability matrix

Charter gates and production layers versus the pin. “Planned” means the charter, ADRs, handover blockers, or engineering notes name the capability.

| Capability | Planned source | Current result | Status | Evidence |
| --- | --- | --- | --- | --- |
| Gate 1 catalogue | `docs/project-charter.md` | 77 catalogue entries | `VERIFIED COMPLETE` | `research/strategy-catalogue/gate1-catalogue.json` `"entries": 77` |
| Gate 2 elimination + independent audit | Charter; Gate 2 reports | 11 class-1 candidates advanced conditionally; independent audit 66 CONFIRM / 11 CHALLENGE / 0 OVERTURN | `VERIFIED COMPLETE` | `research/reports/synthesis/gate2/gate2-final.md`; `research/reports/independent-reviews/gate2/audit.md` |
| Gate 3 / 3B / 3C quantitative work | Charter | Reports, harness, independent 3B audit, 3C selection study committed | `VERIFIED COMPLETE` as research artefacts | `research/gate3/`; `research/gate3b/`; `research/gate3c/` |
| Gate 4 system synthesis | Charter | Not started as a ratified gate | `NOT IMPLEMENTED` | `README.md` Gates 4–5 row; no Gate 4 deliverable tree |
| Gate 5 final ratification | Charter | Not started | `NOT IMPLEMENTED` | Same |
| Combined DSR ≥ 0.95 validation | Registry stage 5; Gate 3C | 0 strategies pass | `FAILED` | `research/registry/strategy_registry.md` |
| Production package `src/apex` | ADR-0005 | Domain through CLI, runtime, trade management present | `VERIFIED COMPLETE` as code | `src/apex/` (104 Python files observed) |
| Independent risk authority | Charter limits; ADR-0005 | Owner limits implemented in `RiskLimitsConfig` and `IndependentRiskAuthority` | `VERIFIED COMPLETE` as simulated enforcement | `src/apex/config/settings.py`; `src/apex/risk/authority.py`; `tests/unit/test_risk_core.py` |
| OMS + WP-10 simulator + reconciler | Wave 2 PR #18 | Implemented against simulated brokers | `VERIFIED COMPLETE` as simulation | `src/apex/execution/`; `src/apex/simulation/`; `src/apex/reconciliation/` |
| Live/demo MT5 order routing | Charter later stage; WP-11 | Skeleton refuses; pipeline refuses `LIVE_BROKER` | `NOT IMPLEMENTED` (intentionally locked) | `src/apex/execution/live_adapter.py`; `pipeline.py` |
| Read-only MT5 bridge | PR #15 | Whitelist + blocked order prefixes | `VERIFIED COMPLETE` as code | `src/apex/brokers/mt5_bridge/whitelist.py`; `tests/unit/test_brokers_mt5_bridge.py` |
| `apex.runtime` pipeline + CLI shadow/replay | PR #21 | Present; fixture e2e tests | `VERIFIED COMPLETE` as simulated runtime | `src/apex/runtime/`; `tests/integration/test_runtime_e2e.py` |
| Trade-management subsystem | ADR-0007; PR #20 | Rules, state machine, protection, emergency default | `VERIFIED COMPLETE` as code, default OFF | `src/apex/trade_management/`; `trade_management_enabled` default `False` |
| Trade-management empirical gate | `docs/engineering/trade-management.md` §5 | Box-run 162/162 harness execution did not meet the gate | `FAILED` | Box-run evidence item 2; `research/trade_management/engine.py` |
| Economic calendar adapter | PR #23 | Snapshot feeds and fail-safe adapter | `VERIFIED COMPLETE` as library | `src/apex/trade_management/calendar.py` |
| Calendar runtime/CLI wiring | PR #26 | Wired; default unconfigured source uses `NullCalendarProvider` | `PARTIALLY COMPLETE` | `src/apex/runtime/calendar.py`; no authorized live vendor snapshot in Git |
| 162-run pre-registration harness | PR #27 | Manifest + synthetic CI path committed; Git manifest still `completed_runs: 0` | `PARTIALLY COMPLETE` | `research/trade_management/preregistered_manifest.json`; box-run 162/162 not committed |
| Dual-run harness | PR #28 | Code and synthetic tests committed | `PARTIALLY COMPLETE` | `research/dual_run/`; `tests/unit/test_dual_run_harness.py` |
| Dual-run 2025-to-present Exness parity | PHASE-08 / B-DUALRUN | In progress on the research box; results not in | `NOT TESTED` | Box-run evidence item 3 |
| Engine 02 paper shadow | ADR-0004 | Code, tests, forecasts, committed replay-parity JSON | `PARTIALLY COMPLETE` | `research/live/`; live process on this VM `NOT VERIFIABLE` |
| 90-day prospective shadow inside forecast bands | Registry promotion rule; paper-trading checklist | Checklist boxes unchecked; duration not evidenced on this VM | `NOT TESTED` | `docs/runbooks/paper-trading-enablement.md`; `research/registry/strategy_registry.md` |
| Authorized live economic-calendar vendor | Calendar docs | No credentials or vendor snapshot shipped | `NOT IMPLEMENTED` | `docs/engineering/economic-calendar.md` §8 |
| Vault client | Handover §2.9 | Secrets via env / `SecretStr` only | `NOT IMPLEMENTED` | No Vault SDK in tree; `src/apex/config/settings.py` |
| `develop` → `main` promotion | Owner authority | `main` still foundation-only | `NOT IMPLEMENTED` | `git rev-parse origin/main` |

---

## 4. Repository and architecture assessment

### 4.1 Layout and layering

| Finding | Status | Evidence |
| --- | --- | --- |
| Production code lives in `src/apex` with ADR-0005 layering | `VERIFIED COMPLETE` | `docs/decisions/0005-production-package-architecture.md`; `src/apex/` |
| Architecture-boundary tests scan `src/apex` imports | `VERIFIED COMPLETE` | `tests/unit/test_architecture_boundaries.py`; included in root pytest |
| Research engines `apexbt` and `apexlive` remain separate packages under `research/` | `VERIFIED COMPLETE` | `research/gate3/harness/`; `research/live/` |
| Dual-run and 162-run harnesses live under `research/`, outside the production wheel | `VERIFIED COMPLETE` | `research/dual_run/`; `research/trade_management/`; `pyproject.toml` packages `src/apex` only |
| Two shadow stacks coexist: Engine 02 (`apexlive`) and production `apex.runtime` | `PARTIALLY COMPLETE` | `research/live/README.md`; `src/apex/runtime/pipeline.py`; dual-run exists to compare them, empirical comparison `NOT TESTED` |

### 4.2 Runtime composition

`ApexPipeline` wires data → fail-closed quality gate → strategies/regime → selection → portfolio → risk → OMS → **simulated** broker → reconciler → ledger/monitoring (`src/apex/runtime/pipeline.py` module docstring and constructor).

| Finding | Status | Evidence |
| --- | --- | --- |
| Pipeline refuses `LIVE_BROKER` and `live_broker_enabled=True` at construction | `VERIFIED COMPLETE` | `src/apex/runtime/pipeline.py` L187–197 |
| Runtime broker is the local simulated adapter | `VERIFIED COMPLETE` | Pipeline constructs `LocalSimulatedBrokerAdapter` / `RealisticExecutionSimulator` |
| Trade management is constructed only when `trade_management_enabled` is true; default is false | `VERIFIED COMPLETE` | `pipeline.py` L398; `src/apex/runtime/config.py` L144–149; `src/apex/config/settings.py` L133–138 |
| Calendar provider is always built; missing `snapshot_path` yields `NullCalendarProvider` | `VERIFIED COMPLETE` | `src/apex/runtime/calendar.py`; `docs/engineering/economic-calendar.md` §7.1 |
| Pipeline docstring lists DriftMonitor, but `pipeline.py` does not import or instantiate a drift monitor | `PARTIALLY COMPLETE` | `pipeline.py` L9 versus body (only that docstring match for DriftMonitor) |
| CLI exposes config, status, ledger verify, backup, kill-switch, suspend/resume, registry, `run-shadow`, `replay` | `VERIFIED COMPLETE` | `src/apex/cli/main.py` parser; module docstring states nothing in the CLI can place orders |

### 4.3 Quality gates

| Finding | Status | Evidence |
| --- | --- | --- |
| Root CI runs ruff, format, mypy, pytest with ≥85% coverage | `VERIFIED COMPLETE` | `.github/workflows/ci.yml`; GitHub check “Lint, type-check and test” success on `eaf0e420` |
| Separate CI jobs cover `apexbt` and `apexlive` | `VERIFIED COMPLETE` | `.github/workflows/ci.yml` jobs `harness` and `live`; both success on the pin |
| Dependency audit job uses `pip-audit --strict` | `VERIFIED COMPLETE` | `.github/workflows/ci.yml` job `security`; this VM also observed `No known vulnerabilities found` |
| CI does not execute the 162-run parquet study or the 2025-to-present Exness dual-run | `VERIFIED COMPLETE` (as a scope limit of CI) | Root tests use synthetic fixtures (`tests/unit/test_tm_162_harness.py`, `tests/unit/test_dual_run_harness.py`); parquet is gitignored |
| `mypy` file count rose from handover’s 143 files at `8d302b2` to 149 files at this pin | `VERIFIED COMPLETE` | This VM: `Success: no issues found in 149 source files` |

### 4.4 Architecture gaps that affect later readiness

| Finding | Status | Evidence |
| --- | --- | --- |
| Live adapter remains an unimplemented skeleton even if the interlock were opened | `NOT IMPLEMENTED` | `src/apex/execution/live_adapter.py` raises `NotImplementedError` after interlock and read-only checks |
| `require_target_for_rr` defaults to `False`, so the 1:2.5 rule applies only when a target is present | `PARTIALLY COMPLETE` | `src/apex/config/settings.py` L55; `src/apex/risk/authority.py` L814–843 |
| OMS decision staleness is disabled in the pipeline (`max_decision_age_seconds=None`) | `PARTIALLY COMPLETE` | `src/apex/runtime/pipeline.py` verifier construction |
| Proposal/state types remain in `apex.trade_management.types` pending domain promotion | `DOCUMENTED ONLY` as a planned cleanup | `docs/engineering/trade-management.md` §5 |

---

## 5. Research progress assessment

### 5.1 Gate status

| Finding | Status | Evidence |
| --- | --- | --- |
| Gate 1 catalogued 77 candidates across 9 families; 66 marked UNVERIFIED at catalogue time | `VERIFIED COMPLETE` | `research/strategy-catalogue/gate1-catalogue.md` |
| Gate 2 advanced 11 class-1 candidates (12 entries) conditionally and eliminated 53 entries | `VERIFIED COMPLETE` | `research/reports/synthesis/gate2/gate2-final.md` |
| Gate 2 independent audit confirmed 66, challenged 11, overturned 0 eliminations | `VERIFIED COMPLETE` | `research/reports/independent-reviews/gate2/audit.md` |
| Gate 2 synthesis README still says the synthesis is “not yet owner-accepted” | `DOCUMENTED ONLY` | `research/reports/synthesis/gate2/README.md` |
| Gate 3 specialist tracks A–D completed with walk-forward and holdout reporting | `VERIFIED COMPLETE` as research reports | `research/gate3/strategies/` |
| Gate 3B instrument discovery and independent Z-audit completed | `VERIFIED COMPLETE` as research reports | `research/gate3b/`; `research/gate3b/Z-audit/audit.md` |
| Gate 3C selection study completed; equal-weight matched or beat adaptive methods tested | `VERIFIED COMPLETE` as a research report | `research/gate3c/selection/report.md` |
| Gates 4 and 5 not started | `NOT IMPLEMENTED` | Charter programme table; `README.md` |

### 5.2 Lifecycle registry

| Finding | Status | Evidence |
| --- | --- | --- |
| Registry lists 87 candidates; stage 5 OUT-OF-SAMPLE VALIDATED = 0; stage 6 EXECUTION SIMULATED = 0; stage 7 SHADOW MODE = 9 | `VERIFIED COMPLETE` | `research/registry/strategy_registry.md` stage-count table |
| Registry states that a strategy must never skip stages, and also records that the shadow set skipped stages 5–6 | `PARTIALLY COMPLETE` | Same file, lines 5–7 and the stage-skipping note |
| Shadow label is `SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed)` | `VERIFIED COMPLETE` | `research/registry/strategy_registry.md` |
| WP-10 report is labelled exploratory consistency check, not a validation claim | `VERIFIED COMPLETE` as documentation of that limit | `docs/engineering/streams/exec-simulation-report.md` |
| Registry still shows stage 6 count 0 after the WP-10 report | `PARTIALLY COMPLETE` | Registry table versus WP-10 title claiming Stage 6 |

Quoted research figures in the registry (for example T09 BTC Cent H4 development OOS Sharpe 0.796) are **committed research-report numbers**. This audit did not re-run those backtests. They are not live results.

### 5.3 Engine 02 shadow

| Finding | Status | Evidence |
| --- | --- | --- |
| `apexlive` implements a paper decision loop with hash-chained ledgers and no order path | `VERIFIED COMPLETE` as code | `research/live/src/apexlive/`; `research/live/tests/test_live_safety.py` |
| Pre-registered T09 and P1–P3 forecast files are in Git | `VERIFIED COMPLETE` | `research/live/forecasts/` |
| Committed `research/live/reports/shadow_p1_p3_replay_parity.json` is Engine 02 self-parity, not `apex.runtime` dual-run | `VERIFIED COMPLETE` | That JSON; `docs/engineering/dual-run-harness.md` L13–16 |
| Engine 02 README headline “Gate 3 survivor strategies” is stronger than Gate 3 verdicts (T09 MARGINAL; others failed or were watchlist) | `PARTIALLY COMPLETE` | `research/live/README.md` L3; Gate 3/3B reports |
| Prospective 30/60/90-day shadow evaluation against forecast bands | `NOT TESTED` on this VM | Forecast files exist; live ledger duration and band outcomes were not observable here |
| Engine 02 costs are modelled from broker profiles, not live ticks | `DOCUMENTED ONLY` as a limitation | `research/live/README.md` Known Limitations |

### 5.4 Data research state

| Finding | Status | Evidence |
| --- | --- | --- |
| Gate 3 data manifest, quality report, and scripts are tracked; bulk bars are not | `VERIFIED COMPLETE` | `research/gate3/data/manifest.json`; `.gitignore` |
| Only three parquet fixtures are in Git | `VERIFIED COMPLETE` | `git ls-files '*.parquet'` |
| Box-run Exness demo pull of 21×4 = 84 parquet files, 2025-01-01 to 2026-12-24/25, reported clean OHLC and SHA-256 | `NOT VERIFIABLE` | Box-run evidence outside CI, item 1; files not on this VM |
| Pre-July-2021 MT5 H4/H1/M15 daily-bar-only caveat, NATGAS intraday from 2022-03-20 | `NOT VERIFIABLE` | Box-run evidence outside CI, item 1 |
| Expansion to 34 instruments and live contract specs | `NOT TESTED` | Box-run evidence outside CI, item 1: expansion in progress |
| Gate 3B Z-audit recorded unverified spreads on FX crosses and a WTI data-source switch on holdout | `PARTIALLY COMPLETE` | `research/gate3b/Z-audit/audit.md` §1 item 5 |

---

## 6. Quantitative validation assessment

### 6.1 Multiple-testing bar

| Finding | Status | Evidence |
| --- | --- | --- |
| Documented pass bar is combined deflated Sharpe ratio ≥ 0.95 | `VERIFIED COMPLETE` as a documented rule | `research/registry/strategy_registry.md`; Gate 3 reports |
| Gate 3 A-trend: T09 DSR `0.18–0.39` (< 0.95); verdict MARGINAL on Cent | `FAILED` (pass bar) | `research/gate3/strategies/A-trend/report.md` L175 |
| Gate 3 D-regime: DSR never exceeds 0.067 versus the 0.95 bar | `FAILED` | `research/gate3/strategies/D-regime/report.md` |
| Gate 3B Z-audit: 0 / 80 cells pass combined DSR ≥ 0.95; N = 37,018 combined trials | `FAILED` | `research/gate3b/Z-audit/audit.md` §1 and §3 |
| Gate 3C: cumulative `N_total = 42,356`; 0 / 60 pass; max combined DSR 0.217 | `FAILED` | `research/gate3c/selection/report.md` §1 |
| Registry: 0 strategies passing Stage 5 | `FAILED` | `research/registry/strategy_registry.md` |

These DSR figures are quoted from committed research artefacts. This audit did not recompute them.

### 6.2 Methods present in the harness

| Finding | Status | Evidence |
| --- | --- | --- |
| `apexbt.validation` implements walk-forward, holdout lock, Monte Carlo, DSR, White RC, Hansen SPA, CSCV PBO, and purged/embargoed CV | `VERIFIED COMPLETE` as code | `research/gate3/harness/src/apexbt/validation.py` module docstring; harness pytest `56 passed` |
| Gate 3C reported CSCV PBO 0.7284 on the 13 primary Cent breaker-ON selection configs | `VERIFIED COMPLETE` as a committed research result | `research/gate3c/selection/report.md`; `research/gate3c/selection/results/pbo_cscv.json` |
| 2025–2026 holdout is labelled CONTAMINATED in Gate 3C because component holdouts were previously viewed | `VERIFIED COMPLETE` as a documented limitation | `research/gate3c/selection/report.md` §2 |

### 6.3 Costs, data basis, and holdout hygiene

| Finding | Status | Evidence |
| --- | --- | --- |
| Gate 3 work used free bid-only proxy data (HistData and related sources) plus modelled costs | `PARTIALLY COMPLETE` | Gate 3 reports; `research/gate3/harness/COST_MODEL_CHANGES.md` |
| WP-07 added bid/ask basis helpers; default `CostConfig` remains legacy `mid` so published results stay reproducible | `PARTIALLY COMPLETE` | `COST_MODEL_CHANGES.md` §a |
| Live Exness Standard/Cent spreads and swaps were recorded as still unmeasured in the cost-model note | `NOT TESTED` | `COST_MODEL_CHANGES.md`; Gate 3 A-trend limitations |
| D-regime report states live Exness swap tables were not used; zero fixed-point swap was the default there | `PARTIALLY COMPLETE` | `research/gate3/strategies/D-regime/report.md` |
| USDJPY London ORB holdout was not re-run after the DST fix | `NOT TESTED` | `research/registry/strategy_registry.md` G3B-USDJPY-ORBLON row |
| WP-10 execution-simulation report uses Exness history as a consistency check and states the 2025–2026 window was already viewed | `PARTIALLY COMPLETE` | `docs/engineering/streams/exec-simulation-report.md` |

### 6.4 Trade-management empirical gate

Documented gate (`docs/engineering/trade-management.md` §5): every mechanism must pass Phase 3 quantitative evaluation (walk-forward, realistic costs, multiple-testing controls) before enabling on any shadow or paper strategy.

| Finding | Status | Evidence |
| --- | --- | --- |
| Pre-registered 162-cell grid exists: 9 strategies × 18 variants | `VERIFIED COMPLETE` as pre-registration | `research/trade_management/spec.py`; `preregistered_manifest.json` `"run_count": 162` |
| Original cartesian product was never in Git; the committed grid is a reconstruction | `VERIFIED COMPLETE` as a provenance fact | Manifest `"original_matrix": "absent_from_git"`; missing `design.md` |
| Committed manifest still records `"completed_runs": 0`, `"status": "0/162"`, `"performance_claim": null` | `VERIFIED COMPLETE` as Git state | `research/trade_management/preregistered_manifest.json` |
| CI executes the synthetic 162-run smoke path, not Exness parquet | `VERIFIED COMPLETE` | `tests/unit/test_tm_162_harness.py`; `docs/research/trade-management-162-runner.md` |
| Box-run first parquet execution completed 162/162 with verified hashes | `NOT VERIFIABLE` | Box-run evidence outside CI, item 2; checkpoint files not in Git and not on this VM |
| Harness manages only the first signal per file and records `trade_count = 1` when a signal exists | `FAILED` (as a full-sample empirical study) | `research/trade_management/engine.py` `_run_registered_strategy` breaks on first signal; `_manage_position` returns `"trade_count": 1`; box-run item 2 |
| Result payload sets `performance_claim: None` and omits Sharpe, return, max DD, profit factor, costs, and walk-forward | `FAILED` (empirical gate metrics absent) | `engine.py` L84–96; box-run item 2 |
| `fixed_trail` is pre-registered at `distance_price: 0.0` | `FAILED` (no-op variant) | `research/trade_management/spec.py` L180–191; box-run item 2 |
| `event_risk` in the 162 harness has no calendar feed; `EventRiskRule` returns `None` when `ctx.event_calendar is None` | `FAILED` (rule not exercised) | `engine.py` `ManagementContext(...)` without `event_calendar`; `src/apex/trade_management/rules.py` L933–934; box-run item 2 |
| `P1_NZDJPY_SQZ_H4_STD` lists `aux_symbol: USDJPY`, but the 162 loader loads only `{symbol}_{tf}.parquet` | `FAILED` (auxiliary series unused) | `spec.py` L104–110; `research/trade_management/data.py` `parquet_path`; `engine.py` `StrategyContext` without aux bars; box-run item 2 |
| `DEFAULT_SPEC` hardcodes `tick_size=0.01`, `digits=2` for every instrument | `FAILED` (instrument specs) | `research/trade_management/engine.py` L44–51; box-run item 2 |
| Six of nine strategies entered before July 2021 on daily-bar-only MT5 stretches | `NOT VERIFIABLE` | Box-run evidence outside CI, item 2, together with item 1 caveat |
| No trade-management variant clears the empirical gate | `FAILED` | Box-run item 2; documented §5 gate |
| `trade_management_enabled` remains default `False` | `VERIFIED COMPLETE` (correct default given the failed gate) | `settings.py`; `runtime/config.py` |

### 6.5 Dual-run empirical parity

| Finding | Status | Evidence |
| --- | --- | --- |
| Dual-run harness code is on `develop` at `eaf0e420` | `VERIFIED COMPLETE` | PR #28; `research/dual_run/` |
| Harness documentation states this change delivers the harness, not committed 2025-to-present Exness results | `VERIFIED COMPLETE` | `docs/engineering/dual-run-harness.md` L8–11 |
| Dual-run safety requires simulated interlock mode and refuses live broker | `VERIFIED COMPLETE` as code | `research/dual_run/safety.py` |
| Synthetic dual-run unit tests exist; three-engine path skips without `research/live/.venv` | `VERIFIED COMPLETE` | `tests/unit/test_dual_run_harness.py`; this VM’s skip list |
| 2025-to-present Exness dual-run empirical parity | `NOT TESTED` | Box-run item 3: currently executing; results not in; no committed artefacts |

---

## 7. Live-trading readiness assessment

Live-trading readiness requires validated strategies, a completed paper-trading checklist, owner authorization, a writable execution path, live data, and operational controls. None of the trading-authorization conditions is met.

| Finding | Status | Evidence |
| --- | --- | --- |
| `ExecutionSafetyConfig.live_broker_enabled` defaults to `False`; `owner_authorization_ref` defaults to empty | `VERIFIED COMPLETE` | `src/apex/config/settings.py` L63–70 |
| Interlock enters `LIVE_BROKER` only if live flag, non-empty owner ref, and non-read-only credentials are all set | `VERIFIED COMPLETE` | `src/apex/execution/interfaces.py` L58–67 |
| `Mt5LiveBrokerAdapter` calls `assert_live_allowed()`, then refuses a missing or read-only bridge, then raises `NotImplementedError` | `VERIFIED COMPLETE` as a lock | `src/apex/execution/live_adapter.py` |
| MT5 bridge whitelist allows 23 read methods and blocks `order_send`, `order_check`, `market_book*` | `VERIFIED COMPLETE` | `src/apex/brokers/mt5_bridge/whitelist.py` |
| Paper-trading enablement checklist is entirely unchecked | `NOT IMPLEMENTED` (authorization) | `docs/runbooks/paper-trading-enablement.md` |
| No strategy is in PAPER TRADING, PRODUCTION CANDIDATE, or PRODUCTION APPROVED | `VERIFIED COMPLETE` | `research/registry/strategy_registry.md` |
| Demo/live trading authorized | `NOT IMPLEMENTED` | Charter owner-authority section; README safety section |
| Read-only MT5 market-data path exists in code | `PARTIALLY COMPLETE` | `src/apex/data/mt5_feed.py`; `research/live/src/apexlive/mt5_feed.py`; host connectivity on this VM `NOT VERIFIABLE` |
| Box-run read-only Exness demo pull succeeded for 21 instruments | `NOT VERIFIABLE` | Box-run evidence outside CI, item 1; host and parquet absent on this VM |
| Live contract-spec capture for the expanded universe | `NOT TESTED` | Item 1: expansion in progress |
| Reconciliation flags unprotected stops (`stop` missing, non-finite, or not strictly positive) as `UNPROTECTED_POSITION` | `VERIFIED COMPLETE` as simulated recon | `src/apex/reconciliation/reconciler.py`; PR #24 |
| WP-10 simulator models spread, slippage, latency, partial fills, rejections, and swaps | `VERIFIED COMPLETE` as simulation | `src/apex/simulation/simulator.py`; WP-10 report |
| Live fill quality, reject rates, and stop placement on MT5 | `NOT TESTED` | No live order path has been authorized or implemented |
| 90 days of prospective shadow results inside pre-registered bands | `NOT TESTED` | Paper-trading checklist item 1; live shadow duration not observable on this VM |

**Live-trading readiness verdict:** `FAILED`. The safety locks that prevent unauthorized orders are working as designed. The evidence required to authorize trading is absent.

---

## 8. Security and operational risk assessment

### 8.1 Execution and credential safety

| Finding | Status | Evidence |
| --- | --- | --- |
| No production `src/` path instantiates `Mt5LiveBrokerAdapter` for order routing; tests cover the skeleton | `VERIFIED COMPLETE` | Grep of `src/`; `tests/unit/test_execution_oms.py` |
| Bridge login uses `APEX_MT5_INVESTOR_PASSWORD` from the environment | `VERIFIED COMPLETE` as code | `src/apex/brokers/mt5_bridge/server.py` |
| `ApexSettings` stores MT5 passwords as `SecretStr`; runtime config forbids secret keys | `VERIFIED COMPLETE` | `src/apex/config/settings.py`; `src/apex/runtime/config.py` `_FORBIDDEN_SECRET_KEYS` |
| `.gitignore` excludes `.env`, keys, and credentials patterns | `VERIFIED COMPLETE` | `.gitignore` |
| Vault client | `NOT IMPLEMENTED` | No Vault module in the tree |
| `SECURITY.md` supported-versions line still says only `main` is maintained, while production work is on `develop` | `DOCUMENTED ONLY` (stale) | `SECURITY.md` L26; git topology |
| Prior 2026-12-25 audit recorded a trade-enabled demo password and an unexplained demo trade on the research machine | `NOT VERIFIABLE` on this VM | `docs/status/AUDIT-2026-12-25.md` L-08, L-09; host not present here |
| GitHub token `delete_repo` scope finding from the earlier audit | `NOT VERIFIABLE` on this VM | `docs/status/AUDIT-2026-12-25.md` L-20 |

### 8.2 Risk governance in code

| Finding | Status | Evidence |
| --- | --- | --- |
| Defaults match charter: 1% per trade, 2% aggregate, 4 positions, 2.5% daily halt, 4%/5-day, 6%/20-day, min R:R 2.5 | `VERIFIED COMPLETE` as defaults | `docs/project-charter.md` §4; `RiskLimitsConfig` |
| Kill switch fail-closes on corruption; durable risk state uses atomic write + hash envelope | `VERIFIED COMPLETE` as code | `src/apex/risk/kill_switch.py`; `src/apex/risk/state.py` |
| Risk IPC over Unix socket is implemented; pipeline default mode is in-process | `VERIFIED COMPLETE` | `src/apex/risk/ipc.py`; `RuntimeConfig.risk.mode` default `in_process` |
| Enforcement against a live broker account | `NOT TESTED` | Live execution locked |

### 8.3 Operations

| Finding | Status | Evidence |
| --- | --- | --- |
| Runbooks exist for daily ops, incident response, restart/boot, backup/restore, release, and paper-trading enablement | `VERIFIED COMPLETE` as documents | `docs/runbooks/` |
| Hash-chained ledger and optional local file anchoring exist in `apex.monitoring` | `VERIFIED COMPLETE` as code | `src/apex/monitoring/ledger.py`; `src/apex/monitoring/anchor.py` |
| Off-box backup of live shadow ledgers | `DOCUMENTED ONLY` on this VM | `docs/runbooks/backup-restore.md`; live `/workspace/apex-shadow` absent here |
| Boot/restart scripts exist under `research/live/scripts/` | `PARTIALLY COMPLETE` | Scripts in Git; host execution `NOT VERIFIABLE` here |
| Drift monitoring exists as a library and in Engine 02; it is not wired into `ApexPipeline` | `PARTIALLY COMPLETE` | `src/apex/monitoring/drift.py`; `pipeline.py` docstring-only mention |
| Calendar fail-safe `TREAT_AS_ACTIVE` is implemented for an unassessed configured snapshot | `VERIFIED COMPLETE` as code | `src/apex/trade_management/calendar.py`; `docs/engineering/economic-calendar.md` §6 |
| Unconfigured runtime calendar uses `NullCalendarProvider` and does not emit `CALENDAR_FAILSAFE` | `VERIFIED COMPLETE` as documented runtime behaviour | `docs/engineering/economic-calendar.md` §7.1 |
| Authorized live calendar source | `NOT IMPLEMENTED` | Calendar docs §8; no snapshot committed |
| CI permissions are `contents: read` | `VERIFIED COMPLETE` | `.github/workflows/ci.yml` L9–10 |

### 8.4 Residual operational risks

| Finding | Status | Evidence |
| --- | --- | --- |
| Hung-bridge detection and DQ gating were added in earlier live-safety work; this VM did not observe a live MT5 hang | `NOT VERIFIABLE` | `research/live/tests/test_live_safety.py`; host absent |
| Dual engines (Engine 02 and `apex.runtime`) can diverge until dual-run results exist | `NOT TESTED` | Dual-run in progress |
| Stale handover/README/SECURITY text can cause operators to act on outdated blocker lists | `PARTIALLY COMPLETE` | Section 2.3 |

---

## 9. Critical deficiencies and blockers

Severity is qualitative. No numeric risk score is assigned.

| ID | Deficiency | Severity | Status | Evidence |
| --- | --- | --- | --- | --- |
| D-01 | No strategy passes combined DSR ≥ 0.95; stage 5 remains empty | Critical | `FAILED` | Registry; Gate 3B Z-audit; Gate 3C |
| D-02 | Shadow candidates skipped stages 5–6 | Critical | `FAILED` (lifecycle rule) | `research/registry/strategy_registry.md` |
| D-03 | Trade-management empirical gate not cleared; harness is a first-signal manager without gate metrics | Critical | `FAILED` | Box-run item 2; `research/trade_management/engine.py` |
| D-04 | `apex.runtime` 2025-to-present Exness dual-run parity not available | Critical | `NOT TESTED` | Box-run item 3; no committed artefacts |
| D-05 | Live/demo execution unimplemented and unauthorized | Critical (blocks trading; safety lock itself is intact) | `NOT IMPLEMENTED` | Interlock, live adapter, paper checklist |
| D-06 | 90-day prospective shadow-in-band evidence not demonstrated on this audit | High | `NOT TESTED` | Paper-trading checklist |
| D-07 | Pre-July-2021 MT5 intraday history is daily-bar-only; 162-run entries used those stretches | High | `FAILED` | Box-run evidence outside CI, items 1–2 |
| D-08 | Live Exness Standard/Cent spreads, swaps, and expanded contract specs incomplete | High | `NOT TESTED` | Cost-model notes; box-run item 1 expansion in progress |
| D-09 | No authorized live economic-calendar feed | High | `NOT IMPLEMENTED` | Calendar docs §8 |
| D-10 | Historical parquet absent from Git and from this VM; CI cannot re-run Exness studies | High | `NOT VERIFIABLE` here | `.gitignore`; this VM file search |
| D-11 | Gates 4–5 not started; no ratified system specification | High | `NOT IMPLEMENTED` | Charter |
| D-12 | Documentation set (`HANDOVER.md`, README, CHANGELOG, task registry, SECURITY.md, trade-management §5) lags `eaf0e420` | Medium | `PARTIALLY COMPLETE` | Section 2.3 |
| D-13 | `ApexPipeline` does not wire drift monitoring despite the docstring | Medium | `PARTIALLY COMPLETE` | `pipeline.py` |
| D-14 | ADR-0006 vacant; integration PR C remainder open | Medium | `NOT IMPLEMENTED` | `docs/decisions/README.md`; `docs/engineering/streams/integration.md` |
| D-15 | `main` remains foundation-only | Medium (release hygiene) | `NOT IMPLEMENTED` | `origin/main` `375f662` |
| D-16 | Vault integration absent | Low–medium | `NOT IMPLEMENTED` | Settings comments versus missing client |
| D-17 | Earlier audit host findings (trade-enabled demo password, unexplained demo trade, token scope) not re-checked here | Medium until re-verified | `NOT VERIFIABLE` | `docs/status/AUDIT-2026-12-25.md` |

---

## 10. Recommended next steps, prioritized by importance

These are audit recommendations. They do not authorize trading, merges to `main`, or scope expansion.

1. **Keep live and demo execution hard-locked.** Do not set `live_broker_enabled`, do not supply a writable MT5 bridge, and do not treat CI or shadow logs as trading authorization. Evidence: Section 7.
2. **Do not enable `trade_management_enabled`.** The empirical gate failed. Repair the 162-run harness before any re-evaluation: manage the full signal sequence; emit walk-forward, costed performance metrics; refuse pre-July-2021 daily-bar-only intraday stretches; give `fixed_trail` a non-zero documented distance or drop the no-op cell; attach an event feed or mark `event_risk` unevaluable; load `USDJPY` for `P1_NZDJPY_SQZ_H4_STD`; replace `DEFAULT_SPEC` with instrument specs. Evidence: Section 6.4.
3. **Finish and independently review the in-progress 2025-to-present Exness dual-run.** Commit hashed artefacts only after the run completes. Do not claim parity before those artefacts exist. Evidence: Section 6.5; box-run item 3.
4. **Complete the Exness data expansion to 34 instruments and capture live contract specs**, preserving the pre-July-2021 intraday caveat and NATGAS start date. Keep parquet out of Git. Evidence: box-run item 1.
5. **Hold strategy promotion.** Keep the exploratory shadow label. Require stage 5–6 evidence, 90 days of prospective in-band shadow results, and written owner approval before any paper-trading checklist box is ticked. Evidence: registry; paper-trading checklist.
6. **Re-measure Standard/Cent spreads and swaps from MT5** and re-state which Gate 3/3B/WP-10 figures remain proxy-cost results. Evidence: Section 6.3.
7. **Configure an authorized calendar snapshot** before relying on `event_risk` in runtime. Keep fail-closed behaviour. Do not commit API keys. Evidence: Section 8.3.
8. **Truth-up operator documents** (`HANDOVER.md`, README, CHANGELOG, task registry, `SECURITY.md`, trade-management §5) to `eaf0e420` without changing this audit’s file ownership. Evidence: Section 2.3.
9. **Wire drift monitoring into `apex.runtime` or correct the pipeline docstring**, and re-verify Engine 02 versus runtime once dual-run results exist. Evidence: Section 4.2.
10. **Re-verify host security findings** from the earlier 2026-12-25 audit on the research machine (investor versus trading password, unexplained demo trade, token scopes). Evidence: D-17.
11. **Leave ADR-0006 vacant** until the owner approves a decision. Evidence: `docs/decisions/README.md`.
12. **Promote `develop` to `main` only with explicit owner approval**, after documentation truth-up. Evidence: charter owner authority; `origin/main`.

Gates 4–5 remain the research path to a ratified system. Until a strategy clears the multiple-testing bar and the operational gates above, the correct operating mode is continued research and paper shadow with execution locked.

---

## Appendix — commands used for this audit

```bash
git fetch origin develop
git rev-parse origin/develop origin/main
git log --oneline eaf0e420 -40

uv sync --locked --python 3.11
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
uv run pytest --cov=src/apex --cov-report=term-missing --cov-fail-under=85

# research packages
cd research/gate3/harness && uv sync --locked --extra dev --python 3.11 && uv run --no-sync pytest
cd research/live && uv sync --locked --extra dev --python 3.11 && uv run --no-sync pytest
```

GitHub check runs for `eaf0e4209ecc858761eb897268253490a4dd94d1` were read through the GitHub API and were successful. They corroborate CI; they do not replace the command output recorded in Section 2.2.

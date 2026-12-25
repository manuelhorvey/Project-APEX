# Project APEX Engineering Standards

These standards apply to all production code under `src/apex/` and its test suite under `tests/`. Historical research scripts under `research/` are preserved as reproducible artifacts and follow their existing per-suite rules.

## 1. Code Quality & Typing

- **Python version:** 3.11+ (managed via `uv`, locked with `uv.lock`).
- **Formatting & linting:** `ruff check .` and `ruff format --check .` must pass with zero warnings. No `per-file-ignores` are permitted for `src/apex/**`.
- **Static typing:** `mypy` runs in `strict = true` mode across `src/` and `tests/`. Every public module must define `__all__` and expose `py.typed`.
- **Architectural boundaries:** Import directions defined in [ADR-0005](../decisions/0005-production-package-architecture.md) are enforced automatically by `tests/unit/test_architecture_boundaries.py`.

## 2. Configuration & Secrets Hygiene

- All runtime configuration is validated via Pydantic v2 models (`apex.config`) with an explicit `schema_version` field.
- Configuration files (YAML/JSON) may contain **non-secret parameters only**.
- Secrets (broker passwords, API tokens, webhook URLs) must be supplied exclusively through environment variables or the owner's secret vault (`SecretStr`), never hardcoded, never committed to git, and never written to logs or config dumps.

## 3. Logging, Metrics & Alerting

- Use `apex.observability.get_logger(__name__)` and `configure_logging()` for structured JSON output.
- Every operational cycle (bar ingestion, signal evaluation, risk decision, order routing) must bind a correlation ID via `correlation_context()`.
- Sensitive keys (`password`, `secret`, `token`, `api_key`, `authorization`) are automatically redacted by `JsonFormatter`.
- Operational counters, gauges, and latency histograms are recorded through `MetricsRegistry`; actionable failures emit typed `AlertEvent` records through `AlertDispatcher`.

## 4. Error Handling & Fail-Closed Design

- Raise typed subclasses of `apex.domain.ApexError` (`ConfigError`, `DataQualityError`, `RiskVetoError`, `ExecutionInterlockError`, `BrokerError`, `ReconciliationError`, `GovernanceError`).
- **Fail closed by default:** missing broker specs, stale or corrupt market data, unreachable risk state, or unapproved execution modes must halt/reject rather than degrade silently.
- Never swallow exceptions with bare `except Exception: pass` in trading, risk, or data-gating paths.

## 5. Testing & Coverage

- Every test must be marked with one of the registered pytest markers:
  - `@pytest.mark.unit`: fast, isolated, deterministic, zero network/filesystem side effects.
  - `@pytest.mark.integration`: multi-component wiring (e.g. feed -> strategy -> risk -> sim OMS) using local fixtures.
  - `@pytest.mark.failure`: explicit failure-mode tests (corrupt data, risk veto, kill switch, interlock violation, broker disconnect, reconciliation mismatch).
- **Coverage gate:** CI enforces `>= 85%` branch/line coverage on `src/apex`.
- **Parity tests:** Any logic ported from `research/gate3/harness` or `research/live` must include a parity test proving identical outputs on shared fixtures.

## 6. Security & Dependency Management

- Dependencies are pinned in `uv.lock` and installed in CI with `uv sync --locked`.
- CI runs `pip-audit` on every pull request and push to `main`/`develop` to flag known vulnerabilities.
- Repository ownership is enforced via `.github/CODEOWNERS` (`@manuelhorvey`) and GitHub branch protection on `main` and `develop`.
- Real broker execution is gated behind `apex.execution.ExecutionInterlock` and remains hard-disabled unless explicitly authorized by the owner.

## 7. Release & Versioning

- **Branching:** Feature branches (`feat/*`, `fix/*`, `docs/*`, `chore/*`) merge into `develop` via pull requests with green CI and merge commits (no force-push).
- **Commits:** Conventional Commits (`feat(scope): ...`, `fix(scope): ...`, `docs(scope): ...`, `test(scope): ...`, `build(scope): ...`).
- **Versioning:** Semantic Versioning (`MAJOR.MINOR.PATCH`). `0.x.y` during Wave 2 build-out and shadow/sim validation; `v1.0.0` tagged on `main` only after Gate 5 ratification and owner sign-off.

## 8. Operational Runbook Template

Every runnable service or job in `src/apex` must ship a runbook under `docs/runbooks/<service>.md` using this structure:

```markdown
# Runbook: <Service Name>

- **Owner:** manuelhorvey
- **Subpackage / Entrypoint:** `apex.<module>` / `apex <command>`
- **Execution Mode:** shadow | simulated | demo (requires explicit owner sign-off)

## 1. Purpose & Dependencies
- Upstream feeds, broker bridge, risk state store, ledger path.

## 2. Normal Operation & Health Checks
- Exact command to verify liveness, freshness, and hash-chain integrity.

## 3. Alert Playbooks
| Alert / Symptom | Severity | Immediate Action | Escalation |
| --- | --- | --- | --- |

## 4. Emergency Stop (Kill Switch)
- Exact command to halt all trading/shadow activity and verify halt state.

## 5. Recovery & Verification
- Restart procedure, state reconciliation check, and post-incident log anchoring.
```

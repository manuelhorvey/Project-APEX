# Phase 8 Security, Risk Enforcement, and Operational Reliability Audit

| Field | Value |
| --- | --- |
| Audit date | 2026-12-25 |
| Repository | `manuelhorvey/Project-APEX` |
| Baseline | `origin/develop` at `0022ec95d791e47a0f006d9dadacd8b23530fad2` |
| Baseline tip | Merge of PR #26 (`feat(runtime): wire economic calendar adapter into settings, pipeline, and CLI`) |
| Auditor role | Independent read-only review of current `develop` |
| Method | Direct inspection of source, tests, and live command execution on this run |
| Code changes in this PR | Documentation only (`docs/audits/`) |

This audit does **not** authorize live trading, demo trading, or order placement. Live and demo broker execution remain hard-locked.

Every PASS / WARN / FAIL status below is tied to a file, symbol, test, or command output from this run. Numbers that were not produced by this run are omitted.

---

## 1. Executive verdict

**Shadow / simulated operation is hard-locked against live broker orders. Owner risk defaults, fail-closed kill-switch corruption handling, reconciler unprotected-stop detection, and PR #26 calendar fail-safes are present and tested. The system is not ready for demo or live execution.**

The live-order hard-lock held under code inspection, unit/integration tests, and live probes. `ApexPipeline` refused `live_broker_enabled=True`. `Mt5LiveBrokerAdapter` refused mutations. The production CLI exposes no order-placement command. `apex status --json` reported `"execution_mode": "SIMULATED"`.

Three **High** findings remain in the risk-authority / OMS trust boundary and in emergency flatten operations:

1. The default HMAC-SHA256 `RiskDecision` signing key is derived from the public `authority_id`, so a forged approval verifies.
2. The OMS accepts the authority signature even when the paired intent's symbol, side, and lots differ, because that signature does not bind those fields.
3. `apex kill-switch engage --flatten` records `flatten_paper_positions=true` and does not flatten pipeline positions.

Additional Medium findings cover disabled OMS decision-age checks in the runtime, config-loosable owner limits, fail-open equity recovery from a corrupt risk-state file, a hardcoded trade-management modification signing key, and incomplete JSON-log field capture.

**Overall Phase 8 status: WARN.** Live-order hard-lock: **PASS**. Independent risk defaults: **PASS** with config-ceiling **WARN**. Cryptographic OMS authority: **FAIL**. Kill-switch flatten path: **FAIL**. Calendar fail-safe wiring (PR #26): **PASS**. Secret scan / `pip-audit`: **PASS**. Operational reliability: **WARN**.

---

## 2. Verification executed on this run

Environment: `uv` 0.14.0, CPython 3.11.18. Working tree: `develop` @ `0022ec95d791e47a0f006d9dadacd8b23530fad2`.

| Check | Command | Result |
| --- | --- | --- |
| Ruff lint | `uv run --no-sync ruff check .` | `All checks passed!` (exit 0) |
| Ruff format | `uv run --no-sync ruff format --check .` | `417 files already formatted` (exit 0) |
| mypy | `uv run --no-sync mypy` | `Success: no issues found in 147 source files` (exit 0) |
| pytest + coverage | `uv run --no-sync pytest --cov=src/apex --cov-report=term-missing --cov-fail-under=85` | **348 passed, 2 skipped**, coverage **90.06%**, fail-under 85 reached (exit 0) |
| Targeted safety tests | 16 modules listed in §2.1 | **147 passed** (exit 0) |
| Dependency audit (prod) | CI command from `.github/workflows/ci.yml` | `No known vulnerabilities found` (exit 0) |
| Dependency audit (dev) | CI command from `.github/workflows/ci.yml` | `No known vulnerabilities found` (exit 0) |
| CLI status | `uv run --no-sync apex status --json` | `execution_mode=SIMULATED`; owner risk defaults present |

Skipped tests from the full suite:

- `tests/integration/test_trade_management_apexbt_parity.py`: `could not import 'pandas'`
- `tests/unit/test_monitoring_drift.py`: `research/live environment not synced`

### 2.1 Targeted safety / reliability modules (147 passed)

```
tests/unit/test_execution_interlock.py
tests/unit/test_execution_oms.py
tests/unit/test_risk_core.py
tests/failure/test_risk_failures.py
tests/unit/test_reconciliation_engine.py
tests/unit/test_runtime_calendar.py
tests/unit/test_cli_calendar.py
tests/integration/test_runtime_calendar_wiring.py
tests/unit/test_economic_calendar_failures.py
tests/unit/test_monitoring_ledger.py
tests/unit/test_config.py
tests/integration/test_runtime_e2e.py
tests/integration/test_risk_parity.py
tests/unit/test_cli_ops.py
tests/unit/test_brokers_mt5_bridge.py
tests/unit/test_observability.py
```

---

## 3. Scope results

| # | Scope | Status | Summary |
| --- | --- | --- | --- |
| 1 | Execution hard-lock and live safety | **PASS** | No CLI or runtime path places live/demo broker orders. Defense in depth holds. |
| 2 | Independent risk authority and OMS verification | **FAIL** | Owner defaults and fail-closed vetoes work. Default signing key is public; OMS signature check does not bind intent fields; runtime disables decision TTL. |
| 3 | Kill-switch, reconciler, protection | **WARN** | Corrupt kill-switch fails closed. `UNPROTECTED_POSITION` CRITICAL halt works. Trade management defaults OFF. `--flatten` does not flatten. |
| 4 | Secret handling and supply-chain hygiene | **WARN** | No committed secrets found. `SecretStr` and `.gitignore` hold. JSON logger redacts `extra_fields` only. `SECURITY.md` is stale. |
| 5 | Economic calendar fail-safe (PR #26) | **PASS** | Runtime/CLI wiring present. Missing/stale/corrupt snapshots fail closed. No invented events or hardcoded HTTP keys. |
| 6 | Operational reliability and auditability | **WARN** | Hash-chained ledgers, DQ gate, drift monitor, and risk-state restart tests pass. Equity recovery fail-opens. Runtime does not use `SqliteBarStore`. |

---

## 4. Scope 1 — Execution hard-lock and live safety

**Status: PASS**

### 4.1 `ExecutionInterlock`

`src/apex/execution/interfaces.py`:

- Default `ExecutionSafetyConfig.live_broker_enabled` is `False` (`src/apex/config/settings.py` lines 63–66).
- Live mode requires all three of: `live_broker_enabled is True`, non-empty `owner_authorization_ref`, and `has_non_readonly_credentials is True` (`ExecutionInterlock.mode`, lines 59–67).
- `assert_live_allowed()` raises `ExecutionInterlockError` otherwise (lines 69–85).
- Constructor default for `has_non_readonly_credentials` is `False` (line 53).

Live probe on this run:

```
mode SIMULATED
assert_live_allowed: ExecutionInterlockError Live broker execution is hard-disabled (execution_safety.live_broker_enabled is False).
```

When all three guards were set in-process, `mode` became `LIVE_BROKER` and `assert_live_allowed()` succeeded. That path is not reachable from the CLI or `ApexPipeline`.

Tests: `tests/unit/test_execution_interlock.py` (`test_interlock_hard_disabled_by_default`, `test_interlock_rejects_missing_owner_token_or_readonly_creds`, `test_interlock_allows_live_only_when_all_three_guards_pass`).

### 4.2 `ApexPipeline` refuses `LIVE_BROKER`

`src/apex/runtime/pipeline.py` lines 187–197 construct `ExecutionInterlock(config.execution_safety)` with the default `has_non_readonly_credentials=False`, then refuse construction if `mode is LIVE_BROKER` **or** `config.execution_safety.live_broker_enabled`.

The broker used by the pipeline is always `LocalSimulatedBrokerAdapter` (lines 326–330). `Mt5LiveBrokerAdapter` is not constructed by `ApexPipeline`.

Live probe:

```
pipeline_live_refuse ExecutionInterlockError ApexPipeline refuses LIVE_BROKER mode; ExecutionInterlock must remain disabled (SIMULATED only).
```

Tests: `tests/integration/test_runtime_e2e.py::test_runtime_refuses_live_enabled_mode`; `tests/integration/test_runtime_calendar_wiring.py::test_pipeline_still_refuses_live_broker_with_calendar`.

### 4.3 `Mt5LiveBrokerAdapter` hard-lock

`src/apex/execution/live_adapter.py`:

1. `submit_order` / `cancel_order` call `assert_live_allowed()` first (lines 64–66, 83–85).
2. A missing or read-only bridge raises `BrokerError` (lines 67–76, 86–95).
3. Even with a writable mock bridge, Wave 2 raises `NotImplementedError` pending WP-11 (lines 77–81, 96–100).

Live probe:

```
submit_order ExecutionInterlockError Live broker execution is hard-disabled ...
cancel_order ExecutionInterlockError Live broker execution is hard-disabled ...
authorized_no_bridge BrokerError Read-only MT5 bridge rejects order submission ...
```

Test: `tests/unit/test_execution_oms.py::test_mt5_live_adapter_hard_disabled_and_readonly_defense_in_depth` covers default interlock, read-only bridge rejection, and `NotImplementedError` on a writable mock.

### 4.4 MT5 bridge whitelist

`src/apex/brokers/mt5_bridge/whitelist.py` allows a fixed read-only method set and blocks prefixes `order_send`, `order_check`, `market_book`. `src/apex/brokers/mt5_bridge/server.py` lines 3–6 states the same invariant. Tests: `tests/unit/test_brokers_mt5_bridge.py`.

### 4.5 CLI cannot place live or demo orders

`uv run --no-sync apex --help` listed only:

`check-config`, `status`, `verify-ledgers`, `backup`, `anchor`, `kill-switch`, `suspend`, `resume`, `registry`, `run-shadow`, `replay`.

`run-shadow` help text: `Run the config-driven APEX shadow pipeline (no live orders).`

`apex status --json` on this run:

```
"environment": "shadow",
"execution_mode": "SIMULATED",
"max_risk_per_trade_pct": 1.0,
"max_aggregate_risk_pct": 2.0,
"max_concurrent_positions": 4,
"daily_drawdown_halt_pct": 2.5,
"rolling_5d_drawdown_halt_pct": 4.0,
"rolling_20d_drawdown_halt_pct": 6.0,
"min_reward_to_risk": 2.5
```

No CLI flag enables `has_non_readonly_credentials`. `ApexPipeline` still refuses `live_broker_enabled=True` even if an operator set that flag in YAML.

**Residual note (not a live-order path):** `ExecutionInterlock` can be placed in `LIVE_BROKER` mode in-process when a caller supplies all three guards. The live adapter still cannot send an MT5 order in Wave 2.

---

## 5. Scope 2 — Independent risk authority and OMS verification

**Status: FAIL** (owner defaults PASS; cryptographic OMS authority FAIL)

### 5.1 Owner limits — defaults PASS, ceilings WARN

Charter limits (`docs/project-charter.md` §4) and `RiskLimitsConfig` defaults (`src/apex/config/settings.py` lines 42–48):

| Limit | Charter / default | Config ceiling |
| --- | --- | --- |
| Risk per trade | 1.0% | `le=5.0` |
| Aggregate open risk | 2.0% | `le=10.0` |
| Concurrent positions | 4 | `ge=1`, **no upper bound** |
| Daily drawdown halt | 2.5% | `le=20.0` |
| Rolling 5-day breaker | 4.0% | `le=25.0` |
| Rolling 20-day breaker | 6.0% | `le=30.0` |
| Minimum R:R when target present | 2.5 | `ge=1.0` |

`IndependentRiskAuthority.evaluate_with_context` enforces these values from the injected `RiskLimitsConfig` (`src/apex/risk/authority.py`):

- Daily 2.5% / rolling 5-day 4% / 20-day 6% (lines 458–543)
- Concurrent position cap (lines 545–559)
- Stop geometry and 1:2.5 R:R when `target_price` is present (lines 815–843)
- Fixed-fractional sizing against 1% / 2% budgets (lines 612–640)

`require_target_for_rr` defaults to `False` (settings line 55). Missing target skips the R:R check unless strict mode is enabled (authority lines 839–843). That matches the audit requirement “when target is present”.

Live probe accepted loosened limits:

```
max_risk_per_trade_pct=5.0, max_aggregate_risk_pct=10.0, max_concurrent_positions=99,
min_reward_to_risk=1.0, daily_drawdown_halt_pct=20.0
```

`max_risk_per_trade_pct=5.1` was rejected with `ValidationError`.

`apex status --json` confirmed the process defaults remain the charter values when no override is supplied.

Tests: `tests/unit/test_risk_core.py::test_independent_risk_authority_approve_resize_veto_and_signatures` (approval, resize, 4-position reject, suspension, global halt); `tests/unit/test_risk_core.py::test_authority_exposure_aggregate_and_strict_rr_branches`; `tests/failure/test_risk_failures.py::test_invalid_stop_target_and_zero_equity_rejected`; `tests/integration/test_risk_parity.py::test_parity_sizing_and_owner_rules_against_apexbt_golden`.

### 5.2 Fail-closed authority behaviour — PASS

Verified in code and tests:

- Corrupted `FileRiskStateStore` → `RiskVerdict.HALTED` / `STATE_CORRUPTED_HALT` (`authority.py` lines 382–403; `tests/failure/test_risk_failures.py::test_corrupted_state_file_halts_on_startup_and_mid_session`).
- Clock anomalies halt (`authority.py` lines 406–425; `test_clock_anomalies_halt_fail_closed`).
- Missing symbol spec / FX fail closed (`test_missing_symbol_spec_and_missing_fx_rate_fail_closed`).
- Kill switch global halt vetoes new intents (`authority.py` lines 429–445).

### 5.3 HMAC-SHA256 signing — implementation present, default key FAIL

Two signature schemes exist:

1. Authority signature: `apex.risk.authority.sign_decision` (lines 83–106) binds `authority_id`, `decision_id`, `intent_id`, `verdict`, `decided_at`, `approved_lots`, `reasons`.
2. Intent-binding signature: `apex.execution.verification.compute_risk_decision_signature` (lines 23–50) also binds `strategy_id`, `symbol`, `side`, `order_type`, `intent_lots`.

`IndependentRiskAuthority` signs with scheme 1 (`authority.py` lines 295–304).

Default key when `signing_key is None`:

```python
hashlib.sha256(authority_id.encode("utf-8")).digest()
```

(`authority.py` lines 172–176; pipeline `_signing_key_for_authority`, lines 164–165 and 269–272).

Live probe with public `authority_id="apex-risk-authority-v1"`:

```
derived_key_hex ba97c8adc6a1ca5e6bd4ee18342c3c553a01040608847802d1bd808c838a9f04
forged_verifies_with_public_key True
OMS verifier accepted forged decision signed with public default key
```

The OMS is the last gate before the simulated broker (`oms.py` lines 187–208). A caller who can invoke `DefaultOrderManagementSystem.submit_intent` can forge an APPROVED decision without the risk authority.

### 5.4 OMS verification gaps — FAIL

`RiskDecisionVerifier.verify` (`src/apex/execution/verification.py` lines 99–163):

- Requires matching `intent_id`, `APPROVED`, positive `approved_lots` not above intent lots, and a non-empty signature.
- Accepts **either** the authority signature **or** the intent-binding signature (`authority_ok or hmac.compare_digest(...)`, lines 141–148).
- Default `max_decision_age_seconds` is 300, but `ApexPipeline` constructs the verifier with `max_decision_age_seconds=None` (`pipeline.py` lines 332–336).

Live probes:

```
OMS accepted authority signature for DIFFERENT symbol/side/lots with same intent_id
authority_sig 1f1a4784c20ad4b828f13fe68249f099c6306da58457fc3ab7d26bce1953bd93
intent_binding_sig 1895b8bbb13697d9a46a7f73227ced8cda89fe5dc7bc5e23eb2c85424e819237
sigs_equal False
30-day-old decision accepted with max_decision_age_seconds=None
strict_verifier_stale RiskVetoError RiskDecision 'old-1' is stale (age=2592000.0s > 300.0s)
```

`tests/unit/test_execution_oms.py::test_verifier_rejects_invalid_inputs_and_tampering` covers tampering of a correctly bound decision. It does not cover the public default key or the swapped-intent case demonstrated above.

OMS still fail-closes on unsigned, rejected, mismatched `intent_id`, and tampered signatures (`test_oms_veto_and_broker_error_fail_closed`). Idempotent replay is implemented (`oms.py` lines 210–223).

---

## 6. Scope 3 — Kill-switch, reconciler, and protection

**Status: WARN**

### 6.1 `DefaultReconciler` `UNPROTECTED_POSITION` — PASS

`src/apex/reconciliation/reconciler.py`:

- `_flag_unprotected_positions` runs for both local and broker positions (lines 203–204, 308–335).
- `_is_valid_protective_stop` requires a finite stop strictly greater than 0 (lines 506–514). Missing, `sl=0`, negative, and non-finite stops become `UNPROTECTED_POSITION` with `CRITICAL` severity.
- `evaluate_report` engages the kill switch on CRITICAL when `halt_on_critical=True` (default; lines 144–166).

Tests: `tests/unit/test_reconciliation_engine.py::test_reconciler_flags_broker_sl_zero_as_unprotected_and_halts` (parametrized `0.0`, `-1.0`, `nan`); `test_reconciler_flags_local_missing_stop_as_unprotected`.

`ApexPipeline` wires `DefaultReconciler` with the pipeline `FileKillSwitch` (`pipeline.py` lines 356–361) and treats `recon_outcome.should_halt` as a cycle halt (lines 687–699).

### 6.2 Trade management default OFF — PASS

- `ApexSettings.trade_management_enabled` default `False` (`settings.py` lines 133–139).
- `RuntimeConfig.trade_management_enabled` default `False` (`src/apex/runtime/config.py` lines 144–150).
- `ApexPipeline` constructs `PipelineTradeManager` only when the runtime flag is true (`pipeline.py` lines 397–403).

`ApexPipeline` reads `RuntimeConfig`, not `ApexSettings`. Enabling `APEX_TRADE_MANAGEMENT_ENABLED` does not by itself turn on pipeline trade management. Runtime YAML / `RuntimeConfig` is the controlling switch. Both defaults are OFF.

Tests: `tests/unit/test_runtime_calendar.py::test_runtime_config_keeps_trade_management_default_off`; `tests/integration/test_runtime_calendar_wiring.py::test_unconfigured_calendar_uses_null_provider_and_keeps_tm_off`; `test_configured_calendar_does_not_enable_trade_management`.

### 6.3 Emergency stop replacement / flatten-and-halt — PASS when trade management is ON

`EmergencyProtectionController` (`src/apex/trade_management/protection.py` lines 327–332) implements the owner default: re-place the protective stop; if unconfirmed, flatten and halt.

`ProtectionVerifierAdapter.verify_position` classifies `sl is None`, non-finite, or `sl <= 0` as `UNPROTECTED` (lines 96–98).

When trade management is enabled, `ApexPipeline._run_trade_management` applies approved simulated flatten/stop actions and, if `result.halt_new_entries`, calls `kill_switch.halt_all` (`pipeline.py` lines 879–892).

This path is inactive while `trade_management_enabled=False`. With trade management OFF, unprotected-stop protection depends on the reconciler CRITICAL halt (new entries stop; existing simulated positions are not automatically flattened by the reconciler).

### 6.4 Kill-switch fail-closed on corruption — PASS; missing file WARN

`FileKillSwitch.status()` (`src/apex/risk/kill_switch.py` lines 95–98, 284–340):

- Corrupt / tampered / unreadable file → `global_halted=True`.
- Missing file → `global_halted=False` (lines 285–291). First start is unhalted.

Live probe:

```
missing_file_global_halted False reason ''
corrupt_file_global_halted True reason KILL_SWITCH_CORRUPTED: Expecting property name enclosed in double quotes: line 1
```

Test: `tests/failure/test_risk_failures.py::test_corrupted_kill_switch_file_fails_closed`.

CLI `ShadowKillSwitchAdapter` writes both `controls/risk_kill_switch.json` (pipeline `FileKillSwitch`) and `controls/kill_switch.json` (legacy `FileRiskControl`) (`src/apex/monitoring/controls.py` lines 301–347). Pipeline halt reads `FileKillSwitch` at `<state_dir>/controls/risk_kill_switch.json` (`pipeline.py` lines 265–266). Operators must point `--shadow-dir` at the same `monitoring.state_dir`.

### 6.5 `--flatten` does not flatten — FAIL

`apex kill-switch engage --flatten` sets `flatten_paper_positions=true` in `controls/kill_switch.json` (`controls.py` lines 159–177; CLI `main.py` lines 154–155 and 332–333).

`ApexPipeline` never reads `flatten_paper_positions`. Live probe:

```
legacy_kill_switch {'active': True, ..., 'flatten_paper_positions': True, ...}
risk_kill_switch_halted True
pipeline_reads_flatten_paper_positions False
```

`--flatten` currently records intent and engages the halt. It does not close simulated positions. `tests/unit/test_cli_ops.py::test_kill_switch_suspend_resume` asserts the engage command succeeds with `--flatten`; it does not assert that positions were flattened.

`src/apex/risk/ipc.py` `main()` uses `<state_dir>/kill_switch.json` (line 509), which is not the pipeline path `controls/risk_kill_switch.json`. `apex-risk` is not a `[project.scripts]` entry (`pyproject.toml` only installs `apex`). This is an operator-path mismatch if the IPC CLI is invoked against a pipeline state directory.

---

## 7. Scope 4 — Secret handling and supply-chain hygiene

**Status: WARN**

### 7.1 Repository secret scan — PASS

This run:

- `git ls-files` matching `.env`, `.pem`, `.key`, `.p12`, `.pfx`, `credentials`, `secrets`: **none**
- `git grep` for `ghp_`, `AKIA`, `sk_live_`, Slack `xox` tokens: **no matches**
- `git grep 'BEGIN .*PRIVATE KEY'`: **no matches**
- No `.env` file is present in the working tree

`.gitignore` coverage confirmed with `git check-ignore -v`:

```
.gitignore:62:.env
.gitignore:63:.env.*          (.env.local)
.gitignore:69:secrets.*       (secrets.json)
.gitignore:70:credentials.*   (credentials.json)
.gitignore:44:data/           (data/foo.parquet)
.gitignore:49:datasets/       (datasets/x.csv)
.gitignore:85:logs/           (logs/a.log)
```

### 7.2 `SecretStr` and config-file secret rejection — PASS

- `ApexSettings.mt5_investor_password` and `mt5_trading_password` are `SecretStr | None` (`settings.py` lines 141–143).
- `tests/unit/test_config.py::test_secrets_loaded_from_env_are_masked` asserts the raw password is absent from `repr(settings)`.
- `load_config_file` rejects secret-like keys (`src/apex/config/loader.py` lines 17–40).
- `load_runtime_config` rejects the same class of keys (`runtime/config.py` lines 29–38, 161–176).
- MT5 bridge reads the investor password from `APEX_MT5_INVESTOR_PASSWORD` and documents that it is never logged (`server.py` lines 5–6).

`mt5_trading_password` is defined on settings and forbidden in config files. No `src/apex` runtime path currently consumes it for order placement, which is consistent with the hard-lock.

### 7.3 Logging redaction — WARN

`JsonFormatter` redacts keys containing `password`, `secret`, `token`, `api_key`, `authorization`, but only inside `record.extra_fields` (`src/apex/observability/logging.py` lines 22–41, 64–66).

Live probe:

```
{"message":"probe-extra-fields","fields":{"password":"[REDACTED]"}}
{"message":"probe-plain-extra"}
```

A secret placed in `extra={"password": ...}` was not printed (the formatter dropped non-`extra_fields` extras). Several production log sites pass `extra={"extra": ...}` or bare `extra={...}` (`authority.py` lines 344–348, `oms.py` line 206, `live_adapter.py` lines 70 and 89). Those structured fields are omitted from JSON logs, which is an auditability gap. `docs/engineering/standards.md` lines 16 and 22 state that sensitive keys are automatically redacted by `JsonFormatter`; that holds for `extra_fields` only.

Test: `tests/unit/test_observability.py` covers `extra_fields` redaction.

### 7.4 Dependency audit — PASS

CI job `security` in `.github/workflows/ci.yml` lines 47–66. Reproduced on this run:

```
===== pip-audit prod =====
No known vulnerabilities found
pip_audit_prod_exit=0
===== pip-audit dev =====
No known vulnerabilities found
pip_audit_dev_exit=0
```

Ruff selects flake8-bandit (`S`) in `pyproject.toml` lines 48–60. `uv run --no-sync ruff check .` passed.

### 7.5 Stale security documentation — WARN

`SECURITY.md` lines 3–4 still say: “Project APEX is at the research and foundation stage. It contains no broker connections, no execution code and no credentials.” Current `develop` contains a read-only MT5 bridge, OMS, simulated execution, and `SecretStr` password fields. Supported-versions text still names only `main`.

`HANDOVER.md` §2.8 and blocker `B-CALENDAR` still say the calendar adapter is not wired into runtime/CLI. PR #26 wired it. `CHANGELOG.md` Unreleased notes still stop at PRs #21–#24. This audit PR does not edit those files (out of scope).

---

## 8. Scope 5 — Economic calendar fail-safe (including PR #26)

**Status: PASS**

### 8.1 Runtime and CLI wiring

PR #26 is on the audited baseline (`6bcdd03` / merge `0022ec9`).

- `ApexSettings.calendar` and `RuntimeConfig.calendar` default to unconfigured (`snapshot_path=None`), `stale_after_seconds=21600`, `fail_safe_mode=TREAT_AS_ACTIVE` (`settings.py` lines 84–111; `runtime/config.py` lines 97–129).
- `build_calendar_provider` returns `NullCalendarProvider` when no path is set, otherwise `EconomicCalendarAdapter` over local JSON/CSV (`src/apex/runtime/calendar.py` lines 82–111).
- CSV snapshots require caller-supplied `csv_source_id` and `csv_refreshed_at`; missing metadata raises `ConfigError` (lines 70–79).
- `ApexPipeline` always builds `self._calendar_provider` (`pipeline.py` lines 394–396) and injects it into trade management only when enabled (lines 397–403).
- CLI `run-shadow` / `replay` accept `--calendar-snapshot`, `--calendar-format`, `--calendar-csv-source-id`, `--calendar-csv-refreshed-at`, `--calendar-stale-after-seconds`, `--calendar-fail-safe-mode` (`cli/main.py` lines 62–98, 196, 206).
- Naive CSV timestamps are rejected (`cli/main.py` lines 387–398).

Live probes:

```
provider_type NullCalendarProvider
windows ()
missing_windows (... event_id='CALENDAR_FAILSAFE' ... impact='HIGH' ...)
failsafe_duration_seconds 0.0
RAISE CalendarError calendar fail-safe (MISSING): calendar snapshot file is missing: ...
```

`EventRiskRule.evaluate` treats any non-empty window tuple as active (`src/apex/trade_management/rules.py` lines 935–937), so the zero-duration fail-safe window still triggers tighten/close.

### 8.2 Fail-safe modes

`EconomicCalendarAdapter.active_windows` (`calendar.py` lines 963–974):

- Unhealthy snapshot + `TREAT_AS_ACTIVE` → one HIGH window `event_id=CALENDAR_FAILSAFE`.
- Unhealthy snapshot + `RAISE` → `CalendarError`.
- Fresh empty snapshot is assessed and returns `()` (`tests/unit/test_economic_calendar.py::test_fresh_empty_calendar_is_assessed_and_returns_no_windows`).

Pipeline `RAISE` handling: `CalendarError` during trade management engages the kill switch and writes `calendar_failsafe_halt` (`pipeline.py` lines 844–855). Test: `tests/integration/test_runtime_calendar_wiring.py::test_raise_fail_safe_halts_pipeline_when_snapshot_missing`.

Unconfigured source uses `NullCalendarProvider` and does **not** emit `CALENDAR_FAILSAFE` (`runtime/calendar.py` lines 87–93). That is documented in `docs/engineering/economic-calendar.md` §7.1. Combined with default-OFF trade management, an unconfigured calendar does not invent events.

When trade management is enabled with an `EconomicCalendarAdapter`, `PipelineTradeManager` includes the `event_risk` rule (`runtime/trade_management.py` lines 145–147). With `NullCalendarProvider`, event-risk is omitted (lines 58–69).

### 8.3 No invented events, no hardcoded HTTP keys

- Adapter module docstring: never fabricates events or release times, never embeds API keys (`calendar.py` lines 3–6).
- `HttpCalendarFeed` requires caller-supplied `https://` URL; optional key is read from an environment variable at request time (`calendar.py` lines 631–676).
- Runtime wiring uses only `JsonSnapshotFeed` / `CsvSnapshotFeed`. HTTP calendar URLs are not runtime/CLI options (`docs/engineering/economic-calendar.md` §7.1).
- Tests: `tests/unit/test_runtime_calendar.py` (defaults, JSON/CSV load, missing CSV metadata, missing/stale/corrupt fail-safe, RAISE); `tests/unit/test_cli_calendar.py`; `tests/unit/test_economic_calendar_failures.py::test_http_feed_rejects_non_https_and_missing_key`; `tests/integration/test_runtime_calendar_wiring.py` (seven tests including live-broker refusal).

**Documented residual:** no authorized live vendor calendar or credentials ship in this repository. Operators must supply a local snapshot. That is an operational dependency, not a fail-open bug.

---

## 9. Scope 6 — Operational reliability and auditability

**Status: WARN**

### 9.1 Hash-chained ledgers — PASS

`HashChainedLedgerStore` (`src/apex/monitoring/ledger.py` lines 1–11, 42–61) uses SHA-256 over canonical JSON, genesis prev-hash of 64 zeros, and `fcntl.flock` on append. `verify_ledger_file` rejects empty/invalid chains.

OMS audit events are separately hash-chained (`src/apex/execution/store.py`).

Tests: `tests/unit/test_monitoring_ledger.py` (parity with apexlive, multiprocess append, tamper detection, anchors). CLI: `apex verify-ledgers`.

Pipeline writes cycle, DQ-block, decision, reconciliation-halt, and calendar-failsafe records to `PORTFOLIO.jsonl` (`pipeline.py`).

### 9.2 Durable state and restart — WARN

Present and tested:

- `FileRiskStateStore` atomic write + SHA-256 envelope (`src/apex/risk/state.py`).
- `JsonOmsStateStore` persistence (`pipeline.py` lines 331–341).
- Restart recovery of daily/rolling halts: `tests/integration/test_risk_parity.py::test_restart_recovery_preserves_daily_and_rolling_halts`.
- Pipeline rehydrates simulated broker positions/orders from OMS (`pipeline.py` lines 343–344, 467–471).
- Runbook: `docs/runbooks/restart-boot-recovery.md` (Engine 02 / shadow host procedure).

Gap: `_recover_equity_usd` / `_recover_peak_equity_usd` catch bare `Exception` and fall back to `initial_equity_usd` (`pipeline.py` lines 446–465). Live probe after writing `{broken` to `risk_state.json`:

```
fresh_equity 500.0
restart_equity_after_corrupt_state 500.0
authority_state_corrupted True
```

The authority correctly marks state corrupted and will HALT on the next `evaluate()`. Equity tracking itself fail-opens to the configured initial equity. If persisted equity had diverged from `initial_equity_usd`, a corrupt file would silently reset the pipeline equity figure.

### 9.3 SQLite bar store — present, not wired into runtime WARN

`SqliteBarStore` exists (`src/apex/data/store.py`) and is tested in `tests/unit/test_data_feeds_and_store.py`. `src/apex/runtime` does not import it. Replay loads bars through `HistoricalBarLoader` from `book.data_path` (`src/apex/runtime/replay.py` lines 42–54). Durable SQLite persistence is a data-package capability, not a runtime restart dependency today.

### 9.4 Data quality gate — PASS

`FailClosedDataQualityGate` blocks empty bars, bad OHLC, open-market gaps, stale feeds, clock skew, and unhealthy feeds (`src/apex/data/quality.py`). Unhealthy symbols skip signal generation (`pipeline.py` lines 583–592). Test coverage includes runtime DQ-block paths in `tests/integration/test_runtime_e2e.py`.

Replay currently calls `pipe.step(..., skip_staleness_check=True)` (`replay.py` line 108), which is appropriate for historical replay and would be unsafe if reused unchanged for a live shadow loop. `run_shadow_loop` should be reviewed separately before any host promotion; this audit did not find a live-order consequence because execution remains simulated.

### 9.5 Drift monitor — PASS with environment skip

`ForecastBandDriftMonitor` (`src/apex/monitoring/drift.py`) implements pre-registered alarm/disable rules, including `LEDGER_INVALID` and `FEED_STALENESS`. Unit tests: `tests/unit/test_monitoring_drift.py`. One parity test skipped on this VM because `research/live/.venv` is absent (CI-equivalent).

### 9.6 Coverage residual

Full-suite coverage was **90.06%**. `src/apex/runtime/pipeline.py` coverage was **76%** (433 statements, 84 miss), including trade-management apply/flatten helpers (lines 929–1028) and several DQ/ledger branches. Emergency flatten through the pipeline is therefore less thoroughly exercised than the unit-level protection controller.

---

## 10. Findings register

Severity uses Critical / High / Medium / Low. No Critical live-order path was found.

### High

| ID | Finding | Evidence | Remediation |
| --- | --- | --- | --- |
| P8-H1 | Default `RiskDecision` HMAC key is `SHA-256(authority_id)` and is therefore public. A forged APPROVED decision verified and was accepted by `RiskDecisionVerifier`. | `src/apex/risk/authority.py` 172–176; `src/apex/runtime/pipeline.py` 164–165, 269–272; live probe §5.3 | Require a secret signing key from the environment/vault. Refuse startup if the key is missing. Never derive the key from a public identifier. Add a test that the default constructor cannot verify a forged decision. |
| P8-H2 | OMS accepts the authority signature without binding `symbol`, `side`, `order_type`, or intent lots. Live probe: same `intent_id`, different symbol/side/lots, verification succeeded. | `src/apex/risk/authority.py` 95–106; `src/apex/execution/verification.py` 141–148; live probe §5.4 | Make the intent-binding HMAC mandatory. Include symbol/side/lots in the authority payload, or require both signatures. Reject any decision whose bound intent fields do not match. |
| P8-H3 | `apex kill-switch engage --flatten` records `flatten_paper_positions=true` and does not flatten `ApexPipeline` positions. | `src/apex/cli/main.py` 154–155, 332–333; `src/apex/monitoring/controls.py` 159–177; `src/apex/runtime/pipeline.py` has no `flatten_paper_positions` read; live probe §6.5 | On halt-with-flatten, close simulated OMS/broker positions (or refuse `--flatten` until implemented). Add an integration test that open positions are gone after `--flatten`. |

### Medium

| ID | Finding | Evidence | Remediation |
| --- | --- | --- | --- |
| P8-M1 | Runtime OMS verifier sets `max_decision_age_seconds=None`, so a 30-day-old signed approval was accepted. Default verifier TTL is 300s. | `pipeline.py` 332–336; `verification.py` 77, 155–163; live probe §5.4 | Keep a finite TTL in `ApexPipeline`. For replay, pass an explicit clock/`now` rather than disabling expiry. |
| P8-M2 | `RiskLimitsConfig` defaults match the charter, but YAML/env can loosen them (5% / 10% / 99 positions / 1:1 R:R / 20% daily halt). Concurrent positions have no upper bound. | `settings.py` 42–48; live probe §5.1; `apex status --json` showed defaults only when unset | Treat charter values as hard ceilings (`le=` equal to the owner limits) unless an owner-authorization field is present. Cap `max_concurrent_positions` at 4 by default and as a ceiling. |
| P8-M3 | Corrupt `risk_state.json` resets pipeline equity to `initial_equity_usd` via bare `except Exception`. Authority separately fail-closes on evaluate. | `pipeline.py` 446–465; live probe §9.2 | Fail closed on risk-state load errors: refuse pipeline start or halt immediately. Do not substitute initial equity. |
| P8-M4 | `ModificationRiskGate` default signing key is the public constant `b"apex-risk-mod-authority-dev"`. Pipeline trade management overrides it with the same derived authority key as P8-H1. | `protection.py` 166; live probe printed `default_mod_key b'apex-risk-mod-authority-dev'`; `runtime/trade_management.py` 153 | Remove the default. Require the same secret key policy as P8-H1. |
| P8-M5 | JSON logs only serialize/redact `extra_fields`. Other `extra=` payloads are dropped, so risk/OMS structured fields are missing from JSON logs. | `logging.py` 64–66; live probe §7.3; `authority.py` 344–348 | Normalize all log sites to `extra_fields` and keep recursive redaction. |
| P8-M6 | With trade management OFF, reconciler CRITICAL `UNPROTECTED_POSITION` halts new entries and does not flatten the unprotected simulated position. Emergency flatten runs only when trade management is enabled. | `reconciler.py` 144–166; `pipeline.py` 397–403, 879–892 | Either flatten on reconciler unprotected CRITICAL, or document that flatten requires `trade_management_enabled=True` and keep that default explicit in runbooks. |

### Low

| ID | Finding | Evidence | Remediation |
| --- | --- | --- | --- |
| P8-L1 | Missing kill-switch file is treated as not halted. | `kill_switch.py` 285–291; live probe §6.4 | Acceptable for first boot if documented. Optionally require an explicit initialized file after first start. |
| P8-L2 | `apex.risk.ipc.main` kill-switch path is `<state_dir>/kill_switch.json`, not `controls/risk_kill_switch.json`. | `ipc.py` 478, 509; `pipeline.py` 265–266 | Align paths or document the IPC CLI as a separate state directory. |
| P8-L3 | `SqliteBarStore` is implemented and tested but unused by `apex.runtime`. Replay reads files via `HistoricalBarLoader`. | `store.py`; `replay.py` 42–54; grep of `src/apex/runtime` found no `SqliteBarStore` | Wire the store into shadow/replay if durable bar persistence is a runtime requirement; otherwise document that runtime durability is OMS/risk/ledger JSON, not SQLite bars. |
| P8-L4 | `SECURITY.md`, `HANDOVER.md` `B-CALENDAR`, charter status line, and `CHANGELOG.md` lag `develop` after PRs #25–#26. | `SECURITY.md` 3–4; `HANDOVER.md` 110–111, 158; `docs/project-charter.md` line 8 | Truth-up those documents in a dedicated docs PR. |
| P8-L5 | `src/apex/runtime/pipeline.py` coverage 76%; trade-management apply/flatten helpers are among the missing lines. | pytest coverage report this run | Add pipeline tests for MOVE_STOP / flatten / emergency halt with trade management enabled. |
| P8-L6 | Replay disables DQ staleness checks (`skip_staleness_check=True`). | `replay.py` 108 | Keep for historical replay; do not reuse that flag for a live shadow loop. |

### Informational

| ID | Note |
| --- | --- |
| P8-I1 | No authorized live calendar vendor is configured. Unconfigured runtime uses `NullCalendarProvider` and invents no events. |
| P8-I2 | `ExecutionInterlock` can be unlocked in-process with all three guards; Wave 2 live adapter still cannot send orders. |
| P8-I3 | Two tests skipped on this VM (`pandas` absent; `research/live` venv absent). Full suite still met the 85% coverage gate at 90.06%. |
| P8-I4 | Historical parquet datasets remain gitignored and were not present on this VM. |

---

## 11. What held up

- Live/demo order hard-lock across interlock, pipeline, live adapter, MT5 whitelist, and CLI.
- Owner risk defaults on a clean process (`apex status --json`).
- Fail-closed risk vetoes for kill switch, corrupt risk state, clock anomalies, missing specs/FX, invalid stops, and position caps.
- Reconciler CRITICAL halt for `sl=0` / missing / non-finite stops.
- Trade management default OFF; enabling it does not unlock live execution.
- PR #26 calendar wiring: local snapshots only, fail-safe on missing/stale/corrupt, RAISE halt, no invented CSV metadata, no hardcoded HTTP keys.
- Hash-chained ledger verification and tamper tests.
- `pip-audit` clean for prod and dev exports.
- No committed secrets found by the scans in §7.1.
- Required lint, format, type-check, and coverage gates passed on this run.

---

## 12. Recommended remediation order

Do not treat this list as authorization to change `src/` in this documentation PR.

1. **P8-H1 / P8-H2 / P8-M1 / P8-M4** — secret signing keys, intent-binding verification, restore decision TTL.
2. **P8-H3 / P8-M6** — make emergency flatten real for CLI `--flatten` and for unprotected positions.
3. **P8-M2 / P8-M3** — hard-cap owner limits; fail closed on corrupt risk-state recovery.
4. **P8-M5 / P8-L5** — log-field consistency and pipeline trade-management tests.
5. **P8-L4** — documentation truth-up (`SECURITY.md`, handover, changelog, charter).
6. Keep live/demo execution hard-locked until WP-11 owner approval **and** the High findings above are closed.

---

## 13. Out of scope / not claimed

- No strategy profitability or Gate 4/5 validation claim.
- No MT5 host, Wine, or Vault connectivity on this VM.
- No `research/live` or `apexbt` suite re-run in this audit (root package gates only, plus targeted `src/apex` tests).
- No modification of `src/`, `tests/`, `research/`, `HANDOVER.md`, or `docs/governance/task-registry.json`.
- This report does not replace owner review.

---

## 14. Command transcript excerpts

Ruff / mypy:

```
All checks passed!
417 files already formatted
Success: no issues found in 147 source files
```

Full pytest:

```
================= 348 passed, 2 skipped, 8 warnings in 27.10s ==================
Required test coverage of 85% reached. Total coverage: 90.06%
```

`pip-audit`:

```
No known vulnerabilities found
No known vulnerabilities found
```

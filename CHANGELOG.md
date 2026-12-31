# Changelog

All notable changes to Project APEX are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Research: diagnosed the remaining 2025-to-present dual-run divergences from per-bar traces and corrected the findings ([findings](research/dual_run/results/exness-2025-to-present/PARITY_FINDINGS.md), [release readiness](docs/status/RELEASE-READINESS-2026-12-31.md)). A verification rerun reproduced every per-book metric. The 30 residual XAUUSD H4 signal mismatches come from the fixed-length runtime window disabling the strategy's shadow stop/target sync; runtime equity is not marked to market; stop-anchor, cost/swap, risk-veto and drawdown-halt differences account for the rest. Dual-run parity (ADR-0006 gate 1) is still not met.

- Research: re-ran the full 9-book 2025-to-present dual-run at `23996d0` after fixing simulated fill timing (PR #93) and 2024–2026 metals holiday closures (PR #95) ([findings](research/dual_run/results/exness-2025-to-present/PARITY_FINDINGS.md), [release readiness](docs/status/RELEASE-READINESS-2026-12-31.md)). Mean signal alignment rose from 0.9953 to 0.9980, look-ahead PnL inflation is eliminated (BTC D1/H4 have 0 signal and 0 position-count mismatches), and XAUUSD signal mismatches fell from 108 to 30. Status remains `divergence` due to swap/cost/stop-anchor differences, DD-breaker halt-accounting differences, 30 residual XAUUSD mismatches, and intentional fail-closed DQ blocks on genuine missing bars.

- Ops: boot recovery restores missing Wine from a persistent snapshot under `/workspace/mt5/wine-persistent/` using `scripts/apex_wine_recover.py`.

- Research: committed the 2025-to-present dual-run of `apex.runtime` versus `apexbt`/`apexlive` for the 9 pre-registered books ([findings](research/dual_run/results/exness-2025-to-present/PARITY_FINDINGS.md)). Result: `divergence` on all 9 books. Harness-only changes: economic calendar disabled in historical replay, strategy warmup seeding, replay ledger fast path, `--max-workers`. Runtime findings that block ADR-0006: simulated market orders fill at the open of the signal bar (look-ahead versus next-bar-open backtest semantics; replay/simulator path, not demo order placement), and `DQ_GAP_OPEN_MARKET` blocks after holiday closures missing from `broker_holiday_calendar.json` or missing bars. `src/apex` unchanged.
- Test: pin the OMS clock in `test_pipeline_simulated_broker_oms_reconciler_and_sl0_protection` to the scenario time (2026-12-31 13:30 UTC). The test failed on every branch once the wall clock passed 13:35 UTC, because the 300 s risk-decision age check uses the wall clock. Test only; no `src/apex` change.
- Docs: release-readiness and PHASE-09 status record ([docs/status/RELEASE-READINESS-2026-12-31.md](docs/status/RELEASE-READINESS-2026-12-31.md)); TM-162 recorded as complete with 0 of 162 adopted and trade management off.

- Research: Monte Carlo of the 8-book Exness Pro demo portfolio at $504.51 ([research/monte_carlo](research/monte_carlo/README.md)). Stationary block bootstrap and iid comparison, 10,000 paths, 50% haircut, no-edge and BTC correlation stress, and 0.5%/1%/1.5% risk sensitivity. Research only; no runtime, risk-limit or trade-management change.
- Research: follow-up evaluation of `event_risk` (historical high-impact calendar) and `time_stop` ([results](research/trade_management/followup_event_time/RESULTS.md)). 0 of 63 configurations adopted; neither rule beats the initial-stop baseline on any of the 9 books. `event_risk` is partially tested (about 17% of high-impact JPY rows have no recoverable time; calendar ends 2025-04-07). 63 new trials; cumulative APEX trials 43,450. Trade management stays off.

- Research: pre-registered the trade-management follow-up for the two rules left untested by the canonical evaluation, `event_risk` (with a historical calendar) and `time_stop` ([plan](research/trade_management/followup_event_time/PREREGISTRATION.md)). 63 new trials; cumulative APEX trials 43,450. Trade management stays off.

- Ops: MT5 demo auto-login through the read-only bridge before the runner starts,
  and `scripts/apex_boot_recover.sh` for idempotent boot recovery of the terminal,
  shadow, calendar loop, paper tracker, and demo runner.

### Fixed

- Demo signing-key precedence: the demo supervisor previously kept any inherited `APEX_RISK_SIGNING_KEY` without checking the configured key file. A stale inherited key made the write bridge refuse orders and halted the demo runner. The supervisor and restart script now always load the mode-600 key file and refuse to start, reporting only SHA-256 fingerprints, when an inherited key differs or the file is missing or invalid. The emergency kill switch warns loudly and uses the file key.

- Demo position ownership across cycles: every supervised demo cycle is a fresh process, so the MT5 adapter lost its in-memory map from broker positions to strategies and reported the broker comment (`apex:<client order id>`) as the position's `strategy_id`. Portfolio construction then re-proposed an entry for a book that already held a position. The adapter now recovers the owning strategy from the durable order audit log, and the book's signal is skipped as `position_already_open`. Manual positions remain foreign and are still excluded under `foreign_positions: exclude_from_limits`.

- Demo runner per-book lookback on the MT5 rpyc path: the extra-timeframe fetch in `run_shadow_loop` reused the loop variable of the preceding per-symbol loop (the last configured book, the USDJPY M15 book), so every series fetched there requested only 300 bars. `T09_BTC_H1_CENT` therefore received 300 H1 bars, fewer than its 384-bar channel needs, and emitted no signal, so its standing long signal never reached portfolio construction on the demo runner. `P2_BTCUSD_ROC_H4_CENT` and `P3_BTCUSD_VOLEXP_H4_CENT` received 300 H4 bars instead of 1,500 and 1,000. The fetch now uses the lookback of the requested (symbol, timeframe) series. A regression test records the requested limits on a stub rpyc feed.

- Demo runner strategy state: `apex run-demo` now rebuilds each book's strategy state on every cycle by replaying the fetched closed-bar window on a fresh strategy instance, and fetches a per-book lookback (300 bars by default; 1,500 for `T09_BTC_H1_CENT` and `P2_BTCUSD_ROC_H4_CENT`, 1,000 for `P3_BTCUSD_VOLEXP_H4_CENT`). The demo supervisor runs `apex run-demo --once` every minute, so every cycle started from fresh strategy state and evaluated only the latest bar; stateful strategies then lost carried channel state, shadow positions and holding counters. In a 90-day replay (2026-09-25 to 2026-12-25) all 8 demo books produced signals differing from continuous full-history evaluation; after the fix all 8 match on every evaluated bar. The data-quality gap scan still uses the most recent 300 bars, so the longer windows do not change DQ blocking. `apex run-shadow` and historical replay are unchanged.

- Paper shadow restart: restore each book's original warmup and replay the entry blocks recorded in its ledger; refuse to rebuild a book when recorded bars are missing ([incident](docs/verification/shadow-restart-balance-2026-12-31.md)).

- Data quality / holiday calendar: added the 8 observed 2024–2026 metals exchange holiday closures to `src/apex/data/broker_holiday_calendar.json` (Good Friday 2024/2025/2026, US Thanksgiving Friday early closes 2024/2025, US Independence Day early closes 2025/2026, US Juneteenth early close 2026), eliminating false `DQ_GAP_OPEN_MARKET` blocks on XAUUSD H4. Genuine missing open-market bars (BTCUSD H1 2025-08-23 10:00 UTC; USDJPY M15 2025-01-03 11:45–12:45 UTC) intentionally remain fail-closed.

- MT5 supervisor: leave a responsive read-only bridge running during broker disconnects, and log and retry other failed health probes before restarting it.
- Runtime simulation / replay: defer simulated broker fills to the next bar's open (`LocalSimulatedBrokerAdapter(defer_fills=True)` + `ApexPipeline._fill_pending_simulated_orders`). Orders decided on closed bar `t` now remain `SUBMITTED` until bar `t+1` arrives and fill at `bar_{t+1}.open` before intrabar stop/target exit checks, eliminating same-bar look-ahead and matching `apexbt`/`apexlive` semantics. Demo mode (`DemoExecutionCoordinator` / `Mt5DemoBrokerAdapter`) is unaffected.

- Demo runner: skip simulated bar-level stop/target exit checks (`_update_open_positions`) when `broker_mode == "demo"`. Previously, a closed bar touching a demo position's stop or target while MT5 still held the position popped the position from OMS and triggered a reconciliation halt. Broker-side stops and broker snapshots now exclusively own demo position state.

- Demo runner: `demo_execution.foreign_unprotected_action: halt | warn` (default `halt`; owner decision 2026-12-31 12:33 GMT, `owner-chat-2026-12-31T12:33Z-foreign-unprotected-warn-only`). With `foreign_positions: exclude_from_limits` and `warn`, a manual (foreign) position without an SL is a WARNING `FOREIGN_POSITION_UNPROTECTED` finding, logged, written to `alerts.jsonl` at WARNING and listed in `status.json` `foreign_unprotected_warnings`, and it neither halts nor blocks entries. APEX's own unprotected positions still halt and follow the emergency re-protect/flatten logic. APEX never modifies or closes manual positions. Account-level breakers and limit values unchanged.

- Demo runner: broker positions whose SL is at breakeven or locks profit (SL at or beyond entry) no longer crash the cycle with `ValueError: SHORT initial_stop must be strictly above entry_price`. They are `PROTECTED` with zero open risk. Unmodelable positions become a CRITICAL `POSITION_MODELING_FAILED` finding and halt instead of raising.

### Added

- Demo runner: `demo_execution.foreign_positions: exclude_from_limits` (owner decision 2026-12-31 12:01 GMT). Manual positions are excluded from APEX's position and open-risk limits; protected manual positions are INFO `FOREIGN_POSITION_PROTECTED`; manual positions without an SL stay a CRITICAL `UNPROTECTED_POSITION` halt. APEX never modifies or closes manual positions in this mode. Account-level breakers unchanged.

- Demo runtime: a disconnected terminal or non-positive broker equity is treated
  as feed unavailable. The cycle alerts and skips new entries instead of engaging
  an equity-drift halt. Genuine positive-equity drift still halts.
- Docs: record that `feat/apex-integration` was deleted at 09:20 GMT on
  2026-12-31, and that continuous demo trading is live on demo account 436921728.


- Verification: recorded the 15-minute live read-only dry run of the RPyC feed.

- Data / Runtime: `data_source: mt5` now reads live bars per book timeframe,
  ticks and account information from the read-only RPyC bridge on
  `127.0.0.1:18812` using a query-only whitelist. The demo supervisor runs with
  `--extra mt5` and checks the configuration before enabling AlgoTrading.

- Ops / Runbooks: added `scripts/mt5_algotrading_ctl.py` (SHA-256-verified `common.ini` backup/enable/restore), `scripts/demo_runner_supervisor.sh` (`start|stop|status|kill-switch`), [docs/runbooks/demo-trading-enablement.md](docs/runbooks/demo-trading-enablement.md), [docs/runbooks/demo-trading-operations.md](docs/runbooks/demo-trading-operations.md), and the [2026-12-31 dry-run verification report](docs/verification/demo-runner-dry-run-2026-12-31.md).

### Fixed

- Data quality: expected broker holiday closures are loaded from
  src/apex/data/broker_holiday_calendar.json, including Christmas 2026,
  New Year 2026/27, and gold's 16:00 GMT early close on 27 November 2026.
  Unexplained gaps remain fail-closed. A listed closure also keeps staleness
  from treating a closed holiday market as a stale feed.


- Demo runner: demo mode now signs risk decisions with the shared
  `APEX_RISK_SIGNING_KEY` instead of a process-local random key. The supervisor
  loads that key from a mode-600 file, and `scripts/demo_runner_restart.sh`
  restarts the runner after a reboot without retyping the key. The AlgoTrading
  controller now points at `/workspace/mt5/terminal-data/Config/common.ini`.


- Runtime (`broker_mode: demo`): synced local OMS positions after confirmed broker reduce-only closes and emergency `FLATTEN_AND_HALT` actions, and scoped `feed_stale` in protection verification to symbols with open positions so weekend FX/Gold closures do not false-trigger emergency flattens on open 24/7 `BTCUSD` positions.

- Runtime / CLI: wired `broker_mode: demo` into `ApexPipeline`, `run_demo_loop`, and `apex run-demo` with all four mandatory startup guards (`environment: demo`, `ExecutionInterlock` + `owner_authorization_ref`, `APEX_DEMO_ORDERS_ENABLED=1`, pre-flight `trade_mode == DEMO` + allow-listed login, port 18812 refused). Connects `DemoExecutionCoordinator` / `Mt5DemoBrokerAdapter` / `OrderAuditLog`, live broker equity sizing, per-cycle reconciliation + `ProtectionVerifierAdapter` + `EmergencyProtectionController` (re-place SL or reduce-only flatten + halt), reduce-only kill-switch flattening, atomic `status.json`, and durable `alerts.jsonl`. `apex run-shadow` refuses `broker_mode: demo`; simulated mode stays the default.

- Runtime / Portfolio: added Exness Pro 8-book demo profile (`exness_pro_demo_8book` in `src/apex/runtime/demo_profiles.py`, example `docs/handbook/examples/demo-exness-pro-436921728.yaml`), `OrderIntent.horizon` tagging, MT5 hedging `reduce_position_id` population on exits, `allow_opposite_symbol_positions` and `max_positions_per_symbol` guards in `EqualWeightPortfolioConstructor`, ADR-0012 min-lot exception proposal wiring for non-scalping demo entries, and fail-closed `evaluate_scalping_horizon_gate`.

- Verification: committed re-runnable MT5 demo micro-order driver (`scripts/verify_mt5_demo_micro_order.py`) with no-retry and duplicate-safe guards. Default mode sends no orders.

- Execution: durable hash-chained order audit log (`OrderAuditLog`) on disk. OMS, demo coordinator and MT5 demo adapter events, including broker requests and responses before and after each broker call, are appended and fsynced. The log can be verified and replayed to reconstruct open positions and comment-to-strategy origins after a process exit.

### Fixed

- Verification driver: `--entry-intent-id` selects the entry intent. The duplicate guard still blocks a repeated attempt of the same intent and a broker-history match for that intent's comment. The rerun sequence halts the dedicated test kill switch before the emergency flatten.

- MT5 demo write bridge: `scripts/start_mt5_demo_write_bridge.sh` launches through `scripts/mt5_demo_write_bridge_launcher.py`, which adds the repository sources to `sys.path`. Wine Python ignores `PYTHONPATH`. `apex.risk` file locks use a portable lock (`fcntl` on POSIX, `msvcrt` on Windows) instead of importing `fcntl` directly.

- Risk authority: explicit reduce-only closes of an existing opposite position are no longer vetoed by the global kill switch, a daily or rolling drawdown halt, or a suspended strategy. They are still signed, audited and capped at the open position size. Entries remain vetoed while halted.

### Fixed

- Risk authority: reduce-only closes are matched to open positions by broker ticket and symbol instead of strategy label, so an emergency close of an MT5 position (whose `strategy_id` is the `apex:<id>` comment) is recognised as reducing. Unmatched, ambiguous or oversized closes now report `REDUCE_ONLY_*` reasons instead of `INVALID_STOP`. New optional `OrderIntent.reduce_position_id` names the target ticket and is bound by the decision signature when set. `Mt5DemoBrokerAdapter` maps the MT5 comment back to the originating order, intent and strategy.
- MT5 demo write bridge: `positions_get()` / `orders_get()` no longer pass explicit `None` filters to MetaTrader5, which made unfiltered reads return an empty list while a position was open (found during the 2026-12-31 demo micro-order verification).

### Added

- Read-only live scalping forward paper-tracker (`research/scalping/paper_tracker.py`, `paper_tracker_config.json`, `scalp_paper_tracker.sh`, `tests/unit/test_scalping_paper_tracker_readonly.py`): tracks 10 frozen Round 2/3 scalping leaders on the live Exness demo feed via `127.0.0.1:18812` (hard-isolated from port `18813` and all order paths), appends every entry/exit to a SHA-256 hash-chained ledger at `/workspace/apex-scalp-paper/paper_ledger.jsonl`, and reports running expectancy, PF, and DSR via `scalp_paper_tracker.sh status`. Documented in `docs/handbook/07-monitoring-logs-reports.md`.
- Round 3 scalping walk-forward harness and SHA-256 hashed results (`research/scalping/run_walkforward_r3.py`, `research/scalping/results_r3/`): evaluated 44 `(hypothesis, account)` combinations on Exness Pro and Zero at `$504.31` (`88` new trials, `43,063` cumulative). Verdict: **NO TRADE** (`0 / 44` passed). H4 causal regime filtering roughly doubled XAUUSD per-trade expectancy (`+0.1151R` / `+0.1278R`, PBO `0.13–0.17`) and cross-symbol pooling reached Sharpe `+1.45` / study DSR `0.4999` / cumulative DSR `0.0398` (still below the `0.95` bar). `evidence_registry.json` remains unchanged at `0` approved pairs.
- Round 3 scalping edge-search pre-registration (`research/scalping/PREREGISTRATION_R3.md`): documents the Round-2 Standard-account anomaly (`SCALP_TOD_MEAN_REVERSION_M15` AUDUSD, n=10 low-sample artifact) and pre-registers 4 disciplined hypotheses on the Round-2 leaders (H4 causal regime/directional bias, peak-liquidity + tight spread/vol gates, genuine M5 resampled from local M1, and cross-symbol pooling; 88 new trials, 43,063 cumulative) on Exness Pro and Zero at $504.31.
- Round 2 scalping multi-account walk-forward results (`research/scalping/results_r2/`, `RESULTS_R2.md`, `SHA256SUMS.txt`): evaluated 320 `(strategy, symbol, account_type)` combinations across Exness Standard, Pro, Raw Spread, and Zero at the `$504.31` reference balance (45 Round-1 M15 pairs + 35 new causal M15 pairs; 210 new alpha trials, 42,975 cumulative). Verdict: **NO TRADE** (`0 / 320` passed; best study DSR `0.2209`, best cumulative DSR `0.0139` vs `0.95` bar; switching to Raw Spread or Zero does not rescue any tested scalping detector). `evidence_registry.json` remains empty (`0` approved pairs, SHA-256 verified).
- Round 2 scalping edge-search pre-registration (`research/scalping/PREREGISTRATION_R2.md`): models all four official Exness account cost structures (Standard, Pro, Raw Spread, Zero), schedules Round-1 M15 re-evaluation across all four cost models, and pre-registers 6 new causal M15 detectors (session ORB, daily VWAP reversion, 12:30/13:30 UTC macro-impulse drift, and time-of-day filtered EMA pullback, breakout-retest, and mean-reversion; 210 new trials, 42,975 cumulative) at the $504.31 reference balance before any evaluation run.
- Verification report for the one-time MT5 demo micro-order run (`docs/verification/mt5-demo-micro-order-verification-2026-12-31.md`): item 9 passed, items 8 and 10 failed.
- Scalping evidence-registry hook (`src/apex/scalping/evidence.py`, `QuantitativeValidationAgent.from_registry_file`): loads and SHA-256-verifies versioned `research/scalping/evidence_registry.json` (`schema_version = 1.0.0`), admits only `(strategy_id, symbol)` pairs that pass all pre-registered walk-forward criteria (OOS trades >= 30, positive net expectancy, PF > 1.0, cumulative DSR >= 0.95, PBO < 0.50, >= 50% min-lot feasibility), and fails closed on missing, corrupt, or tampered registries (`QUANT_EVIDENCE_REGISTRY_MISSING` / `QUANT_EVIDENCE_REGISTRY_INVALID`). Documented in [ADR-0009](docs/decisions/0009-autonomous-scalping-layer.md).
- Documentation protocol committed as [docs/governance/documentation-protocol.md](docs/governance/documentation-protocol.md) (PR #50) and referenced from CONTRIBUTING and the pull request template, with the Definition of Done checklist.
- Authoritative operational handbook in [docs/handbook/](docs/handbook/README.md), and a README rewritten as the entry point with a Quick Start.
- Non-required CI job "Documentation synchronization gate" ([scripts/docs_sync_gate.py](scripts/docs_sync_gate.py)): internal Markdown link and anchor checks, validation of handbook configuration examples through `apex.config` and `apex.runtime.config`, and a check that pull requests changing `src/apex/{risk,execution,brokers,scalping,runtime,config}` or `research/live` also change `docs/` or `CHANGELOG.md` (override: `docs-not-needed` label or `Docs-Not-Needed:` commit trailer).
- `.env.example` with placeholder values only.

### Fixed

- Status documentation now records PR #57 (scalping evidence registry, 0 of 85 pairs approved), the scalping walk-forward verdict (NO TRADE) and the current Exness Pro demo balance ($504.31). The handbook index links to the capability matrix and ADR-0006.
- The pull request template now uses the `feat/` branch prefix, SECURITY.md states that `develop` is the active integration branch and `main` holds releases, and the `research/live` README uses a path relative to the repository root.
- HANDOVER link to its Verification section pointed at a missing anchor.
- HANDOVER link to ADR-0011 pointed at a path relative to `docs/` instead of the repository root.
- Handbook and configuration reference updated for the default economic calendar added by PR #48 (default snapshot path, 24-hour staleness, `apex calendar` commands).

Wave 2 production work is merged on `develop` (PRs #13–#20, close `57c758f`). Wave 1 follow-ups PRs #21–#24 are also merged (`8d302b2`). GitHub default branch `main` remains the foundation commit `375f662`. Live and demo broker execution stay hard-locked behind `apex.execution.ExecutionInterlock`. Resume notes: [HANDOVER.md](HANDOVER.md).

### Changed

- `CausalTrendVolRegimeClassifier` now uses float64 rolling sample volatility, an exact sorted-window median, and a per-symbol cache keyed on bar timestamps and OHLC fingerprints. Repeated `classify` calls on a growing history update incrementally instead of recomputing the full series. Regime labels stay causal, `hysteresis_band` behaviour is unchanged, and cold starts, sliding windows, resets, and mutated bars rebuild from the provided sequence. Indicators and reference engines under `research/backtest/` and `research/live/` are unchanged. Live broker execution and trade management remain default `False`.
- Production rolling drawdown defaults in `src/apex` are now soft-only: 5-day 6% and 20-day 8% apply a 0.5x risk multiplier to new entries. Multipliers do not stack when both windows breach. The hard 2.5% daily drawdown ceiling is unchanged. Hard rolling halt remains available as an explicit opt-in (`rolling_drawdown_action="hard"`). Reference engines under `research/` are unchanged. Live broker execution and trade management remain default `False`.
- Trade-management modification decisions in the runtime pipeline are routed through `IndependentRiskAuthority.evaluate_modification` (new `verify_modification_signature`). Checks and signatures are unchanged. In `risk.mode == "ipc"` the pipeline uses a separate local `IndependentRiskAuthority` keyed with the pipeline signing key. Simulation and the `apexbt` hook accept an injected authority and otherwise default to `ModificationRiskGate`. `ModificationRiskGate` and the invariant helpers moved to `apex.domain` and are re-exported from `apex.trade_management`.

- Trade-management contract types moved to `apex.domain.trade_management` and re-exported unchanged from `apex.trade_management.types`; existing imports keep working. `ManagementContext` stays in `apex.trade_management.types` because it references `RegimeState`.

- **Owner decision 2026-12-31 (09:22 GMT):** added a bounded **minimum-lot risk exception** (`risk.min_lot_exception_max_risk_pct = 3.5` hard ceiling, `risk.min_lot_exception_max_concurrent = 1` hard ceiling; tighter/0 allowed). At most one non-scalping trade may be sized at broker `min_lot` when its risk is between 1% and 3.5% of equity; `min_lot` risk above 3.5% is skipped (`MIN_LOT_EXCEEDS_BUDGET` / `MIN_LOT_EXCEEDS_RISK`), a second concurrent exception is rejected (`MIN_LOT_EXCEPTION_LIMIT_REACHED`), and aggregate open risk admission allows `max(2%, exception_risk + other_open_risk <= 4.5%)` while standard trades remain at 1% / 2%. Hard 2.5% daily, 4% 5-day and 6% 20-day drawdown halts are unchanged, and scalping is excluded. See [ADR-0012](docs/decisions/0012-minimum-lot-risk-exception.md).
- **Owner decision 2026-12-31 (08:33 GMT):** restored hard rolling drawdown halts at 5-day 4% and 20-day 6%, reversing PR #39. Charter risk limits are now hard ceilings in src/apex configuration: looser per-trade, aggregate, concurrency, reward-to-risk and drawdown settings, and non-hard rolling actions, are rejected; tighter settings remain allowed. See [ADR-0008](docs/decisions/0008-restore-hard-rolling-drawdown-halts.md).

- (Superseded by the 2026-12-31 owner decision above.) Production rolling drawdown defaults in `src/apex` were changed by PR #39 to soft-only: 5-day 6% and 20-day 8% apply a 0.5x risk multiplier to new entries. Multipliers do not stack when both windows breach. The hard 2.5% daily drawdown ceiling is unchanged. Hard rolling halt remains available as an explicit opt-in (`rolling_drawdown_action="hard"`). Reference engines under `research/` are unchanged. Live broker execution and trade management remain default `False`.

### Added

- CI and status documentation: a non-required `Drift parity (apex.monitoring vs apexlive)` CI job that syncs `research/live/.venv` and fails if the drift or dual-run parity checks are skipped; `docs/status/CAPABILITIES.md` capability matrix; ADR-0006 (Proposed) cut-over plan from `research/live` apexlive to the `src/apex` runtime gated on dual-run parity; HANDOVER and task registry refreshed to 2026-12-31, including the `feat/apex-integration` archive and supersession assessment. README is unchanged. The capability matrix and HANDOVER also record PRs #53, #55 and #56.

- Coverage tests for `runtime/hygiene.py`, `strategies/mean_reversion.py`, `risk/portfolio_sizing.py` and `runtime/pipeline.py`, bringing each module to at least 85% line and branch coverage. Test-only change; no runtime behaviour changes.

### Fixed

- Runtime feed selection: `run_shadow_loop` (and therefore `apex run-shadow`) now honours each book's `data_source`. `historical` keeps reading local files, `mt5` reads the read-only MT5 bridge at `127.0.0.1:18812`, and `binance` reads Binance public market data. Staleness checks run whenever any live feed is used, and a failed live fetch yields no bars so the data-quality gate blocks entries. Symbols configured with conflicting sources are rejected. The pipeline module docstring no longer claims that `DriftMonitor` is wired into `ApexPipeline`. Live order sending stays disabled.

- Runtime safety fail-closed hardening: the OMS risk-decision verifier in `ApexPipeline` now enforces decision expiry (`risk.max_decision_age_seconds`, default 300 s, cannot be disabled); a corrupt or tampered `risk_state.json` at startup engages the global kill switch (`RISK_STATE_CORRUPT_HALT`) instead of falling back to initial equity; `ModificationRiskGate` no longer ships the public default signing key and uses an explicit or per-instance random key; `OrderIntent.reduce_only` adds explicit close semantics, so calendar and pre-trade hygiene entry filters and the risk authority treat an intent as a close only when flagged (the flag is bound into the decision HMAC and carried over risk IPC), and a flagged intent with no matching opposite position is rejected; `CycleReport.calendar_status` and the cycle ledger record report `CALENDAR_NOT_CONFIGURED`, `CALENDAR_HEALTHY`, or the fail-closed `CALENDAR_MISSING` / `CALENDAR_STALE` / `CALENDAR_MALFORMED` status. Charter risk limits and the execution interlock are unchanged; live order sending stays disabled.

- Tier-0 runtime safety: economic-calendar fail-safe now gates new entries even when `trade_management_enabled=False`; `FailClosedDataQualityGate` rejects duplicate and out-of-order bars; `ApexPipeline` returns a structured `CycleReport` on `BrokerError` / `RiskVetoError` and engages the kill switch on risk-authority IPC failure; failed broker stop modifications emit `TM_BROKER_MOD_FAILED`; fill/position ID lineage is propagated and `SkippedSignal` records are hash-chained. Dual-run parity: closing intents are no longer rejected as `INVALID_STOP`, fill-driven closes book realised PnL into runtime equity, and JPY simulated slippage/commission is converted to USD. Live broker execution and trade management remain default `False`; rolling 5d 4% / 20d 6% breaker defaults are unchanged.

### Added

- Isolated MT5 DEMO write bridge (`src/apex/execution/mt5_write_bridge.py`, default `127.0.0.1:18813`, launch scripts under `scripts/`), writable `Mt5DemoBrokerAdapter` (`src/apex/execution/mt5_demo_adapter.py`), and `DemoExecutionCoordinator` (`src/apex/runtime/demo_execution.py`) integrating OMS, `DefaultReconciler`, `ProtectionVerifierAdapter`, and `EmergencyProtectionController` (ADR-0007 re-place-then-flatten default). Shipped hard-disabled behind `ExecutionInterlock` and four live write-bridge guards (`APEX_DEMO_ORDERS_ENABLED=1`, `trade_mode == DEMO`, allow-listed login, and valid unexpired HMAC-SHA256 signed risk decision). Includes the one-time demo micro-order verification runbook (`docs/runbooks/mt5-demo-micro-order-verification.md`) for checkpoints 8, 9, and 10.


- Pre-registered 4-fold walk-forward scalping edge test (`research/scalping/`): evaluated all 5 causal detectors in `PulseScanner` across 9 M15 symbols (Exness MT5 bar-level spreads + Gate 3) and 8 M5 symbols (causally resampled from Gate 3 M1) over 765 study trials (42,765 cumulative APEX trials) under Exness Pro costs and $54.31 min-lot constraints. **0 / 85 pairs passed** (highest cumulative DSR `0.0070`, all 10 strategy×timeframe averages negative after costs, and 0.0%–6.5% min-lot feasibility at $54.31 Pro vs 91.3%–100.0% on Standard Cent). Committed SHA-256 hashed results (`research/scalping/results/`) and versioned `research/scalping/evidence_registry.json` with 0 approved pairs (**NO TRADE**).
- Default economic calendar: `apex calendar refresh` downloads the free public ForexFactory weekly export into a cached, hashed local snapshot, and `apex calendar status` reports its health. `RuntimeConfig` and `ExecutionIntelligenceAgent` use this snapshot by default and block entries when it is missing, corrupt, older than 24 hours (configurable, previously 6 hours) or outside its weekly coverage. `calendar.enabled: false` explicitly disables it; historical replay without an archived calendar is unchanged. Added the standalone `research/live/scripts/calendar_refresh.sh` loop. See [ADR-0011](docs/decisions/0011-public-economic-calendar.md) and the [calendar runbook](docs/runbooks/economic-calendar.md). Existing live-execution interlocks and risk limits are unchanged.
- Trade-management study reconciliation: original `design.md` and pre-registered `PLAN.md` committed verbatim with timestamps (PR #44, `research/trade_management/preregistration/`); canonical evaluation of the 18 production-rule variants on the 9 shadow candidates with 4 walk-forward folds, corrected WP-07 costs, observed spreads, 1.5x/2.0x cost stress, paired bootstrap, CSCV PBO and DSR at N=324 and N=42,338 (`research/trade_management/reconciliation/`). No rule beat the initial-stop baseline under the adoption screen; trade management stays default `False`.

- Tier-1 shadow profile and pre-trade hygiene: opt-in `$500` Exness Standard Cent 10-Book ERC 0.5% profile (Core-8 with `T09_BTC_H1_CENT` suspended plus AUDCAD/GBPAUD H4 mean-reversion diversifiers, Market orders), selectable 8-Book Static InvVol 1% reference core, `max_currency_risk_pct=1.5` parity checks, volatility-axis `±15%` hysteresis with opt-in `VolContraction_HalfSize` 0.5x sizing (trend-axis labels telemetry-only), per-asset spread caps, FX/metals `21:00–23:00` UTC rollover entry blackout (BTCUSD exempt), and `±30m` Tier-1 NFP entry blackout. Default `equal_weight` behaviour, `live_broker_enabled=False`, and `trade_management_enabled=False` are unchanged. Reference engines under `research/backtest/` and `research/live/` are unchanged.
- Shadow portfolio risk-budgeting allocator (`equal_weight` default, opt-in `inverse_volatility` and `risk_parity_erc`) with causal vol/covariance windows, suspended-book zero weights, and cycle telemetry. Live broker execution and trade management remain default `False`.
- Handover documentation, Wave 2 truth-up, ADR index, and machine-readable task registry (`HANDOVER.md`, `docs/governance/task-registry.json`, `docs/decisions/README.md`). ADR slot `0006` is recorded as vacant; no unapproved decision was invented.
- PR #24: trade management wired into `ApexPipeline` behind `trade_management_enabled` (default `False`); `DefaultReconciler` flags missing or non-positive stops as `UNPROTECTED_POSITION`.
- PR #23: economic calendar adapter and safe event-risk policies (`src/apex/trade_management/calendar.py`, `docs/engineering/economic-calendar.md`). Runtime wiring and an authorized live snapshot source remain open.
- PR #22: drift parity test passes one frozen timestamp to both `apex.monitoring` and `apexlive`.
- PR #21: rebased `apex.runtime` pipeline, `apex run-shadow` / `apex replay`, and Exness XAUUSD/XAGUSD session schedule onto `develop`.
- PR #20: `apex.trade_management` (ADR-0007) with composable rules, position state machine, protection verifier, emergency flatten-and-halt default, simulation harness, and `apexbt` hook default OFF. Empirical 162-run trade-management evaluation is not in Git (`0/162`).
- PR #19: Wave 2 contract batch (kill-switch release/resume, `OrderStatus.EXPIRED`, extended risk-limit config fields, optional `parquet`/`mt5` extras, portfolio `mark_prices`).
- PR #18: OMS, WP-10 realistic execution simulator, simulated broker adapter, hard-locked MT5 live-adapter skeleton, and `DefaultReconciler`. WP-10 report: `docs/engineering/streams/exec-simulation-report.md` (exploratory consistency check, not a validation claim).
- PR #17: production strategies, causal regime classifier, equal-weight selector plus zero-authority challengers, and equal-weight portfolio constructor.
- PR #16: independent risk authority, owner limits, rolling breakers, durable risk state, kill switch, and IPC.
- PR #15: production data feeds, bar store, fail-closed data-quality gate, broker profiles, and version-controlled read-only MT5 bridge.
- PR #14: monitoring, hash-chained ledger, anchoring, drift monitor, governance registry, operational CLI, and runbooks under `docs/runbooks/`.
- PR #13: `src/apex` production package foundation (ADR-0005), architecture-boundary tests, and CI coverage gate.
- PR #12: research-engine audit fixes (WP-02/07/08).
- PR #11: live safety controls, data-quality gating, MT5 hang detection, and off-box ledger anchoring (WP-03/WP-04).
- PR #10: governance and documentation truth-up after the independent audit, strategy registry lifecycle labels.
- PR #6: pre-registered 30/60/90-day shadow forecast bands for the P1–P3 candidates and the equal-weight portfolio (`research/live/forecasts/shadow_candidates_p1_p3_forecast.{json,md}`) and a generic forecast band generator (`research/live/scripts/build_shadow_forecasts.py`).
- PR #7: MT5 read-only market-data feed for the shadow engine (`apexlive.mt5_feed`), MT5 terminal and bridge supervisor, read-only MT5 client, Exness Pro broker profile built from live MT5 specs, live-versus-published spec comparison, and Exness MT5 history export (`research/brokers/`).
- PR #9: owner approval of the rolling drawdown breakers (5-day 4% and 20-day 6%) recorded in the project charter and the harness design notes.
- Engine 02 live shadow: registered the pre-registered P1-P3 candidates (NZDJPY H4 squeeze on Standard, XAUUSD H4 Donchian on Cent, BTCUSD H4 ROC and volatility-expansion on Cent, USDJPY M15 London DST-fixed opening-range breakout with the 20-day breaker on Cent, USDJPY M15 Asian opening-range breakout on Standard), the equal-weight `PORTFOLIO_EQW_M6` book at 0.5% slot risk with owner limits and the rolling 5d/20d breaker, and logging-only M3/M4 challengers. The live loop now enforces the rolling drawdown breaker exactly as `apexbt` does. Adds live/backtest parity tests, a 2025-latest replay parity report, an all-config monitor against the pre-registered bands, and weekend/holiday market-closure handling.
- Repository foundation: README, MIT license, contributing guide, security policy, code of conduct and changelog.
- Project charter, research governance and Git workflow documentation.
- Decision records ADR-0001 (use of architecture decision records) and ADR-0002 (Python tooling).
- Python project configuration with uv, Ruff, mypy and pytest, a minimal `apex` package and a smoke test.
- GitHub Actions CI running lint, format, type checks and tests.
- Pull request template and issue templates for bug reports and research proposals.
- Multi-agent research orchestration protocol (`docs/governance/research-orchestration.md`), including the additional owner rules.
- Gate 1 global strategy catalogue (77 entries across 9 families).
- Gate 2 specialist evaluation reports A-E.
- Gate 2 independent audit of the specialist reports.
- Integrated Gate 2 evidence and elimination report.
- Broker profile schema, example broker profiles and minimum-lot feasibility method.
- ADR-0003 on broker-agnostic broker profiles (Accepted; implementation merged and in use).
- Gate 3 free historical data pipeline and data quality report (market data itself is not stored in Git).
- Gate 3 `apexbt` backtesting and statistical validation harness, with a CI job that runs its checks.
- Gate 3 specialist backtest reports: A (trend and BTC Donchian breakout), B (FX and oil carry), C (mean reversion and round-number levels) and D (regime filters).
- Re-check of the Specialist A headline development results on the fixed harness.
- ADR-0004 on Engine 02 live shadow architecture (Accepted; implementation merged and in use).
- Optional rolling multi-day drawdown circuit breaker in the `apexbt` harness (defaults approved by the owner on 2026-12-25: 4% over 5 calendar days and 6% over 20 calendar days; halt new entries, optional flattening; off by default, on in `recommended_risk_config()`).
- Gate 3B instrument-discovery reports for FX majors, FX crosses, metals and energy, and the independent Gate 3B audit (`research/gate3b/`).
- Gate 3B BTCUSD instrument-discovery report (`research/gate3b/btc/`): Cent swing watchlist (H4 ROC-momentum and H4 volatility-expansion breakout as challengers; T09 Donchian stays the reference), Standard no trade.
- Gate 3B audit addendum for BTCUSD and the consolidated live shadow-test list across all instruments (`research/gate3b/Z-audit/audit_btc.md`).
- Gate 3C strategy selection and allocation comparison (`research/gate3c/selection/`): equal weight across surviving strategies matches or beats the adaptive selection methods tested.
- Engine 02 live shadow package (`research/live`, `apexlive`): Binance public closed-bar feed adapter, SQLite/Parquet bar store, strategy registry, causal shadow decision loop with exact `apexbt` parity, SHA-256 hash-chained decision ledger, pre-registered T09 BTC Cent 30/60/90-day forecast bands, monitor/alarms, supervisor runbook and CI checks.

### Changed

- README, charter, and this changelog now describe Wave 2 PRs #13–#20 and Wave 1 PRs #21–#24 on `develop`, remaining blockers, and the hard-locked live adapter. `main` is documented as foundation-only.
- Documentation truth-up after the 2026-12-25 independent audit: README status, charter status line, ADR-0003 and ADR-0004 statuses, the live shadow README description of the read-only MT5 connection, and topic-branch naming (`feat/`).
- Repository governance: branch protection on `main` and `develop` (pull requests required, CI checks required, no force pushes or deletions).

### Fixed

- Harness: timestamps are normalised to nanosecond UTC before engine indexing, so `datetime64[us, UTC]` frames are no longer read as 1970 dates.
- Harness: `run_walk_forward` supplies pre-window warmup bars, so strategies with long lookbacks can trade from the first bar of each fold.
- Harness: the buy-and-hold benchmark is unstopped (still sized from 1x ATR under the risk rules).
- Gate 3B research copies: the metals `GSRFilteredStrategy` no longer leaves the inner strategy's shadow state out of sync after blocked entries, and the FX majors session opening-range breakouts use daylight-saving-aware London and New York clocks (`research/gate3b/fixes/`).

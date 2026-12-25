# Changelog

All notable changes to Project APEX are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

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

- Documentation truth-up after the 2026-12-25 independent audit: README status, charter status line, ADR-0003 and ADR-0004 statuses, the live shadow README description of the read-only MT5 connection, and topic-branch naming (`feat/`).
- Repository governance: branch protection on `main` and `develop` (pull requests required, CI checks required, no force pushes or deletions).

### Fixed

- Harness: timestamps are normalised to nanosecond UTC before engine indexing, so `datetime64[us, UTC]` frames are no longer read as 1970 dates.
- Harness: `run_walk_forward` supplies pre-window warmup bars, so strategies with long lookbacks can trade from the first bar of each fold.
- Harness: the buy-and-hold benchmark is unstopped (still sized from 1x ATR under the risk rules).
- Gate 3B research copies: the metals `GSRFilteredStrategy` no longer leaves the inner strategy's shadow state out of sync after blocked entries, and the FX majors session opening-range breakouts use daylight-saving-aware London and New York clocks (`research/gate3b/fixes/`).

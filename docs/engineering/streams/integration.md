# Integration Stream Progress Notes

## Status
- [x] PR A: Wave 2 contract batch (`feat(core): wave 2 contract batch`) — implemented, tested (90.28% coverage)
- [ ] PR B: End-to-end APEX pipeline (`feat(integration): end-to-end APEX pipeline`) + dual-run parity + XAUUSD session schedule fix
- [ ] PR C: CI research/live drift-parity job, capabilities matrix, CHANGELOG, README, runbook, ADR-0006

## PR A Contract Changes
1. `apex.risk.KillSwitch`: added `release(reason)` and `resume_strategy(strategy_id, reason)`; added `FileKillSwitch.release`, IPC RPC handlers, `ShadowKillSwitchAdapter`, and routed CLI `kill-switch` / `suspend` / `resume` through `apex.risk.KillSwitch`.
2. `pyproject.toml` + `uv.lock`: added optional extras `parquet = ["pyarrow>=17"]` and `mt5 = ["rpyc>=6"]`, keeping core dependencies lean.
3. `apex.config.RiskLimitsConfig`: added `daily_reset_hour_utc`, `max_currency_risk_pct`, `max_correlated_risk_pct`, `max_margin_utilization_pct`, `max_effective_leverage`, `max_clock_skew_seconds`, `require_target_for_rr`; wired `IndependentRiskAuthority` via `ExtendedRiskLimits.from_config(limits)` with deprecation warning on direct `ExtendedRiskLimits` override.
4. `apex.brokers.SymbolSpec`: added optional `point_size` and `max_lot`, populated by `BrokerProfileLoader` and consumed by `apex.risk.sizing` and `apex.simulation.InstrumentSimSpec`.
5. `apex.domain.OrderStatus`: added `EXPIRED` and mapped `OmsLifecycleState.EXPIRED -> OrderStatus.EXPIRED`.
6. `apex.portfolio.PortfolioState`: added `mark_prices: Mapping[str, float]` and wired into `EqualWeightPortfolioConstructor.build_intents`.

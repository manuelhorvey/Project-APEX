# 11 Configuration Reference

Defaults below are the values in the code on `develop`. Both schemas reject unknown keys (`extra="forbid"`) and secret-like keys. Configuration is read at process start; changing a file requires restarting the process that uses it.

## Settings (`ApexSettings`, `apex check-config`)

Example: [examples/settings-shadow.yaml](examples/settings-shadow.yaml).

| Key | Type | Default | Allowed | Notes |
| --- | --- | --- | --- | --- |
| `schema_version` | string | `"1.0"` | `"1.0"` | Required to match |
| `environment` | string | `shadow` | `research`, `shadow`, `paper_sim`, `demo` | No `live` value |
| `broker_profile` | string | `exness-standard-cent` | profile id | See [04](04-broker-profiles.md) |
| `risk.*` | numbers | charter values | ceilings in [08](08-risk-controls.md) | Tighter allowed, looser rejected |
| `execution_safety.live_broker_enabled` | bool | `False` | — | Must stay `False` |
| `execution_safety.owner_authorization_ref` | string | `""` | — | Required only for live mode, which is refused |
| `execution_safety.require_read_only_broker_in_shadow` | bool | `True` | — | |
| `observability.log_level` | string | `INFO` | — | |
| `observability.json_logs` | bool | `True` | — | |
| `observability.service_name` | string | `apex` | — | |
| `calendar.snapshot_path` | string or null | shared default snapshot (`/workspace/apex-calendar/snapshot.json` on this host) | path | Override with `APEX_CALENDAR__SNAPSHOT_PATH` |
| `calendar.snapshot_format` | string | `auto` | `auto`, `json`, `csv` | |
| `calendar.csv_source_id`, `calendar.csv_refreshed_at` | string or null | `None` | — | Required for CSV snapshots; never invented |
| `calendar.stale_after_seconds` | float | 86400 (24 h) | > 0 | Override with `APEX_CALENDAR__STALE_AFTER_SECONDS` |
| `calendar.fail_safe_mode` | string | `TREAT_AS_ACTIVE` | `TREAT_AS_ACTIVE`, `RAISE` | |
| `trade_management_enabled` | bool | `False` | — | Never unlocks execution |
| `mt5_investor_password`, `mt5_trading_password` | secret | `None` | environment only | Forbidden in files |

Environment overrides use the prefix `APEX_` and `__` for nesting, for example `APEX_RISK__MAX_RISK_PER_TRADE_PCT`.

## Runtime (`RuntimeConfig`, `apex run-shadow`, `apex replay`)

Example: [examples/runtime-replay.yaml](examples/runtime-replay.yaml). `apex check-config` validates the settings schema, not runtime files; runtime files are validated when `run-shadow` or `replay` loads them.

| Key | Default | Notes |
| --- | --- | --- |
| `schema_version` | `"1.0"` | Required |
| `environment` | `shadow` | As above |
| `initial_equity_usd` | 500.0 | Must be > 0 |
| `broker_profile` | `exness-standard-cent` | |
| `broker_profiles_dir` | `None` | Default profile directory otherwise |
| `max_concurrent_positions` | 4 | 1 to 4 |
| `challengers_enabled` | `True` | Challengers log only; zero authority |
| `trade_management_enabled` | `False` | |
| `broker_mode` | `simulated` | `demo` requires all guarded demo checks ([05](05-operating-modes.md)) |
| `mt5_feed.protocol` | `rpyc` | `rpyc`: read-only RPyC on 127.0.0.1:18812; `json`: legacy TCP JSON bridge |
| `shadow_profile` | `None` | `eight_book_static_invvol_1pct` or `ten_book_erc_cent_500` |
| `monitoring.state_dir` | required | Output directory for ledgers, heartbeat and controls |
| `monitoring.anchor_dir` | `None` | |
| `monitoring.forecast_bands_path` | `None` | |
| `monitoring.heartbeat_filename` | `heartbeat.json` | |
| `risk.mode` | `in_process` | `in_process` or `ipc` |
| `risk.ipc_socket_path` | `None` | For `ipc` mode |
| `risk.limits` | charter defaults | See [08](08-risk-controls.md) |
| `risk.enforce_wall_clock` | `False` | |
| `risk.include_costs_in_risk_budget` | `True` | |
| `risk.max_decision_age_seconds` | 300 | > 0 and at most 3600 |
| `simulation.seed` | 42 | |
| `simulation.base_latency_ms` | 50 | |
| `simulation.enforce_market_hours` | `True` | |
| `demo_execution.foreign_positions` | `count_toward_limits` | `count_toward_limits` or `exclude_from_limits`. Demo mode only. See [08](08-risk-controls.md#manual-foreign-positions-and-breakeven-stops-exness-pro-demo) |
| `demo_execution.foreign_unprotected_action` | `halt` | `halt` or `warn`. Demo mode only; `warn` applies only with `foreign_positions: exclude_from_limits`. See [08](08-risk-controls.md#manual-foreign-positions-and-breakeven-stops-exness-pro-demo) |
| `simulation.price_basis` | `BID` | `BID`, `ASK`, `MID` |
| `simulation.spread_stress_mult` | 1.0 | |
| `simulation.reject_rate` | 0.0 | 0 to 1 |
| `portfolio_sizing.mode` | `equal_weight` | `inverse_volatility`, `risk_parity_erc` opt-in |
| `portfolio_sizing.base_risk_pct` | 0.005 | At most 0.01 |
| `regime.hysteresis_band` | 0.0 | |
| `regime.vol_contraction_half_size` | `False` | |
| `pretrade_hygiene.enabled` | `False` | Spread caps, rollover and NFP gates default off |
| `calendar.*` | as settings | Plus `enabled` (default `True`; `False` disables the calendar explicitly) and `high_pre_minutes`, `high_post_minutes`, `nfp_pre_minutes`, `nfp_post_minutes` (30 each). An omitted `snapshot_path` resolves to the shared default snapshot. |
| `books[]` | required, at least one | See below |

Each book: `book_id`, `strategy_id`, `symbol`, `timeframe` (required); `broker_profile` (default `exness-standard-cent`), `priority` (1), `slot_risk_pct` (0.005, at most 0.01), `data_source` (`historical`, `binance` or `mt5`), `data_path` (for historical; relative paths resolve against the working directory), `fx_symbol`, `fx_to_usd` (1.0).

Historical `data_path` files may be Parquet, CSV or JSONL bars.

## Calendar CLI overrides

`run-shadow` and `replay` accept `--calendar-snapshot`, `--calendar-format`, `--calendar-csv-source-id`, `--calendar-csv-refreshed-at`, `--calendar-stale-after-seconds` and `--calendar-fail-safe-mode`. Snapshot schema: [economic-calendar.md](../engineering/economic-calendar.md).

## Economic calendar commands

`apex calendar refresh` downloads the free public ForexFactory weekly export into the cached local snapshot, and `apex calendar status` reports snapshot health without network access. The refresh loop and troubleshooting are in the [calendar runbook](../runbooks/economic-calendar.md); the decision is [ADR-0011](../decisions/0011-public-economic-calendar.md).

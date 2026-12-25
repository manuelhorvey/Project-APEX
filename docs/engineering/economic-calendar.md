# Economic Calendar & Event-Risk Adapter

- **Package:** `src/apex/trade_management/calendar.py` (Layer 4, ADR-0007)
- **Existing hooks:** `EconomicCalendarProvider`, `EventRiskRule`, `NullCalendarProvider`, `StaticCalendarProvider`
- **Safety:** paper / simulated only; `ExecutionInterlock` remains hard-disabled

## 1. Purpose

This adapter supplies scheduled event-risk windows to trade management from
**caller-supplied** snapshots. It does not invent events or release times, does
not ship a live vendor calendar, and does not embed API keys.

`NullCalendarProvider` and `StaticCalendarProvider` are unchanged and remain the
deterministic providers for existing unit tests and replay.

## 2. Snapshot schema (`schema_version = 1.0.0`)

Canonical JSON object:

| Field | Required | Notes |
| --- | --- | --- |
| `schema_version` | yes | Must equal `1.0.0` |
| `source_id` | yes | Non-secret source label |
| `refreshed_at` | yes | Timezone-aware ISO-8601; stored as UTC |
| `events` | yes | List of event objects |

Each event requires `event_id`, `title`, `currency`, `impact`, and
`scheduled_at`. Optional fields: `country`, `category`, `actual`, `forecast`,
`previous`, `source_id`.

CSV snapshots use the same event columns. The caller must supply `refreshed_at`
and `source_id`; the adapter never fabricates a refresh timestamp.

Naive timestamps and numeric epoch values are rejected. Offset timestamps
(`Z` or `±HH:MM`) are normalised to UTC.

Production snapshots must come from an authorised feed or an archived file.
Test fixtures in this repository use synthetic `TEST_*` identifiers only.

## 3. Feeds

| Feed | Role |
| --- | --- |
| `JsonSnapshotFeed` | Local JSON file |
| `CsvSnapshotFeed` | Local CSV file plus caller-supplied refresh metadata |
| `InMemoryCalendarFeed` | Injected snapshot for tests / replay |
| `HttpCalendarFeed` | Optional HTTPS GET with injectable transport |
| `CompositeCalendarFeed` | Merge agreeing sources; fail closed on disagreement |

`HttpCalendarFeed` requires an `https://` URL supplied by the caller. An optional
API key is read from an environment variable at request time and is never
hard-coded, logged, or written into snapshots. Unit tests inject `http_get` and
do not call the network.

## 4. Instrument relevance

| Instrument | Relevant events |
| --- | --- |
| FX majors and crosses (`EURUSD`, `EURGBP`, …) | Events whose currency is the pair's base or quote |
| `XAUUSD` / `XAGUSD` | `USD` plus `XAU` / `XAG` |
| `WTI` / `USOIL`, `BRENT` / `UKOIL`, `NATGAS` / `XNGUSD` | USD high/medium events and energy categories (`EIA_*`, `OPEC`, inventories) |
| `BTCUSD` / `BTCUSDT` | USD macro events only: FOMC, CPI, NFP, rates, GDP, PCE, unemployment (category or title tokens) |

## 5. Event-risk policy

Default `EventRiskPolicy`:

| Parameter | Default | Meaning |
| --- | --- | --- |
| High-impact pre / post | 30 min / 30 min | Window around `scheduled_at` |
| Medium-impact pre / post | 15 min / 15 min | Window around `scheduled_at` |
| `include_medium` | `True` | Medium events participate |
| `include_low` | `False` | Low events ignored unless enabled |
| `stale_after` | 6 hours | Snapshot age versus evaluation `now` |
| Surprise relative threshold | 0.25 | `|actual-forecast| / max(|forecast|, ε)` after release |
| Surprise extension | 30 min | Added to the post window when a surprise is detected |
| Unknown impact | treated as HIGH | Fail closed on unclassified prints |
| Fail-safe mode | `TREAT_AS_ACTIVE` | See below |

Actual and forecast values are ignored until `scheduled_at <= now`, so surprise
handling stays causal. A custom `surprise_hook(event, now) -> bool` may replace
the default detector (for example to incorporate an abnormal-volatility flag
supplied by the caller).

`EconomicCalendarAdapter` implements `EconomicCalendarProvider.active_windows`,
so the existing `EventRiskRule` can consume it without changing Null/Static
behaviour.

## 6. Fail-safe behaviour

Event risk is treated as **unassessed** when any of the following is true:

- the feed is missing or has never loaded
- the snapshot is stale (`now - refreshed_at > stale_after`)
- the payload is malformed
- `refreshed_at` is after evaluation `now`
- composite sources disagree on impact, currency, or release time beyond
  `conflict_tolerance`

Documented safe policy (`FailSafeMode.TREAT_AS_ACTIVE`, default): return a
single HIGH window with `event_id=CALENDAR_FAILSAFE` covering `now`. The
existing `EventRiskRule` then tightens or closes rather than assuming a quiet
calendar.

`FailSafeMode.RAISE` raises `CalendarError` instead. Neither mode returns an
empty window list for an unassessed calendar.

A **fresh** snapshot with zero events is assessed: `active_windows` returns `()`.

## 7. Runtime and CLI configuration

The adapter is wired into `ApexSettings`, `RuntimeConfig`, `ApexPipeline`, and
the `apex` CLI. Wiring never unlocks live execution: `ExecutionInterlock`
remains hard-locked and `LIVE_BROKER` is still refused. `trade_management_enabled`
defaults to `False` on both `ApexSettings` and `RuntimeConfig`. Calendar windows
affect trade management only when trade management is explicitly enabled.

`NullCalendarProvider` and `StaticCalendarProvider` remain the deterministic
providers for unit tests and injected replay.

### 7.1 Unconfigured versus configured sources

| State | Runtime behaviour |
| --- | --- |
| No `snapshot_path` | No calendar source. `ApexPipeline` uses `NullCalendarProvider`. `active_windows` returns `()`. The runtime does not invent events and does not emit `CALENDAR_FAILSAFE`. |
| `snapshot_path` set to a fresh JSON/CSV snapshot | `EconomicCalendarAdapter` loads caller-supplied events only. |
| Snapshot missing, stale, malformed, or otherwise unassessed | Fail-closed policy from `fail_safe_mode` (default `TREAT_AS_ACTIVE` → HIGH window `event_id=CALENDAR_FAILSAFE`). `RAISE` raises `CalendarError`; the pipeline fail-closes rather than assuming a quiet calendar. |

CSV snapshots still require caller-supplied `csv_source_id` and
`csv_refreshed_at`. The runtime never fabricates those values.

HTTP calendar URLs and API keys are not runtime/CLI options. Secrets stay in
the environment or vault and are forbidden in config files.

### 7.2 `ApexSettings` / environment

Nested settings object `calendar` (environment prefix `APEX_`, nested delimiter `__`):

| Field | Default | Environment variable | Meaning |
| --- | --- | --- | --- |
| `calendar.snapshot_path` | `null` | `APEX_CALENDAR__SNAPSHOT_PATH` | Local JSON or CSV snapshot path |
| `calendar.snapshot_format` | `auto` | `APEX_CALENDAR__SNAPSHOT_FORMAT` | `auto`, `json`, or `csv` |
| `calendar.csv_source_id` | `null` | `APEX_CALENDAR__CSV_SOURCE_ID` | Required for CSV snapshots |
| `calendar.csv_refreshed_at` | `null` | `APEX_CALENDAR__CSV_REFRESHED_AT` | Required timezone-aware ISO-8601 CSV refresh time |
| `calendar.stale_after_seconds` | `21600` | `APEX_CALENDAR__STALE_AFTER_SECONDS` | Snapshot age limit (6 hours) |
| `calendar.fail_safe_mode` | `TREAT_AS_ACTIVE` | `APEX_CALENDAR__FAIL_SAFE_MODE` | `TREAT_AS_ACTIVE` or `RAISE` |

Example YAML fragment for `apex check-config`:

```yaml
schema_version: "1.0"
calendar:
  snapshot_path: /var/apex/calendar/snapshot.json
  snapshot_format: json
  stale_after_seconds: 21600
  fail_safe_mode: TREAT_AS_ACTIVE
```

### 7.3 `RuntimeConfig` YAML/JSON

`apex run-shadow` and `apex replay` load `RuntimeConfig`. The same fields live
under the top-level `calendar` mapping:

```yaml
schema_version: "1.0"
trade_management_enabled: false
calendar:
  snapshot_path: /var/apex/calendar/snapshot.json
  snapshot_format: auto
  stale_after_seconds: 21600
  fail_safe_mode: TREAT_AS_ACTIVE
monitoring:
  state_dir: /var/apex/shadow
books:
  - book_id: BOOK_EURUSD_H4
    strategy_id: STRAT_EURUSD_H4
    symbol: EURUSD
    timeframe: H4
```

CSV example:

```yaml
calendar:
  snapshot_path: /var/apex/calendar/snapshot.csv
  snapshot_format: csv
  csv_source_id: operator-archive
  csv_refreshed_at: "2026-06-15T10:00:00+00:00"
  fail_safe_mode: TREAT_AS_ACTIVE
```

### 7.4 CLI flags

`apex run-shadow` and `apex replay` accept optional overrides. Flags replace
the corresponding `RuntimeConfig.calendar` values only when supplied:

| Flag | Meaning |
| --- | --- |
| `--calendar-snapshot PATH` | Local JSON or CSV snapshot path |
| `--calendar-format {auto,json,csv}` | Snapshot format |
| `--calendar-csv-source-id ID` | CSV `source_id` |
| `--calendar-csv-refreshed-at TS` | CSV timezone-aware refresh timestamp |
| `--calendar-stale-after-seconds N` | Staleness threshold in seconds |
| `--calendar-fail-safe-mode {TREAT_AS_ACTIVE,RAISE}` | Unassessed-calendar policy |

```bash
apex run-shadow --config runtime.yaml --once \
  --calendar-snapshot /var/apex/calendar/snapshot.json \
  --calendar-stale-after-seconds 21600 \
  --calendar-fail-safe-mode TREAT_AS_ACTIVE
```

Omitting calendar flags leaves the config file unchanged. Omitting both the
config mapping and the flags leaves the calendar source unconfigured.

## 8. Out of scope

- Live execution
- Bundled third-party calendar credentials or fabricated future calendars
- Runtime HTTP calendar fetching
- Empirical claims that event-risk rules improve returns

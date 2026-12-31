# Economic Calendar & Event-Risk Adapter

- **Package:** `src/apex/trade_management/calendar.py` (Layer 4, ADR-0007)
- **Existing hooks:** `EconomicCalendarProvider`, `EventRiskRule`, `NullCalendarProvider`, `StaticCalendarProvider`
- **Safety:** paper / simulated only; `ExecutionInterlock` remains hard-disabled

## 1. Purpose

This adapter supplies scheduled event-risk windows to the runtime and scalping
entry gates, and to trade management when enabled. `apex calendar refresh`
writes a local snapshot from the free public ForexFactory weekly export
(section 9). Runtime consumers only read local files. APEX does not invent
events or release times and does not embed API keys. See
[ADR-0011](../decisions/0011-public-economic-calendar.md) and the
[calendar runbook](../runbooks/economic-calendar.md).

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
| `BTCUSD` / `BTCUSDT`, `ETHUSD` / `ETHUSDT` | All high-impact and unknown-impact USD events, plus other USD macro events: FOMC, CPI, NFP, rates, GDP, PCE, unemployment |
| `US30`, `US500`, `USTEC`, `NAS100`, `SPX500` | `USD` |
| `DE30` / `DE40` / `GER40`, `STOXX50` | `EUR`, `USD` |
| `UK100` | `GBP`, `USD` |
| `JP225` | `JPY`, `USD` |
| `AU200` | `AUD`, `USD` |
| Any instrument | Events with currency `ALL` |

The calendar also recognises common broker suffixes (`m`, `c`, `z`, `.pro`,
`.raw`, `.a`, `_SB`), `XAUUSD247`, `XTIUSD` and `XBRUSD`.

## 5. Event-risk policy

Default `EventRiskPolicy`:

| Parameter | Default | Meaning |
| --- | --- | --- |
| High-impact pre / post | 30 min / 30 min | Window around `scheduled_at`. The runtime always treats US headline non-farm payrolls as high impact and applies at least `nfp_pre_minutes` / `nfp_post_minutes` (default 30 / 30) |
| Medium-impact pre / post | 15 min / 15 min | Window around `scheduled_at` |
| `include_medium` | `True` | Medium events participate |
| `include_low` | `False` | Low events ignored unless enabled |
| `stale_after` | 6 hours for a directly constructed `EventRiskPolicy`; 24 hours for runtime and default scalping | Snapshot age versus evaluation `now` |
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
| No `snapshot_path` in `RuntimeConfig` | `RuntimeConfig` selects the shared default snapshot (section 9). |
| `calendar.enabled: false` | Calendar explicitly disabled, intended for historical testing only. `ApexPipeline` uses `NullCalendarProvider`. The scalping agent rejects entries when its calendar is disabled and a calendar is required (the default). |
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
| `calendar.snapshot_path` | shared default (section 9) | `APEX_CALENDAR__SNAPSHOT_PATH` | Local JSON or CSV snapshot path |
| `calendar.enabled` | `true` | Runtime YAML only | Set `false` to disable the runtime calendar for historical testing |
| `calendar.snapshot_format` | `auto` | `APEX_CALENDAR__SNAPSHOT_FORMAT` | `auto`, `json`, or `csv` |
| `calendar.csv_source_id` | `null` | `APEX_CALENDAR__CSV_SOURCE_ID` | Required for CSV snapshots |
| `calendar.csv_refreshed_at` | `null` | `APEX_CALENDAR__CSV_REFRESHED_AT` | Required timezone-aware ISO-8601 CSV refresh time |
| `calendar.stale_after_seconds` | `86400` | `APEX_CALENDAR__STALE_AFTER_SECONDS` | Snapshot age limit (24 hours) |
| `calendar.fail_safe_mode` | `TREAT_AS_ACTIVE` | `APEX_CALENDAR__FAIL_SAFE_MODE` | `TREAT_AS_ACTIVE` or `RAISE` |

Example YAML fragment for `apex check-config`:

```yaml
schema_version: "1.0"
calendar:
  snapshot_path: /var/apex/calendar/snapshot.json
  snapshot_format: json
  stale_after_seconds: 86400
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
  stale_after_seconds: 86400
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
  --calendar-stale-after-seconds 86400 \
  --calendar-fail-safe-mode TREAT_AS_ACTIVE
```

Omitting calendar flags leaves the config file unchanged. Omitting both the
config mapping and the flags uses the shared default snapshot.


Additional runtime options under `calendar`: `high_pre_minutes`,
`high_post_minutes`, `nfp_pre_minutes` and `nfp_post_minutes`, each defaulting to
30. `calendar.implicit_default` is set automatically when `RuntimeConfig`
selects the default path; operators should not set it.

The runtime entry gate blocks new entries on high-impact events, unknown-impact
events, US non-farm payrolls and unassessed calendars. The default scalping
agent also receives medium-impact windows and rejects any active window.
Closing or reducing orders remain allowed by the runtime gate.

On live cycles (market-data staleness checks enabled, or
`risk.enforce_wall_clock` enabled), the runtime entry gate evaluates the
calendar at the later of the bar timestamp and the current wall-clock time,
because market bars carry their opening timestamp. Historical cycles use the bar
timestamp. Optional trade management still evaluates its own cycle at the bar
timestamp.

`apex replay` disables only the implicit default calendar when no archived
calendar is supplied, preserving deterministic historical replays. Supply
`--calendar-snapshot` to `apex replay` to evaluate an archived calendar.

## 8. Out of scope

- Unlocking live execution
- Committing or redistributing downloaded third-party calendar data
- Actual release values: the public export provides schedules, forecasts and previous values only
- Empirical claims that event-risk rules improve returns

## 9. Default public calendar feed

### Source and terms

`src/apex/trade_management/calendar_refresh.py` reuses
`HttpCalendarFeed.fetch_payload()` to download
`https://nfs.faireconomy.media/ff_calendar_thisweek.json`. This is ForexFactory's
public Weekly Export; it needs no API key. On 2026-12-31 the current-week JSON
returned HTTP 200 from the APEX box, while the `ff_calendar_nextweek.json` URL
returned HTTP 404. The BLS iCalendar feed returned HTTP 403, so it is not used.

The export is published by Fair Economy under the
[ForexFactory terms](https://www.forexfactory.com/notices). Keep downloaded data
local, do not commit or redistribute it, and review those terms before any
commercial or redistributed use. The provider enforces download rate limits with
HTTP 429. The feed has no service-level guarantee.

### Normalisation

- Timestamps must contain a UTC offset and are converted to UTC.
- `High`, `Medium` and `Low` map to `HIGH`, `MEDIUM` and `LOW`. Unknown values
  remain `UNKNOWN`, which the adapter treats as high impact. `Holiday` maps to
  `LOW` with category `HOLIDAY`; the original label is kept in `source_impact`.
- US headline non-farm payrolls are always mapped to `HIGH`.
- Each event lists `affected_symbols`, and the snapshot contains
  `currency_symbols`. Runtime checks recompute relevance with the same mapping.
- `coverage_start` and `coverage_end` describe the exported week, Sunday to
  Sunday, using US Eastern time. The snapshot becomes stale before the end of
  that week by the largest enabled pre-event window (30 minutes by default).
- `content_sha256` is the SHA-256 of the canonical JSON snapshot without that
  field. Readers reject a mismatch, and a ForexFactory snapshot must contain
  the hash and coverage. The hash detects accidental corruption; it is not a
  cryptographic signature.
- An empty export, malformed event, or export from a different week is rejected,
  leaving the previous snapshot unchanged.

Legacy caller-supplied JSON and CSV snapshots without these added fields remain
supported.

### Default location and priority

The shared default path is:

1. `APEX_CALENDAR__SNAPSHOT_PATH`, if set;
2. otherwise `/workspace/apex-calendar/snapshot.json`, if `/workspace` is a directory;
3. otherwise `$XDG_STATE_HOME/apex/calendar/snapshot.json`, or
   `$HOME/.local/state/apex/calendar/snapshot.json` when `XDG_STATE_HOME` is unset.

An explicit `calendar.snapshot_path` in runtime YAML overrides this default, and
`--calendar-snapshot` overrides runtime YAML. The same shared default is used by
`ApexSettings`, `ExecutionIntelligenceAgent()` and the calendar CLI.

`APEX_CALENDAR__STALE_AFTER_SECONDS` changes the default maximum age from
86400 seconds (24 hours). An explicit `calendar.stale_after_seconds` in runtime
configuration takes precedence.

### Caching and rate limits

| Behaviour | Value |
| --- | --- |
| Normal download interval | 4 hours |
| Minimum time between download attempts, including failures | 1 hour; no bypass flag |
| Calendar week rollover | The loop refreshes after the minimum interval has elapsed |
| Cached refresh | Does not change `refreshed_at` |
| Failed download | Keeps previous data and its original age |

Files beside the snapshot:

- `snapshot.json.cache.json`: last download and last attempt, used to enforce limits;
- `snapshot.json.lock`: prevents concurrent refreshes.

Snapshots are written atomically. Use one shared snapshot path for all processes;
a custom output path has its own cache and rate-limit state.

### CLI and scalping

```bash
apex calendar refresh
apex calendar status
apex calendar status --symbol XAUUSD --all-impacts
```

`apex calendar refresh --output PATH --refresh-seconds 14400` selects another
output path or a longer cache interval. `apex calendar status` exits with 1 when
the snapshot is missing, stale or invalid, and never uses the network.

```python
from apex.scalping import ExecutionIntelligenceAgent
from apex.runtime.config import CalendarRuntimeConfig

agent = ExecutionIntelligenceAgent()  # shared default snapshot
custom = ExecutionIntelligenceAgent(
    calendar_config=CalendarRuntimeConfig(
        snapshot_path="/var/apex/calendar/snapshot.json",
        stale_after_seconds=43200,
    )
)
```

Passing `calendar_provider=None` explicitly preserves the unconfigured veto used
by tests. Passing `calendar_provider` with an injected provider remains supported.

Tests use the synthetic fixture `tests/fixtures/calendar_forexfactory.json` and
never contact the source. `tests/conftest.py` isolates every test from the host's
default snapshot.

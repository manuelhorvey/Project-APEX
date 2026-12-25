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

## 7. Out of scope

- Wiring the adapter into `apex.runtime` or CLI (owned by other streams)
- Live execution
- Bundled third-party calendar credentials or fabricated future calendars
- Empirical claims that event-risk rules improve returns

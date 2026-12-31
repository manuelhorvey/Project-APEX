# Stream 1: Data & Brokers (`apex.data`, `apex.brokers`)

- **Branch:** `feat/apex-data`
- **Owner scope:** `src/apex/data/**`, `src/apex/brokers/**`, `tests/**/test_data*.py`, `tests/**/test_brokers*.py`, `docs/engineering/streams/data.md`
- **Layer 2 boundary:** Neither `apex.data` nor `apex.brokers` imports the other (verified by `tests/unit/test_architecture_boundaries.py`). `MT5MarketDataFeed` consumes a structural `MT5BridgeClientProtocol`.

## Implemented Components

### `apex.data`
- `timeframes.py`: Canonical `TIMEFRAME_SPECS` (M15, H1, H4, D1), `parse_timeframe`, `normalize_timestamp_ns` (mixed s/ms/us/ns/ISO/datetime -> UTC int ns), `ns_to_utc_datetime`.
- `sessions.py`: `SessionSchedule`, `is_expected_closure_gap`, `is_market_closed_for_staleness` (FX/metals weekend + Dec 25/Jan 1 holiday rule requiring a recent pre-holiday bar, matching WP-04 audit fix). Expected broker closures that reopen outside those holiday dates are listed in broker_holiday_calendar.json.
- `quality.py`: `FailClosedDataQualityGate` implementing `DataQualityGate` with blocking `DQ_*` reason codes (`DQ_EMPTY_BARS`, `DQ_FEED_UNHEALTHY`, `DQ_BAD_OHLC`, `DQ_CLOCK_SKEW`, `DQ_GAP_OPEN_MARKET`, `DQ_STALE_FEED`), `validate_bars`, `assert_data_healthy`, structured logging and metrics.
- `store.py`: `SqliteBarStore` implementing `BarStore` with idempotent nanosecond-UTC upserts, range queries, gap inspection, JSONL export, and optional Parquet export (when `pyarrow` is installed).
- `historical.py`: `HistoricalBarLoader` implementing `MarketDataFeed` (ports `apexbt.data`: manifest layouts, ns-UTC normalization, strict OHLCV & monotonic ordering validation, Parquet/CSV/JSONL support).
- `binance.py`: `BinancePublicFeed` implementing `MarketDataFeed` (ports `apexlive.feed`: HTTPS-only public REST, endpoint failover, bounded retries, closed-bar filtering, clock-skew measurement).
- `mt5_feed.py`: `MT5MarketDataFeed` implementing `MarketDataFeed` (ports `apexlive.mt5_feed`: wall-clock UTC offset conversion, closed-bar filtering, spread points->price conversion, reconnect retries, clock-skew measurement).

### `apex.brokers`
- `symbols.py`: `ProfileSymbolMapper` implementing `SymbolMapper` (canonical<->broker incl. `WTI<->USOIL`, `BRENT<->UKOIL`, `NATGAS<->XNGUSD`, account suffixes `m`/`c`/none, fail-closed unknown symbol rejection).
- `profiles.py`: `JsonBrokerProfileLoader` implementing `BrokerProfileLoader` with Pydantic v2 validation for `exness-standard`, `exness-standard-cent`, `exness-pro`, and `icmarkets-standard`, `ResearchOverrides`, `ExtendedSymbolSpec`, and `LoadedBrokerProfile`.
- `sizing.py`: `resolve_ccy_to_usd`, `usd_to_account_ccy`, `account_ccy_to_usd`, `value_per_price_unit_per_lot_usd`, `round_volume_down`, `validate_lot_size`, `commission_round_trip_usd` (fail-closed parity with `apexbt.broker`).
- `mt5_bridge/`: Version-controlled migration of `/workspace/mt5/bridge/win/apex_bridge_server.py`:
  - `whitelist.py`: Strict 24-method `READ_ONLY_RPC_METHODS` whitelist and `BLOCKED_METHOD_PREFIXES` (`order_send`, `order_check`, `market_book`), raising `ReadOnlyViolationError(BrokerError, PermissionError)`.
  - `protocol.py`: Length-prefixed JSON wire framing (`encode_frame`/`decode_frame`/`read_frame`/`write_frame`), `TcpBridgeTransport`, optional `RpycBridgeTransport`.
  - `server.py`: `ReadOnlyMT5BridgeDispatcher`, `MT5BridgeTcpServer`, and Wine-side `create_wine_rpyc_service`. Reads `APEX_MT5_INVESTOR_PASSWORD` exclusively from env and never logs it.
  - `client.py`: `MT5ReadOnlyClient` implementing `MT5BridgeContract` with client-side refusal of trading calls, bounded reconnects/timeouts, and `check_bridge_health` active probe.

## Needs Contract Change (for Director batching)
- Optional dependency `pyarrow>=17.0` in `pyproject.toml` (e.g. `[project.optional-dependencies] parquet = ["pyarrow>=17.0"]`) for native Parquet read/write in `HistoricalBarLoader` and `SqliteBarStore.export_parquet`. Current implementation imports `pyarrow` dynamically with a clear `DataQualityError` fallback and supports JSONL/CSV/SQLite out of the box.
- Optional dependency `rpyc>=6.0` for `RpycBridgeTransport` when connecting directly from Linux to the live Wine RPyC bridge server.

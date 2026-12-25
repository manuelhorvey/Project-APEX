"""Market data feeds, bar store, and fail-closed data-quality gate."""

from __future__ import annotations

from apex.data.binance import (
    DEFAULT_BINANCE_ENDPOINTS,
    DEFAULT_BINANCE_SYMBOL_MAP,
    BinancePublicFeed,
)
from apex.data.historical import (
    HistoricalBarLoader,
    ManifestEntry,
    default_data_root,
    load_manifest,
    resolve_dataset_path,
    validate_ohlc_sequence,
)
from apex.data.interfaces import (
    BarStore,
    DataQualityGate,
    DataQualityReport,
    MarketDataFeed,
)
from apex.data.mt5_feed import (
    DEFAULT_MT5_SYMBOL_MAP,
    MT5BridgeClientProtocol,
    MT5MarketDataFeed,
    server_wall_to_utc,
)
from apex.data.quality import (
    DQ_BAD_OHLC,
    DQ_CLOCK_SKEW,
    DQ_DUPLICATE_TIMESTAMPS,
    DQ_EMPTY_BARS,
    DQ_FEED_UNHEALTHY,
    DQ_GAP_OPEN_MARKET,
    DQ_STALE_FEED,
    BarGap,
    BarValidationResult,
    FailClosedDataQualityGate,
    assert_data_healthy,
    is_bar_ohlc_valid,
    validate_bars,
)
from apex.data.sessions import (
    CRYPTO_24_7_SYMBOLS,
    DEFAULT_FX_METALS_SCHEDULE,
    EXNESS_METALS_SCHEDULE,
    SessionSchedule,
    is_bar_in_session,
    is_expected_closure_gap,
    is_market_closed_for_staleness,
    resolve_broker_session_schedule,
)
from apex.data.store import SqliteBarStore
from apex.data.timeframes import (
    NS_PER_SECOND,
    TIMEFRAME_SPECS,
    TimeframeSpec,
    get_timeframe_spec,
    normalize_timestamp_ns,
    ns_to_utc_datetime,
    parse_timeframe,
)

__all__ = [
    "CRYPTO_24_7_SYMBOLS",
    "DEFAULT_BINANCE_ENDPOINTS",
    "DEFAULT_BINANCE_SYMBOL_MAP",
    "DEFAULT_FX_METALS_SCHEDULE",
    "DEFAULT_MT5_SYMBOL_MAP",
    "DQ_BAD_OHLC",
    "DQ_CLOCK_SKEW",
    "DQ_DUPLICATE_TIMESTAMPS",
    "DQ_EMPTY_BARS",
    "DQ_FEED_UNHEALTHY",
    "DQ_GAP_OPEN_MARKET",
    "DQ_STALE_FEED",
    "EXNESS_METALS_SCHEDULE",
    "NS_PER_SECOND",
    "TIMEFRAME_SPECS",
    "BarGap",
    "BarStore",
    "BarValidationResult",
    "BinancePublicFeed",
    "DataQualityGate",
    "DataQualityReport",
    "FailClosedDataQualityGate",
    "HistoricalBarLoader",
    "MT5BridgeClientProtocol",
    "MT5MarketDataFeed",
    "ManifestEntry",
    "MarketDataFeed",
    "SessionSchedule",
    "SqliteBarStore",
    "TimeframeSpec",
    "assert_data_healthy",
    "default_data_root",
    "get_timeframe_spec",
    "is_bar_in_session",
    "is_bar_ohlc_valid",
    "is_expected_closure_gap",
    "is_market_closed_for_staleness",
    "load_manifest",
    "normalize_timestamp_ns",
    "ns_to_utc_datetime",
    "parse_timeframe",
    "resolve_broker_session_schedule",
    "resolve_dataset_path",
    "server_wall_to_utc",
    "validate_bars",
    "validate_ohlc_sequence",
]

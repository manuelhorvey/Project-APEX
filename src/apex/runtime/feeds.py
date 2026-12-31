"""Config-driven market-data feed selection for the shadow runtime.

Each book's `data_source` selects where its bars come from:

- `historical`: local files at `data_path` (offline, staleness checks skipped).
- `mt5`: the read-only RPyC MT5 bridge (default `127.0.0.1:18812`).
  Set `mt5_feed.protocol: json` only for the legacy TCP JSON bridge.
- `binance`: Binance public REST market data.

Only read-only market data is used. Nothing here can send orders.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from apex.brokers.mt5_bridge import MT5ReadOnlyClient
from apex.brokers.mt5_bridge.rpyc_client import MT5RpycReadOnlyClient
from apex.data import BinancePublicFeed, MarketDataFeed, MT5MarketDataFeed
from apex.runtime.config import RuntimeConfig

__all__ = [
    "DEFAULT_MT5_BRIDGE_HOST",
    "DEFAULT_MT5_BRIDGE_PORT",
    "FeedConfigurationError",
    "build_configured_feeds",
    "live_feed_symbols",
]

DEFAULT_MT5_BRIDGE_HOST = "127.0.0.1"
DEFAULT_MT5_BRIDGE_PORT = 18812


class FeedConfigurationError(ValueError):
    """Raised when book data sources conflict for the same symbol."""


def _symbol_sources(config: RuntimeConfig) -> dict[str, str]:
    sources: dict[str, str] = {}
    for book in config.books:
        symbols = [book.symbol.upper()]
        if book.fx_symbol:
            symbols.append(book.fx_symbol.upper())
        for sym in symbols:
            previous = sources.get(sym)
            if previous is not None and previous != book.data_source:
                msg = (
                    f"Symbol {sym} is configured with conflicting data sources "
                    f"{previous!r} and {book.data_source!r}"
                )
                raise FeedConfigurationError(msg)
            sources[sym] = book.data_source
    return sources


def live_feed_symbols(config: RuntimeConfig) -> frozenset[str]:
    """Return symbols whose configured data source is a live read-only feed."""
    return frozenset(
        sym for sym, src in _symbol_sources(config).items() if src != "historical"
    )


def build_configured_feeds(
    config: RuntimeConfig,
    *,
    mt5_client_factory: Callable[[], Any] | None = None,
    binance_http_get: Callable[[str, float], object] | None = None,
    mt5_bridge_host: str = DEFAULT_MT5_BRIDGE_HOST,
    mt5_bridge_port: int = DEFAULT_MT5_BRIDGE_PORT,
    mt5_server_utc_offset_hours: float = 0.0,
) -> dict[str, MarketDataFeed]:
    """Build read-only live feeds for symbols whose data_source is live.

    Historical symbols are omitted; the shadow loop loads them from files.
    Factories are injectable so tests use fakes and never contact the bridge.
    """
    sources = _symbol_sources(config)
    built: dict[str, MarketDataFeed] = {}
    mt5_feed: MT5MarketDataFeed | None = None
    binance_feed: BinancePublicFeed | None = None
    for sym, src in sources.items():
        if src == "mt5":
            if mt5_feed is None:
                factory: Callable[[], Any]
                feed_retries = 3
                if mt5_client_factory is not None:
                    factory = mt5_client_factory
                elif config.mt5_feed.protocol == "json":
                    factory = lambda: MT5ReadOnlyClient(  # noqa: E731
                        host=mt5_bridge_host, port=mt5_bridge_port
                    )
                else:
                    factory = lambda: MT5RpycReadOnlyClient(  # noqa: E731
                        host=mt5_bridge_host, port=mt5_bridge_port
                    )
                    # The RPyC client already retries gently; avoid multiplying retries.
                    feed_retries = 1
                mt5_feed = MT5MarketDataFeed(
                    factory,
                    server_utc_offset_hours=mt5_server_utc_offset_hours,
                    max_retries=feed_retries,
                )
            built[sym] = mt5_feed
        elif src == "binance":
            if binance_feed is None:
                binance_feed = BinancePublicFeed(http_get=binance_http_get)
            built[sym] = binance_feed
    return built

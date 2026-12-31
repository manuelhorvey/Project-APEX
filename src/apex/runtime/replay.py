"""Historical replay and live shadow loop runners built on `ApexPipeline`."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any

from apex.data import HistoricalBarLoader, MarketDataFeed, MT5MarketDataFeed
from apex.data.timeframes import get_timeframe_spec
from apex.domain import Bar, Timeframe
from apex.execution import Mt5WriteBridgeClient
from apex.runtime.config import BookRuntimeConfig, RuntimeConfig
from apex.runtime.feeds import build_configured_feeds
from apex.runtime.pipeline import ApexPipeline, CycleReport

_LOGGER = logging.getLogger("apex.runtime.replay")

#: Default number of most recent closed bars fetched per book by the live loops.
DEFAULT_LOOKBACK_BARS = 300

#: Per-strategy minimum lookback (closed bars) needed to rebuild strategy state
#: from the fetched window. Derived from the 90-day diagnostic (2026-09-25 to
#: 2026-12-25): replaying a fresh strategy over the window reproduced the
#: full-history signals of every book at these sizes, while 300 bars left
#: T09_BTC_H1_CENT (needs > 385 bars for its 384-bar channel) and
#: P2_BTCUSD_ROC_H4_CENT (needs >= 602 bars for its 100-day trend SMA) with no
#: signals, and left P3_BTCUSD_VOLEXP_H4_CENT with 58 mismatching bars at 300.
STRATEGY_LOOKBACK_BARS: Mapping[str, int] = MappingProxyType(
    {
        "T09_BTC_H1_CENT": 1500,
        "P2_BTCUSD_ROC_H4_CENT": 1500,
        "P3_BTCUSD_VOLEXP_H4_CENT": 1000,
    }
)


def book_lookback_bars(strategy_id: str, base_lookback_bars: int) -> int:
    """Return the lookback for one book: at least its strategy minimum."""
    return max(int(base_lookback_bars), STRATEGY_LOOKBACK_BARS.get(strategy_id, 0))


__all__ = [
    "DEFAULT_LOOKBACK_BARS",
    "STRATEGY_LOOKBACK_BARS",
    "ReplaySummary",
    "book_lookback_bars",
    "run_demo_loop",
    "run_replay",
    "run_shadow_loop",
]


@dataclass(frozen=True, slots=True)
class ReplaySummary:
    """Aggregate summary of an offline `apex replay` run."""

    start: datetime
    end: datetime
    cycles_run: int
    total_signals: int
    total_intents: int
    total_orders: int
    total_fills: int
    dq_blocks: int
    risk_rejections: int
    halted_cycles: int
    initial_equity_usd: float
    final_equity_usd: float
    reconciliation_failures: int


def _fx_data_path(primary: Path, fx_symbol: str, timeframe: str) -> Path | None:
    """Return a sibling dataset path for ``fx_symbol`` when one exists."""
    suffix = primary.suffix
    tf = timeframe.upper()
    candidates = (
        primary.parent / f"{fx_symbol}_{tf}{suffix}",
        primary.parent / fx_symbol / f"{fx_symbol}_{tf}{suffix}",
        primary.parent.parent / fx_symbol / f"{fx_symbol}_{tf}{suffix}",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _load_book_bars(config: RuntimeConfig) -> dict[str, list[Bar]]:
    loader = HistoricalBarLoader()
    result: dict[str, list[Bar]] = {}
    for book in config.books:
        symbols = [book.symbol.upper()]
        if book.fx_symbol:
            symbols.append(book.fx_symbol.upper())
        for sym in symbols:
            if sym in result:
                continue
            if book.data_path is None:
                continue
            primary = Path(book.data_path)
            path = (
                primary
                if sym == book.symbol.upper()
                else _fx_data_path(primary, sym, book.timeframe.value)
            )
            if path is None:
                continue
            bars = loader.load_file(path, symbol=sym, timeframe=book.timeframe)
            result[sym] = list(bars)
    return result


def run_replay(
    config: RuntimeConfig,
    *,
    start: datetime,
    end: datetime,
    bars_by_symbol: Mapping[str, Sequence[Bar]] | None = None,
    pipeline: ApexPipeline | None = None,
    warmup_bars: int = 250,
) -> ReplaySummary:
    """Replay historical bars chronologically through ApexPipeline."""
    start_u = start.astimezone(UTC)
    end_u = end.astimezone(UTC)
    series: Mapping[str, Sequence[Bar]] = (
        bars_by_symbol if bars_by_symbol is not None else _load_book_bars(config)
    )
    replay_config = config
    if config.calendar.implicit_default:
        # Historical replay has no archived weekly calendar. Preserve its
        # deterministic behaviour unless the caller supplies an archived one.
        replay_config = config.model_copy(
            update={
                "calendar": config.calendar.model_copy(
                    update={
                        "enabled": False,
                        "snapshot_path": None,
                        "implicit_default": False,
                    }
                )
            }
        )
    pipe = pipeline if pipeline is not None else ApexPipeline(replay_config)

    # Collect sorted unique evaluation timestamps inside [start, end]
    eval_timestamps: list[datetime] = sorted(
        {
            b.timestamp.astimezone(UTC)
            for bars in series.values()
            for b in bars
            if start_u <= b.timestamp.astimezone(UTC) <= end_u
        }
    )

    # Pre-index cumulative pointers per symbol for O(N) causal slicing
    cursors: dict[str, int] = dict.fromkeys(series, 0)
    cycles = 0
    total_signals = 0
    total_intents = 0
    total_orders = 0
    total_fills = 0
    dq_blocks = 0
    risk_rejections = 0
    halted_cycles = 0
    recon_failures = 0

    for ts in eval_timestamps:
        window_by_symbol: dict[str, Sequence[Bar]] = {}
        for sym, bars in series.items():
            idx = cursors[sym]
            while idx < len(bars) and bars[idx].timestamp.astimezone(UTC) <= ts:
                idx += 1
            cursors[sym] = idx
            if idx > 0:
                lo = max(0, idx - warmup_bars)
                window_by_symbol[sym] = bars[lo:idx]

        report = pipe.step(
            window_by_symbol,
            as_of=ts,
            skip_staleness_check=True,
        )
        cycles += 1
        total_signals += len(report.signals_emitted)
        total_intents += len(report.intents_proposed)
        total_orders += len(report.orders_submitted)
        total_fills += len(report.fills)
        dq_blocks += sum(1 for ok in report.dq_passed_by_symbol.values() if not ok)
        risk_rejections += sum(1 for d in report.risk_decisions if not d.is_approved)
        if report.halted:
            halted_cycles += 1
        if not report.reconciliation_ok:
            recon_failures += 1

    return ReplaySummary(
        start=start_u,
        end=end_u,
        cycles_run=cycles,
        total_signals=total_signals,
        total_intents=total_intents,
        total_orders=total_orders,
        total_fills=total_fills,
        dq_blocks=dq_blocks,
        risk_rejections=risk_rejections,
        halted_cycles=halted_cycles,
        initial_equity_usd=config.initial_equity_usd,
        final_equity_usd=pipe.equity_usd,
        reconciliation_failures=recon_failures,
    )


def run_shadow_loop(
    config: RuntimeConfig,
    *,
    feeds: Mapping[str, MarketDataFeed] | None = None,
    pipeline: ApexPipeline | None = None,
    max_cycles: int | None = 1,
    poll_interval_s: float = 0.0,
    lookback_bars: int = DEFAULT_LOOKBACK_BARS,
    mt5_client_factory: Callable[[], Any] | None = None,
    binance_http_get: Callable[[str, float], object] | None = None,
    mt5_server_utc_offset_hours: float = 0.0,
    rebuild_strategy_state: bool = False,
    per_book_lookback: bool = False,
) -> list[CycleReport]:
    """Run one or more shadow cycles.

    When `feeds` is None, each book's `data_source` selects the feed:
    `historical` reads local files, while `mt5` and `binance` use the
    read-only MT5 bridge and Binance public market data. Staleness checks are
    skipped only when every symbol is historical. Explicit `feeds` override
    the configuration.
    """
    pipe = (
        pipeline
        if pipeline is not None
        else ApexPipeline(config, rebuild_strategy_state=rebuild_strategy_state)
    )
    injected = feeds is not None

    # Books can share a (symbol, timeframe) series (for example the BTCUSD H4
    # books), so fetch the longest window any of them needs.
    series_lookback: dict[tuple[str, Timeframe], int] = {}
    if per_book_lookback:
        for cfg_book in config.books:
            want = book_lookback_bars(cfg_book.strategy_id, lookback_bars)
            for cfg_sym in (
                cfg_book.symbol.upper(),
                (cfg_book.fx_symbol or "").upper(),
            ):
                if not cfg_sym:
                    continue
                key = (cfg_sym, cfg_book.timeframe)
                series_lookback[key] = max(series_lookback.get(key, 0), want)

    def _lookback(book: BookRuntimeConfig, sym: str | None = None) -> int:
        if not per_book_lookback:
            return lookback_bars
        key = ((sym or book.symbol).upper(), book.timeframe)
        return series_lookback.get(
            key, book_lookback_bars(book.strategy_id, lookback_bars)
        )

    def _series_lookback(sym: str, tf: Timeframe) -> int:
        """Lookback for one (symbol, timeframe) series fetched by the rpyc path."""
        if not per_book_lookback:
            return lookback_bars
        return series_lookback.get((sym.upper(), tf), lookback_bars)

    if feeds is None:
        feeds = build_configured_feeds(
            config,
            mt5_client_factory=mt5_client_factory,
            binance_http_get=binance_http_get,
            mt5_server_utc_offset_hours=mt5_server_utc_offset_hours,
        )
    historical_cache = {} if injected else _load_book_bars(config)
    live_mode = injected or bool(feeds)
    reports: list[CycleReport] = []
    cycle = 0
    while max_cycles is None or cycle < max_cycles:
        bars_by_symbol: dict[str, Sequence[Bar]] = {}
        cache: dict[tuple[str, Timeframe], Sequence[Bar]] = {}
        for book in config.books:
            needed = [book.symbol.upper()]
            if book.fx_symbol:
                needed.append(book.fx_symbol.upper())
            for sym in needed:
                if sym in bars_by_symbol:
                    continue
                if feeds is not None and sym in feeds:
                    try:
                        bars_by_symbol[sym] = feeds[sym].fetch_bars(
                            sym, book.timeframe, _lookback(book, sym)
                        )
                    except Exception as exc:  # fail closed: DQ blocks empty data
                        _LOGGER.warning(
                            "Live feed fetch failed for %s; treating as missing: %s",
                            sym,
                            exc,
                        )
                        bars_by_symbol[sym] = ()
                    cache[(sym, book.timeframe)] = bars_by_symbol[sym]
                elif sym in historical_cache:
                    bars_by_symbol[sym] = historical_cache[sym][-_lookback(book, sym) :]
                elif sym == book.symbol.upper():
                    bars_by_symbol[sym] = ()
        rpyc_symbols = [
            sym
            for sym, feed in (feeds or {}).items()
            if isinstance(feed, MT5MarketDataFeed) and feed.supports_market_snapshot
        ]
        if rpyc_symbols and feeds is not None:
            requested: list[tuple[str, Timeframe]] = []
            for book in config.books:
                for sym in (book.symbol.upper(), (book.fx_symbol or "").upper()):
                    if sym in rpyc_symbols:
                        requested.append((sym, book.timeframe))
            for sym, tf in requested:
                if (sym, tf) not in cache:
                    try:
                        cache[(sym, tf)] = feeds[sym].fetch_bars(
                            sym, tf, _series_lookback(sym, tf)
                        )
                    except Exception as exc:
                        _LOGGER.warning(
                            "Live feed fetch failed for %s %s; treating as missing: %s",
                            sym,
                            tf.value,
                            exc,
                        )
                        cache[(sym, tf)] = ()
            bars_by_book = {
                book.book_id: cache[(book.symbol.upper(), book.timeframe)]
                for book in config.books
                if book.symbol.upper() in rpyc_symbols
            }
            # Use the shortest available timeframe for marks and FX conversion.
            for sym in rpyc_symbols:
                available = sorted(
                    (
                        get_timeframe_spec(tf).duration_seconds,
                        tf.value,
                    )
                    for (s, tf), data in cache.items()
                    if s == sym and data
                )
                if available:
                    bars_by_symbol[sym] = cache[(sym, Timeframe(available[0][1]))]
            snapshots: dict[str, Any] = {}
            groups: dict[int, tuple[MT5MarketDataFeed, list[str]]] = {}
            for sym in rpyc_symbols:
                selected_feed = feeds[sym]
                if isinstance(selected_feed, MT5MarketDataFeed):
                    groups.setdefault(id(selected_feed), (selected_feed, []))[1].append(
                        sym
                    )
            for mt5_feed, symbols in groups.values():
                snap = mt5_feed.fetch_market_snapshot(symbols)
                if not snapshots:
                    snapshots = snap
                else:
                    snapshots["ticks"].update(snap["ticks"])
                    snapshots["errors"].extend(snap["errors"])
            reports.append(
                pipe.step(
                    bars_by_symbol,
                    as_of=datetime.now(UTC),
                    skip_staleness_check=False,
                    bars_by_book=bars_by_book,
                    market_snapshot=snapshots,
                    dq_tail_bars=lookback_bars if per_book_lookback else None,
                )
            )
        else:
            reports.append(
                pipe.step(
                    bars_by_symbol,
                    skip_staleness_check=not live_mode,
                    dq_tail_bars=lookback_bars if per_book_lookback else None,
                )
            )
        cycle += 1
        if (max_cycles is None or cycle < max_cycles) and poll_interval_s > 0.0:
            time.sleep(poll_interval_s)
    return reports


def run_demo_loop(
    config: RuntimeConfig,
    *,
    feeds: Mapping[str, MarketDataFeed] | None = None,
    pipeline: ApexPipeline | None = None,
    max_cycles: int | None = 1,
    poll_interval_s: float = 0.0,
    lookback_bars: int = DEFAULT_LOOKBACK_BARS,
    mt5_client_factory: Callable[[], Any] | None = None,
    binance_http_get: Callable[[str, float], object] | None = None,
    mt5_server_utc_offset_hours: float = 0.0,
    demo_bridge: Mt5WriteBridgeClient | None = None,
    demo_env_getter: Callable[[str], str | None] | None = None,
) -> list[CycleReport]:
    """Run the guarded MT5 DEMO execution loop (requires broker_mode == 'demo')."""
    if config.broker_mode != "demo":
        msg = (
            "run_demo_loop requires config.broker_mode == 'demo'; "
            f"got {config.broker_mode!r}."
        )
        raise ValueError(msg)
    pipe = (
        pipeline
        if pipeline is not None
        else ApexPipeline(
            config,
            demo_bridge=demo_bridge,
            demo_env_getter=demo_env_getter,
            rebuild_strategy_state=True,
        )
    )
    # The demo supervisor runs ``apex run-demo --once`` every poll, so each
    # cycle starts with fresh strategy instances. Rebuild strategy state from
    # a per-book window long enough for each strategy.
    return run_shadow_loop(
        config,
        feeds=feeds,
        pipeline=pipe,
        max_cycles=max_cycles,
        poll_interval_s=poll_interval_s,
        lookback_bars=lookback_bars,
        mt5_client_factory=mt5_client_factory,
        binance_http_get=binance_http_get,
        mt5_server_utc_offset_hours=mt5_server_utc_offset_hours,
        rebuild_strategy_state=True,
        per_book_lookback=True,
    )

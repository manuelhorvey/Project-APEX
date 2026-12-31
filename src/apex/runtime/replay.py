"""Historical replay and live shadow loop runners built on `ApexPipeline`."""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from apex.data import HistoricalBarLoader, MarketDataFeed
from apex.domain import Bar
from apex.runtime.config import RuntimeConfig
from apex.runtime.pipeline import ApexPipeline, CycleReport

__all__ = [
    "ReplaySummary",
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
    lookback_bars: int = 300,
) -> list[CycleReport]:
    """Run one or more shadow cycles using configured feeds (or historical fallback)."""
    pipe = pipeline if pipeline is not None else ApexPipeline(config)
    historical_cache = _load_book_bars(config) if feeds is None else {}
    reports: list[CycleReport] = []
    cycle = 0
    while max_cycles is None or cycle < max_cycles:
        bars_by_symbol: dict[str, Sequence[Bar]] = {}
        for book in config.books:
            needed = [book.symbol.upper()]
            if book.fx_symbol:
                needed.append(book.fx_symbol.upper())
            for sym in needed:
                if sym in bars_by_symbol:
                    continue
                if feeds is not None and sym in feeds:
                    bars_by_symbol[sym] = feeds[sym].fetch_bars(
                        sym, book.timeframe, lookback_bars
                    )
                elif sym in historical_cache:
                    bars_by_symbol[sym] = historical_cache[sym][-lookback_bars:]
                elif sym == book.symbol.upper():
                    bars_by_symbol[sym] = ()
        reports.append(
            pipe.step(
                bars_by_symbol,
                skip_staleness_check=(feeds is None),
            )
        )
        cycle += 1
        if (max_cycles is None or cycle < max_cycles) and poll_interval_s > 0.0:
            time.sleep(poll_interval_s)
    return reports

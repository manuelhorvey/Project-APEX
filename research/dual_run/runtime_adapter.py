"""Replay one dual-run book through ``apex.runtime.ApexPipeline`` in shadow mode."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from apex.config import Environment, ExecutionSafetyConfig
from apex.domain import Bar, Fill, Position, Signal, Timeframe
from apex.runtime import (
    ApexPipeline,
    BookRuntimeConfig,
    CalendarRuntimeConfig,
    CycleReport,
    MonitoringRuntimeConfig,
    RuntimeConfig,
    build_fx_rates_from_bars,
)
from apex.strategies.interfaces import StrategyContext
from dual_run.ledger_fastpath import enable_for_pipeline
from dual_run.safety import assert_simulated_only
from dual_run.types import (
    ENGINE_RUNTIME,
    BarCycle,
    CanonicalBar,
    DualRunBook,
    EngineTrace,
    FillSnapshot,
    PositionSnapshot,
    SignalSnapshot,
)

_TRADE_COUNT_SOURCE = "closed_position_events"


def canonical_to_bar(bar: CanonicalBar) -> Bar:
    """Convert a dual-run ``CanonicalBar`` into an ``apex.domain.Bar``."""
    return Bar(
        symbol=bar.symbol,
        timeframe=Timeframe(bar.timeframe),
        timestamp=bar.timestamp.astimezone(UTC),
        open=bar.open,
        high=bar.high,
        low=bar.low,
        close=bar.close,
        volume=bar.volume,
        spread=bar.spread,
    )


def _signal_snapshot(signal: Signal, strategy_id: str) -> SignalSnapshot:
    return SignalSnapshot(
        timestamp=signal.timestamp.astimezone(UTC),
        strategy_id=signal.strategy_id or strategy_id,
        symbol=signal.symbol,
        direction=signal.direction,
        strength=signal.strength,
        stop_distance=signal.stop_distance,
        target_distance=signal.target_distance,
        tag=signal.tag,
    )


def _fill_snapshot(fill: Fill) -> FillSnapshot:
    return FillSnapshot(
        timestamp=fill.filled_at.astimezone(UTC),
        symbol=fill.symbol,
        side=fill.side.value,
        lots=fill.lots,
        price=fill.fill_price,
        commission_usd=fill.commission_usd,
        kind="fill",
    )


def _position_snapshot(position: Position, timestamp: datetime) -> PositionSnapshot:
    return PositionSnapshot(
        timestamp=timestamp,
        symbol=position.symbol,
        side=position.side.value,
        lots=position.lots,
        entry_price=position.entry_price,
        stop_price=position.stop_price,
    )


def _risk_events(report: CycleReport) -> tuple[str, ...]:
    events: list[str] = []
    for decision in report.risk_decisions:
        if decision.is_approved:
            continue
        reasons = ",".join(decision.reasons) if decision.reasons else ""
        events.append(f"{decision.verdict.value}:{decision.intent_id}:{reasons}")
    if not report.reconciliation_ok:
        events.append("reconciliation_mismatch")
    for symbol, passed in report.dq_passed_by_symbol.items():
        if not passed:
            reasons = ",".join(report.dq_reasons_by_symbol.get(symbol, ()))
            events.append(f"dq_block:{symbol}:{reasons}")
    return tuple(events)


def _eval_timestamps(
    primary: Sequence[CanonicalBar],
    *,
    start: datetime,
    end: datetime,
) -> list[datetime]:
    start_u = start.astimezone(UTC)
    end_u = end.astimezone(UTC)
    return [
        bar.timestamp.astimezone(UTC)
        for bar in primary
        if start_u <= bar.timestamp.astimezone(UTC) <= end_u
    ]


def _causal_window(
    bars: Sequence[Bar],
    *,
    as_of: datetime,
    warmup_bars: int,
    cursor: int,
) -> tuple[Sequence[Bar], int]:
    idx = cursor
    as_of_u = as_of.astimezone(UTC)
    while idx < len(bars) and bars[idx].timestamp.astimezone(UTC) <= as_of_u:
        idx += 1
    if idx <= 0:
        return (), idx
    lo = max(0, idx - warmup_bars)
    return bars[lo:idx], idx


def _seed_strategy_warmup(
    pipeline: ApexPipeline,
    book: DualRunBook,
    primary: Sequence[Bar],
    *,
    start: datetime,
    warmup_bars: int,
) -> int:
    """Advance the book strategy's internal state over warmup bars before start.

    Several shadow strategies (for example the T09 Donchian ensemble) keep
    causal channel state across calls. apexlive feeds every warmup bar through
    warmup_bar, which calls generate_signals without trading. Without the same
    seeding the runtime strategy starts from a zero state at the first
    evaluation bar. This calls the strategy's own generate_signal on the same
    causal windows the replay uses, and never calls pipeline.step, so no
    orders, positions or ledger records result. Returns the number of warmup
    bars processed.
    """
    strategy = pipeline._registry.get(book.strategy_id)
    start_u = start.astimezone(UTC)
    cursor = 0
    seeded = 0
    for bar in primary:
        ts = bar.timestamp.astimezone(UTC)
        if ts >= start_u:
            break
        window, cursor = _causal_window(
            primary,
            as_of=ts,
            warmup_bars=warmup_bars,
            cursor=cursor,
        )
        strategy.generate_signal(
            StrategyContext(
                symbol=book.symbol,
                timeframe=Timeframe(book.timeframe),
                bars=window,
                regime_label="UNKNOWN",
            )
        )
        seeded += 1
    return seeded


def replay_runtime_book(
    book: DualRunBook,
    bars_by_symbol: Mapping[str, Sequence[CanonicalBar]],
    *,
    start: datetime,
    end: datetime,
    state_dir: str | Path,
    initial_equity_usd: float,
    warmup_bars: int | None = None,
) -> EngineTrace:
    """Replay identical canonical bars through ``ApexPipeline`` (simulated only).

    ``trade_count`` is the number of closed-position events observed by
    differencing ``pipeline.oms.list_positions()`` after each cycle. Runtime
    stop/target exits do not emit ``Fill`` records, so fill counts alone would
    under-count completed trades. This source is recorded in metadata as
    ``trade_count_source``.
    """
    assert_simulated_only()
    primary = bars_by_symbol.get(book.symbol)
    if not primary:
        msg = f"Runtime replay missing primary bars for {book.book_id} {book.symbol}"
        raise ValueError(msg)

    warmup = book.warmup_bars if warmup_bars is None else warmup_bars
    state_path = Path(state_dir)
    if state_path.exists() and any(state_path.iterdir()):
        msg = f"Runtime state_dir must be empty for an isolated replay: {state_path}"
        raise ValueError(msg)
    state_path.mkdir(parents=True, exist_ok=True)

    fx_symbol = book.aux_symbols[0] if book.aux_symbols else None
    config = RuntimeConfig(
        environment=Environment.SHADOW,
        initial_equity_usd=initial_equity_usd,
        broker_profile=book.broker_profile,
        trade_management_enabled=False,
        execution_safety=ExecutionSafetyConfig(),
        calendar=CalendarRuntimeConfig(enabled=False),
        monitoring=MonitoringRuntimeConfig(state_dir=str(state_path)),
        books=(
            BookRuntimeConfig(
                book_id=book.book_id,
                strategy_id=book.strategy_id,
                symbol=book.symbol,
                timeframe=Timeframe(book.timeframe),
                broker_profile=book.broker_profile,
                slot_risk_pct=book.slot_risk_pct,
                fx_symbol=fx_symbol,
            ),
        ),
    )
    pipeline = ApexPipeline(config)
    enable_for_pipeline(pipeline)

    domain_bars: dict[str, tuple[Bar, ...]] = {
        symbol: tuple(canonical_to_bar(bar) for bar in series)
        for symbol, series in bars_by_symbol.items()
    }
    eval_timestamps = _eval_timestamps(primary, start=start, end=end)
    if not eval_timestamps:
        msg = (
            f"No runtime evaluation bars for {book.book_id} in "
            f"[{start.isoformat()}, {end.isoformat()}]"
        )
        raise ValueError(msg)

    # Seed stateful strategy state over the warmup bars before start without
    # trading, matching apexlive warmup_bar (signals only, no orders).
    warmup_seeded = _seed_strategy_warmup(
        pipeline,
        book,
        domain_bars[book.symbol],
        start=start,
        warmup_bars=warmup,
    )

    cursors: dict[str, int] = dict.fromkeys(domain_bars, 0)
    cycles: list[BarCycle] = []
    halt_events: list[str] = []
    fill_count = 0
    closed_trades = 0
    previously_halted = False
    open_ids: set[str] = {pos.position_id for pos in pipeline.oms.list_positions()}

    for ts in eval_timestamps:
        window_by_symbol: dict[str, Sequence[Bar]] = {}
        for symbol, bars in domain_bars.items():
            window, cursors[symbol] = _causal_window(
                bars,
                as_of=ts,
                warmup_bars=warmup,
                cursor=cursors[symbol],
            )
            if window:
                window_by_symbol[symbol] = window

        fx_rates = build_fx_rates_from_bars(
            window_by_symbol,
            as_of=ts,
            books=config.books,
        )
        report = pipeline.step(
            window_by_symbol,
            as_of=ts,
            fx_rates=fx_rates,
            skip_staleness_check=True,
        )
        positions = tuple(pipeline.oms.list_positions())
        current_ids = {pos.position_id for pos in positions}
        closed_now = open_ids - current_ids
        closed_trades += len(closed_now)
        open_ids = current_ids

        fills = tuple(_fill_snapshot(fill) for fill in report.fills)
        fill_count += len(fills)
        signals = tuple(
            _signal_snapshot(signal, book.strategy_id)
            for signal in report.signals_emitted
        )
        pos_snaps = tuple(_position_snapshot(pos, ts) for pos in positions)
        if report.halted and not previously_halted:
            halt_events.append(f"{ts.isoformat()}:halted")
        previously_halted = report.halted
        cycles.append(
            BarCycle(
                timestamp=ts,
                signals=signals,
                positions=pos_snaps,
                fills=fills,
                equity_usd=float(report.equity_usd),
                halted=bool(report.halted),
                risk_events=_risk_events(report),
                open_position_count=len(pos_snaps),
            )
        )

    for ledger in (pipeline._portfolio_ledger, *pipeline._book_ledgers.values()):
        if not ledger.verify_chain():
            msg = (
                f"Ledger chain {ledger.path.name} failed verification after replay "
                f"for {book.book_id}"
            )
            raise RuntimeError(msg)
    final_equity = float(pipeline.equity_usd)
    return EngineTrace(
        engine_id=ENGINE_RUNTIME,
        book_id=book.book_id,
        symbol=book.symbol,
        timeframe=book.timeframe,
        initial_equity_usd=float(initial_equity_usd),
        final_equity_usd=final_equity,
        trade_count=closed_trades,
        fill_count=fill_count,
        halt_events=tuple(halt_events),
        cycles=tuple(cycles),
        metadata={
            "trade_count_source": _TRADE_COUNT_SOURCE,
            "environment": Environment.SHADOW.value,
            "trade_management_enabled": False,
            "calendar_enabled": False,
            "strategy_warmup_seeded_bars": warmup_seeded,
            "skip_staleness_check": True,
            "broker_profile": book.broker_profile,
            "warmup_bars": warmup,
            "cycles": len(cycles),
            "state_dir": str(state_path),
        },
    )

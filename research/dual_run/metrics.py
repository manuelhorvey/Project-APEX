"""Parity metrics for apex.runtime versus apexlive and apexbt traces."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from dual_run.serialize import timestamp_to_iso, to_jsonable
from dual_run.types import (
    EQUITY_ABS_TOL,
    PNL_ABS_TOL,
    BarCycle,
    EngineTrace,
)

__all__ = [
    "COMPARISON_RUNTIME_VS_APEXBT",
    "COMPARISON_RUNTIME_VS_APEXLIVE",
    "FLOAT_DECIMALS",
    "aggregate_parity",
    "compare_book_traces",
]

COMPARISON_RUNTIME_VS_APEXLIVE = "runtime_vs_apexlive"
COMPARISON_RUNTIME_VS_APEXBT = "runtime_vs_apexbt"
FLOAT_DECIMALS = 10

_PAIR_KEYS = (
    COMPARISON_RUNTIME_VS_APEXLIVE,
    COMPARISON_RUNTIME_VS_APEXBT,
)


def compare_book_traces(
    runtime: EngineTrace,
    apexbt: EngineTrace,
    apexlive: EngineTrace,
) -> dict[str, Any]:
    """Compare one book's runtime trace against apexlive and apexbt.

    Cycles are aligned by UTC ISO timestamp. A bar present on only one side is
    counted as divergence. apexlive is the primary live reference; apexbt is the
    backtest reference.
    """
    live_pair = _compare_pair(runtime, apexlive, COMPARISON_RUNTIME_VS_APEXLIVE)
    bt_pair = _compare_pair(runtime, apexbt, COMPARISON_RUNTIME_VS_APEXBT)
    diverged = bool(live_pair["diverged"] or bt_pair["diverged"])
    return {
        "book_id": runtime.book_id,
        "symbol": runtime.symbol,
        "timeframe": runtime.timeframe,
        COMPARISON_RUNTIME_VS_APEXLIVE: live_pair,
        COMPARISON_RUNTIME_VS_APEXBT: bt_pair,
        "diverged": diverged,
        "status": "divergence" if diverged else "parity",
    }


def aggregate_parity(book_results: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate per-book comparison dicts into a harness-level parity payload.

    Accepts either ``compare_book_traces`` outputs or runner wrappers that nest
    those outputs under ``comparison`` and may include raw ``EngineTrace``
    objects. Traces are converted to JSON-ready dicts in the returned payload.
    """
    metrics_books = [_metrics_record(item) for item in book_results]
    serializable_books = [_serializable_book(item) for item in book_results]
    comparisons: dict[str, Any] = {}
    any_divergence = False
    for pair_key in _PAIR_KEYS:
        pair_summary = _aggregate_pair(metrics_books, pair_key)
        comparisons[pair_key] = pair_summary
        any_divergence = any_divergence or bool(pair_summary["any_divergence"])

    if not metrics_books:
        any_divergence = True

    live_summary = comparisons[COMPARISON_RUNTIME_VS_APEXLIVE]
    bt_summary = comparisons[COMPARISON_RUNTIME_VS_APEXBT]
    live_mean = live_summary["mean_signal_alignment_rate"]
    bt_mean = bt_summary["mean_signal_alignment_rate"]
    mean_alignment = _round_float((float(live_mean) + float(bt_mean)) / 2.0)

    max_equity = max(
        float(live_summary["max_equity_divergence"]),
        float(bt_summary["max_equity_divergence"]),
    )
    total_fill_delta = int(live_summary["total_fill_count_delta"]) + int(
        bt_summary["total_fill_count_delta"]
    )
    total_trade_delta = int(live_summary["total_trade_count_delta"]) + int(
        bt_summary["total_trade_count_delta"]
    )

    status = "divergence" if any_divergence else "parity"
    return {
        "books_compared": len(metrics_books),
        "book_ids": [str(item.get("book_id", "")) for item in metrics_books],
        "status": status,
        "any_divergence": any_divergence,
        "comparisons": comparisons,
        "aggregate": {
            "mean_signal_alignment_rate": mean_alignment,
            "mean_signal_alignment_rate_runtime_vs_apexlive": live_mean,
            "mean_signal_alignment_rate_runtime_vs_apexbt": bt_mean,
            "max_equity_divergence": _round_float(max_equity),
            "total_fill_count_delta": total_fill_delta,
            "total_trade_count_delta": total_trade_delta,
            "any_divergence": any_divergence,
        },
        "per_instrument": _per_instrument(metrics_books),
        "books": serializable_books,
        "tolerances": {
            "equity_abs_tol": EQUITY_ABS_TOL,
            "pnl_abs_tol": PNL_ABS_TOL,
        },
    }


def _compare_pair(
    runtime: EngineTrace,
    reference: EngineTrace,
    comparison: str,
) -> dict[str, Any]:
    runtime_index = _index_cycles(runtime.cycles)
    reference_index = _index_cycles(reference.cycles)
    runtime_keys = set(runtime_index)
    reference_keys = set(reference_index)
    aligned_keys = sorted(runtime_keys & reference_keys)
    union_keys = sorted(runtime_keys | reference_keys)

    bars_runtime = len(runtime.cycles)
    bars_reference = len(reference.cycles)
    bars_aligned = len(aligned_keys)

    signal_mismatch_count = 0
    position_count_mismatch_bars = 0
    equity_diffs: list[float] = []
    drift_bars = 0
    first_divergence: str | None = None

    for key in union_keys:
        runtime_cycle = runtime_index.get(key)
        reference_cycle = reference_index.get(key)
        signal_mismatch = False
        equity_diverged = False
        position_mismatch = False
        halt_mismatch = False
        risk_mismatch = False

        if runtime_cycle is None or reference_cycle is None:
            position_count_mismatch_bars += 1
        else:
            runtime_dirs = _signal_direction_set(runtime_cycle)
            reference_dirs = _signal_direction_set(reference_cycle)
            signal_mismatch = runtime_dirs != reference_dirs
            if signal_mismatch:
                signal_mismatch_count += 1

            equity_diff = runtime_cycle.equity_usd - reference_cycle.equity_usd
            abs_diff = abs(equity_diff)
            equity_diffs.append(equity_diff)
            if abs_diff > EQUITY_ABS_TOL:
                drift_bars += 1
                equity_diverged = True

            runtime_positions = _position_count(runtime_cycle)
            reference_positions = _position_count(reference_cycle)
            position_mismatch = runtime_positions != reference_positions
            if position_mismatch:
                position_count_mismatch_bars += 1

            halt_mismatch = runtime_cycle.halted != reference_cycle.halted
            risk_mismatch = runtime_cycle.risk_events != reference_cycle.risk_events

        bar_diverged = (
            runtime_cycle is None
            or reference_cycle is None
            or signal_mismatch
            or equity_diverged
            or position_mismatch
            or halt_mismatch
            or risk_mismatch
        )
        if bar_diverged and first_divergence is None:
            first_divergence = key

    runtime_signal_count = _signal_count(runtime.cycles)
    reference_signal_count = _signal_count(reference.cycles)
    runtime_fill_count = int(runtime.fill_count)
    reference_fill_count = int(reference.fill_count)
    runtime_trade_count = int(runtime.trade_count)
    reference_trade_count = int(reference.trade_count)
    fill_count_delta = runtime_fill_count - reference_fill_count
    trade_count_delta = runtime_trade_count - reference_trade_count

    abs_equity = [abs(diff) for diff in equity_diffs]
    if abs_equity:
        equity_max_abs_divergence = max(abs_equity)
        mean_abs_equity_drift = math.fsum(abs_equity) / len(abs_equity)
        equity_rmse = math.sqrt(
            math.fsum(diff * diff for diff in equity_diffs) / len(equity_diffs)
        )
        max_abs_equity_drift = equity_max_abs_divergence
        equity_drift_rate = drift_bars / len(abs_equity)
    else:
        equity_max_abs_divergence = 0.0
        mean_abs_equity_drift = 0.0
        equity_rmse = 0.0
        max_abs_equity_drift = 0.0
        equity_drift_rate = 0.0

    final_equity_delta = runtime.final_equity_usd - reference.final_equity_usd
    final_pnl_runtime = runtime.final_equity_usd - runtime.initial_equity_usd
    final_pnl_reference = reference.final_equity_usd - reference.initial_equity_usd
    final_pnl_delta = final_pnl_runtime - final_pnl_reference

    halt_events_runtime = _halt_event_count(runtime)
    halt_events_reference = _halt_event_count(reference)
    risk_event_count_runtime = _risk_event_count(runtime.cycles)
    risk_event_count_reference = _risk_event_count(reference.cycles)

    if bars_aligned:
        signal_alignment_rate = (bars_aligned - signal_mismatch_count) / bars_aligned
        signal_disagreement_rate = signal_mismatch_count / bars_aligned
    elif not union_keys:
        signal_alignment_rate = 1.0
        signal_disagreement_rate = 0.0
    else:
        signal_alignment_rate = 0.0
        signal_disagreement_rate = 1.0

    count_diverged = (
        fill_count_delta != 0
        or trade_count_delta != 0
        or halt_events_runtime != halt_events_reference
        or risk_event_count_runtime != risk_event_count_reference
        or runtime.halt_events != reference.halt_events
    )
    scalar_diverged = (
        abs(final_equity_delta) > EQUITY_ABS_TOL
        or abs(final_pnl_delta) > PNL_ABS_TOL
        or equity_max_abs_divergence > EQUITY_ABS_TOL
    )
    alignment_diverged = (
        bars_runtime != bars_reference
        or bars_aligned != bars_runtime
        or bars_aligned != bars_reference
        or signal_mismatch_count > 0
        or position_count_mismatch_bars > 0
    )
    diverged = bool(
        first_divergence is not None
        or count_diverged
        or scalar_diverged
        or alignment_diverged
    )
    if diverged and first_divergence is None and union_keys:
        first_divergence = union_keys[0]

    return {
        "comparison": comparison,
        "runtime_engine": runtime.engine_id,
        "reference_engine": reference.engine_id,
        "bars_runtime": bars_runtime,
        "bars_reference": bars_reference,
        "bars_aligned": bars_aligned,
        "signal_alignment_rate": _round_float(signal_alignment_rate),
        "signal_mismatch_count": signal_mismatch_count,
        "runtime_signal_count": runtime_signal_count,
        "reference_signal_count": reference_signal_count,
        "runtime_fill_count": runtime_fill_count,
        "reference_fill_count": reference_fill_count,
        "fill_count_delta": fill_count_delta,
        "runtime_trade_count": runtime_trade_count,
        "reference_trade_count": reference_trade_count,
        "trade_count_delta": trade_count_delta,
        "equity_max_abs_divergence": _round_float(equity_max_abs_divergence),
        "equity_rmse": _round_float(equity_rmse),
        "final_equity_delta": _round_float(final_equity_delta),
        "final_pnl_runtime": _round_float(final_pnl_runtime),
        "final_pnl_reference": _round_float(final_pnl_reference),
        "final_pnl_delta": _round_float(final_pnl_delta),
        "position_count_mismatch_bars": position_count_mismatch_bars,
        "halt_events_runtime": halt_events_runtime,
        "halt_events_reference": halt_events_reference,
        "risk_event_count_runtime": risk_event_count_runtime,
        "risk_event_count_reference": risk_event_count_reference,
        "first_divergence_timestamp": first_divergence,
        "drift_metrics": {
            "mean_abs_equity_drift": _round_float(mean_abs_equity_drift),
            "max_abs_equity_drift": _round_float(max_abs_equity_drift),
            "equity_drift_rate": _round_float(equity_drift_rate),
            "signal_disagreement_rate": _round_float(signal_disagreement_rate),
        },
        "diverged": diverged,
    }


def _aggregate_pair(
    books: Sequence[Mapping[str, Any]],
    pair_key: str,
) -> dict[str, Any]:
    alignment_rates: list[float] = []
    max_equity = 0.0
    total_fill_delta = 0
    total_trade_delta = 0
    total_signal_mismatch = 0
    diverged_books: list[str] = []
    for book in books:
        pair = book.get(pair_key)
        if not isinstance(pair, Mapping):
            diverged_books.append(str(book.get("book_id", "")))
            continue
        alignment_rates.append(float(pair.get("signal_alignment_rate", 0.0)))
        max_equity = max(max_equity, float(pair.get("equity_max_abs_divergence", 0.0)))
        total_fill_delta += int(pair.get("fill_count_delta", 0))
        total_trade_delta += int(pair.get("trade_count_delta", 0))
        total_signal_mismatch += int(pair.get("signal_mismatch_count", 0))
        if bool(pair.get("diverged")):
            diverged_books.append(str(book.get("book_id", "")))

    if alignment_rates:
        mean_alignment = math.fsum(alignment_rates) / len(alignment_rates)
    else:
        mean_alignment = 0.0
    any_divergence = bool(diverged_books) or not books
    return {
        "comparison": pair_key,
        "books_compared": len(books),
        "mean_signal_alignment_rate": _round_float(mean_alignment),
        "max_equity_divergence": _round_float(max_equity),
        "total_fill_count_delta": total_fill_delta,
        "total_trade_count_delta": total_trade_delta,
        "total_signal_mismatch_count": total_signal_mismatch,
        "any_divergence": any_divergence,
        "diverged_book_ids": diverged_books,
    }


def _metrics_record(book: Mapping[str, Any]) -> dict[str, Any]:
    comparison = book.get("comparison")
    if isinstance(comparison, Mapping) and (
        COMPARISON_RUNTIME_VS_APEXLIVE in comparison
        or COMPARISON_RUNTIME_VS_APEXBT in comparison
    ):
        record = dict(comparison)
    else:
        record = dict(book)
    for key in ("book_id", "symbol", "timeframe"):
        if key in book:
            record[key] = book[key]
    return record


def _serializable_book(book: Mapping[str, Any]) -> dict[str, Any]:
    converted = to_jsonable(dict(book))
    if not isinstance(converted, dict):
        msg = "book result must serialize to a dict"
        raise TypeError(msg)
    metrics = _metrics_record(book)
    for key in (
        "book_id",
        "symbol",
        "timeframe",
        COMPARISON_RUNTIME_VS_APEXLIVE,
        COMPARISON_RUNTIME_VS_APEXBT,
        "diverged",
        "status",
    ):
        if key in metrics:
            converted[key] = metrics[key]
    return converted


def _per_instrument(books: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for book in books:
        grouped[str(book.get("symbol", ""))].append(book)

    per_instrument: dict[str, Any] = {}
    for symbol in sorted(grouped):
        entries = grouped[symbol]
        if len(entries) == 1:
            per_instrument[symbol] = dict(entries[0])
            continue
        nested: dict[str, Any] = {}
        for entry in entries:
            nested[str(entry.get("book_id", ""))] = dict(entry)
        per_instrument[symbol] = nested
    return per_instrument


def _index_cycles(cycles: Iterable[BarCycle]) -> dict[str, BarCycle]:
    indexed: dict[str, BarCycle] = {}
    for cycle in cycles:
        indexed[timestamp_to_iso(cycle.timestamp)] = cycle
    return indexed


def _signal_direction_set(cycle: BarCycle) -> frozenset[int]:
    if not cycle.signals:
        return frozenset({0})
    return frozenset(int(signal.direction) for signal in cycle.signals)


def _signal_count(cycles: Iterable[BarCycle]) -> int:
    return sum(len(cycle.signals) for cycle in cycles)


def _position_count(cycle: BarCycle) -> int:
    return int(cycle.open_position_count)


def _halt_event_count(trace: EngineTrace) -> int:
    halted_bars = sum(1 for cycle in trace.cycles if cycle.halted)
    return max(len(trace.halt_events), halted_bars)


def _risk_event_count(cycles: Iterable[BarCycle]) -> int:
    return sum(len(cycle.risk_events) for cycle in cycles)


def _round_float(value: float) -> float:
    return round(float(value), FLOAT_DECIMALS)

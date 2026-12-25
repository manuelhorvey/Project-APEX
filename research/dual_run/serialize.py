"""EngineTrace and BarCycle dict conversion helpers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from dual_run.types import (
    BarCycle,
    DualRunConfig,
    EngineTrace,
    FillSnapshot,
    InputFileRecord,
    PositionSnapshot,
    SignalSnapshot,
)

__all__ = [
    "bar_cycle_from_dict",
    "bar_cycle_to_dict",
    "dual_run_config_to_dict",
    "engine_trace_from_dict",
    "engine_trace_to_dict",
    "fill_snapshot_from_dict",
    "fill_snapshot_to_dict",
    "input_file_record_to_dict",
    "position_snapshot_from_dict",
    "position_snapshot_to_dict",
    "signal_snapshot_from_dict",
    "signal_snapshot_to_dict",
    "timestamp_from_iso",
    "timestamp_to_iso",
    "to_jsonable",
]


def timestamp_to_iso(value: datetime) -> str:
    """Return a UTC ISO-8601 timestamp, using ``Z`` for the UTC offset."""
    aware = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return aware.isoformat().replace("+00:00", "Z")


def timestamp_from_iso(value: str | datetime) -> datetime:
    """Parse an ISO-8601 timestamp and normalize it to timezone-aware UTC."""
    if isinstance(value, datetime):
        parsed = value
    else:
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def signal_snapshot_to_dict(signal: SignalSnapshot) -> dict[str, Any]:
    """Convert a ``SignalSnapshot`` to a JSON-ready dict."""
    return {
        "timestamp": timestamp_to_iso(signal.timestamp),
        "strategy_id": signal.strategy_id,
        "symbol": signal.symbol,
        "direction": signal.direction,
        "strength": signal.strength,
        "stop_distance": signal.stop_distance,
        "target_distance": signal.target_distance,
        "tag": signal.tag,
    }


def signal_snapshot_from_dict(payload: Mapping[str, Any]) -> SignalSnapshot:
    """Rebuild a ``SignalSnapshot`` from a dict."""
    return SignalSnapshot(
        timestamp=timestamp_from_iso(str(payload["timestamp"])),
        strategy_id=str(payload["strategy_id"]),
        symbol=str(payload["symbol"]),
        direction=int(payload["direction"]),
        strength=float(payload.get("strength", 1.0)),
        stop_distance=_optional_float(payload.get("stop_distance")),
        target_distance=_optional_float(payload.get("target_distance")),
        tag=str(payload.get("tag", "")),
    )


def position_snapshot_to_dict(position: PositionSnapshot) -> dict[str, Any]:
    """Convert a ``PositionSnapshot`` to a JSON-ready dict."""
    return {
        "timestamp": timestamp_to_iso(position.timestamp),
        "symbol": position.symbol,
        "side": position.side,
        "lots": position.lots,
        "entry_price": position.entry_price,
        "stop_price": position.stop_price,
    }


def position_snapshot_from_dict(payload: Mapping[str, Any]) -> PositionSnapshot:
    """Rebuild a ``PositionSnapshot`` from a dict."""
    return PositionSnapshot(
        timestamp=timestamp_from_iso(str(payload["timestamp"])),
        symbol=str(payload["symbol"]),
        side=str(payload["side"]),
        lots=float(payload["lots"]),
        entry_price=_optional_float(payload.get("entry_price")),
        stop_price=_optional_float(payload.get("stop_price")),
    )


def fill_snapshot_to_dict(fill: FillSnapshot) -> dict[str, Any]:
    """Convert a ``FillSnapshot`` to a JSON-ready dict."""
    return {
        "timestamp": timestamp_to_iso(fill.timestamp),
        "symbol": fill.symbol,
        "side": fill.side,
        "lots": fill.lots,
        "price": fill.price,
        "commission_usd": fill.commission_usd,
        "kind": fill.kind,
    }


def fill_snapshot_from_dict(payload: Mapping[str, Any]) -> FillSnapshot:
    """Rebuild a ``FillSnapshot`` from a dict."""
    return FillSnapshot(
        timestamp=timestamp_from_iso(str(payload["timestamp"])),
        symbol=str(payload["symbol"]),
        side=str(payload["side"]),
        lots=float(payload["lots"]),
        price=float(payload["price"]),
        commission_usd=float(payload.get("commission_usd", 0.0)),
        kind=str(payload.get("kind", "fill")),
    )


def bar_cycle_to_dict(cycle: BarCycle) -> dict[str, Any]:
    """Convert a ``BarCycle`` to a JSON-ready dict."""
    return {
        "timestamp": timestamp_to_iso(cycle.timestamp),
        "signals": [signal_snapshot_to_dict(item) for item in cycle.signals],
        "positions": [position_snapshot_to_dict(item) for item in cycle.positions],
        "fills": [fill_snapshot_to_dict(item) for item in cycle.fills],
        "equity_usd": cycle.equity_usd,
        "halted": cycle.halted,
        "risk_events": list(cycle.risk_events),
        "open_position_count": cycle.open_position_count,
    }


def bar_cycle_from_dict(payload: Mapping[str, Any]) -> BarCycle:
    """Rebuild a ``BarCycle`` from a dict."""
    signals = tuple(
        signal_snapshot_from_dict(item) for item in _mapping_seq(payload.get("signals"))
    )
    positions = tuple(
        position_snapshot_from_dict(item)
        for item in _mapping_seq(payload.get("positions"))
    )
    fills = tuple(
        fill_snapshot_from_dict(item) for item in _mapping_seq(payload.get("fills"))
    )
    risk_events = tuple(str(item) for item in payload.get("risk_events", ()))
    return BarCycle(
        timestamp=timestamp_from_iso(str(payload["timestamp"])),
        signals=signals,
        positions=positions,
        fills=fills,
        equity_usd=float(payload["equity_usd"]),
        halted=bool(payload["halted"]),
        risk_events=risk_events,
        open_position_count=int(payload.get("open_position_count", len(positions))),
    )


def engine_trace_to_dict(trace: EngineTrace) -> dict[str, Any]:
    """Convert an ``EngineTrace`` to a JSON-ready dict."""
    return {
        "engine_id": trace.engine_id,
        "book_id": trace.book_id,
        "symbol": trace.symbol,
        "timeframe": trace.timeframe,
        "initial_equity_usd": trace.initial_equity_usd,
        "final_equity_usd": trace.final_equity_usd,
        "trade_count": trace.trade_count,
        "fill_count": trace.fill_count,
        "halt_events": list(trace.halt_events),
        "cycles": [bar_cycle_to_dict(cycle) for cycle in trace.cycles],
        "metadata": dict(trace.metadata),
    }


def engine_trace_from_dict(payload: Mapping[str, Any]) -> EngineTrace:
    """Rebuild an ``EngineTrace`` from a dict."""
    cycles = tuple(
        bar_cycle_from_dict(item) for item in _mapping_seq(payload.get("cycles"))
    )
    halt_events = tuple(str(item) for item in payload.get("halt_events", ()))
    metadata_raw = payload.get("metadata", {})
    metadata = dict(metadata_raw) if isinstance(metadata_raw, Mapping) else {}
    return EngineTrace(
        engine_id=str(payload["engine_id"]),
        book_id=str(payload["book_id"]),
        symbol=str(payload["symbol"]),
        timeframe=str(payload["timeframe"]),
        initial_equity_usd=float(payload["initial_equity_usd"]),
        final_equity_usd=float(payload["final_equity_usd"]),
        trade_count=int(payload["trade_count"]),
        fill_count=int(payload["fill_count"]),
        halt_events=halt_events,
        cycles=cycles,
        metadata=metadata,
    )


def dual_run_config_to_dict(config: DualRunConfig) -> dict[str, Any]:
    """Convert a ``DualRunConfig`` to a JSON-ready dict."""
    books = None if config.books is None else list(config.books)
    return {
        "data_dir": config.data_dir,
        "start_date": config.start_date,
        "end_date": config.end_date,
        "output_dir": config.output_dir,
        "warmup_bars": config.warmup_bars,
        "books": books,
        "initial_equity_usd": config.initial_equity_usd,
    }


def input_file_record_to_dict(record: InputFileRecord) -> dict[str, Any]:
    """Convert an ``InputFileRecord`` to a JSON-ready dict."""
    return {
        "path": record.path,
        "sha256": record.sha256,
        "symbol": record.symbol,
        "timeframe": record.timeframe,
        "rows": record.rows,
        "bytes": record.bytes,
    }


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    return float(value)


def _mapping_seq(value: object) -> Sequence[Mapping[str, Any]]:
    if value is None:
        return ()
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        msg = "expected a sequence of objects"
        raise TypeError(msg)
    items: list[Mapping[str, Any]] = []
    for item in value:
        if not isinstance(item, Mapping):
            msg = "expected a sequence of objects"
            raise TypeError(msg)
        items.append(item)
    return items


def to_jsonable(value: object) -> object:
    """Convert dual-run objects into JSON-serializable structures."""
    if isinstance(value, EngineTrace):
        return engine_trace_to_dict(value)
    if isinstance(value, BarCycle):
        return bar_cycle_to_dict(value)
    if isinstance(value, SignalSnapshot):
        return signal_snapshot_to_dict(value)
    if isinstance(value, PositionSnapshot):
        return position_snapshot_to_dict(value)
    if isinstance(value, FillSnapshot):
        return fill_snapshot_to_dict(value)
    if isinstance(value, DualRunConfig):
        return dual_run_config_to_dict(value)
    if isinstance(value, InputFileRecord):
        return input_file_record_to_dict(value)
    if isinstance(value, datetime):
        return timestamp_to_iso(value)
    if isinstance(value, Mapping):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return [to_jsonable(item) for item in value]
    return value

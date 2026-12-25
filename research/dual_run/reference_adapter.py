"""Subprocess adapter that runs unmodified apexbt/apexlive in the live venv."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dual_run.types import (
    ENGINE_APEXBT,
    ENGINE_APEXLIVE,
    BarCycle,
    CanonicalBar,
    DualRunBook,
    EngineTrace,
    FillSnapshot,
    PositionSnapshot,
    SignalSnapshot,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_WORKER_PATH = Path(__file__).resolve().parent / "reference_worker.py"


def live_venv_python(repo_root: Path | None = None) -> Path:
    """Return the live research venv interpreter, or raise if it is missing."""
    root = _REPO_ROOT if repo_root is None else repo_root
    python = root / "research" / "live" / ".venv" / "bin" / "python"
    if not python.is_file():
        msg = (
            "Reference engines require research/live/.venv/bin/python; "
            f"interpreter not found at {python}. Create the live venv before "
            "running the dual-run harness."
        )
        raise RuntimeError(msg)
    return python


def _bar_payload(bar: CanonicalBar) -> dict[str, Any]:
    return {
        "symbol": bar.symbol,
        "timeframe": bar.timeframe,
        "timestamp": bar.timestamp.astimezone(UTC).isoformat(),
        "open": bar.open,
        "high": bar.high,
        "low": bar.low,
        "close": bar.close,
        "volume": bar.volume,
        "spread": bar.spread,
    }


def _book_payload(book: DualRunBook) -> dict[str, Any]:
    return {
        "book_id": book.book_id,
        "strategy_id": book.strategy_id,
        "reference_config_id": book.reference_config_id,
        "symbol": book.symbol,
        "timeframe": book.timeframe,
        "broker_profile": book.broker_profile,
        "aux_symbols": list(book.aux_symbols),
        "warmup_bars": book.warmup_bars,
        "slot_risk_pct": book.slot_risk_pct,
    }


def _parse_ts(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _signal_from_dict(payload: Mapping[str, Any]) -> SignalSnapshot:
    return SignalSnapshot(
        timestamp=_parse_ts(str(payload["timestamp"])),
        strategy_id=str(payload["strategy_id"]),
        symbol=str(payload["symbol"]),
        direction=int(payload["direction"]),
        strength=float(payload.get("strength", 1.0)),
        stop_distance=(
            None
            if payload.get("stop_distance") is None
            else float(payload["stop_distance"])
        ),
        target_distance=(
            None
            if payload.get("target_distance") is None
            else float(payload["target_distance"])
        ),
        tag=str(payload.get("tag", "")),
    )


def _position_from_dict(payload: Mapping[str, Any]) -> PositionSnapshot:
    entry = payload.get("entry_price")
    stop = payload.get("stop_price")
    return PositionSnapshot(
        timestamp=_parse_ts(str(payload["timestamp"])),
        symbol=str(payload["symbol"]),
        side=str(payload["side"]),
        lots=float(payload["lots"]),
        entry_price=None if entry is None else float(entry),
        stop_price=None if stop is None else float(stop),
    )


def _fill_from_dict(payload: Mapping[str, Any]) -> FillSnapshot:
    return FillSnapshot(
        timestamp=_parse_ts(str(payload["timestamp"])),
        symbol=str(payload["symbol"]),
        side=str(payload["side"]),
        lots=float(payload["lots"]),
        price=float(payload["price"]),
        commission_usd=float(payload.get("commission_usd", 0.0)),
        kind=str(payload.get("kind", "fill")),
    )


def engine_trace_from_dict(payload: Mapping[str, Any]) -> EngineTrace:
    """Parse a worker JSON object into an ``EngineTrace``."""
    cycles: list[BarCycle] = []
    for cycle in payload["cycles"]:
        cycles.append(
            BarCycle(
                timestamp=_parse_ts(str(cycle["timestamp"])),
                signals=tuple(
                    _signal_from_dict(item) for item in cycle.get("signals", ())
                ),
                positions=tuple(
                    _position_from_dict(item) for item in cycle.get("positions", ())
                ),
                fills=tuple(_fill_from_dict(item) for item in cycle.get("fills", ())),
                equity_usd=float(cycle["equity_usd"]),
                halted=bool(cycle["halted"]),
                risk_events=tuple(str(item) for item in cycle.get("risk_events", ())),
                open_position_count=int(cycle.get("open_position_count", 0)),
            )
        )
    metadata_raw = payload.get("metadata") or {}
    metadata = dict(metadata_raw) if isinstance(metadata_raw, dict) else {}
    return EngineTrace(
        engine_id=str(payload["engine_id"]),
        book_id=str(payload["book_id"]),
        symbol=str(payload["symbol"]),
        timeframe=str(payload["timeframe"]),
        initial_equity_usd=float(payload["initial_equity_usd"]),
        final_equity_usd=float(payload["final_equity_usd"]),
        trade_count=int(payload["trade_count"]),
        fill_count=int(payload["fill_count"]),
        halt_events=tuple(str(item) for item in payload.get("halt_events", ())),
        cycles=tuple(cycles),
        metadata=metadata,
    )


def replay_reference_book(
    book: DualRunBook,
    bars_by_symbol: Mapping[str, Sequence[CanonicalBar]],
    *,
    start: datetime,
    end: datetime,
    initial_equity_usd: float,
    repo_root: Path | None = None,
) -> tuple[EngineTrace, EngineTrace]:
    """Run apexbt and apexlive on identical bars via the live venv worker."""
    root = _REPO_ROOT if repo_root is None else repo_root
    python = live_venv_python(root)
    primary = bars_by_symbol.get(book.symbol)
    if not primary:
        msg = f"Reference replay missing primary bars for {book.book_id}"
        raise RuntimeError(msg)

    request = {
        "book": _book_payload(book),
        "bars": [_bar_payload(bar) for bar in primary],
        "aux_bars": {
            symbol: [_bar_payload(bar) for bar in bars_by_symbol.get(symbol, ())]
            for symbol in book.aux_symbols
        },
        "start": start.astimezone(UTC).isoformat(),
        "end": end.astimezone(UTC).isoformat(),
        "initial_equity_usd": float(initial_equity_usd),
    }

    env = os.environ.copy()
    pythonpath_parts = [
        str(root / "research" / "live" / "src"),
        str(root / "research" / "gate3" / "harness" / "src"),
    ]
    existing = env.get("PYTHONPATH", "")
    if existing:
        pythonpath_parts.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(pythonpath_parts)

    with tempfile.TemporaryDirectory(prefix="dual_run_ref_") as tmp:
        tmp_path = Path(tmp)
        request_path = tmp_path / "request.json"
        response_path = tmp_path / "response.json"
        request_path.write_text(
            json.dumps(request, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        try:
            subprocess.run(  # noqa: S603
                [
                    str(python),
                    str(_WORKER_PATH),
                    "--request",
                    str(request_path),
                    "--response",
                    str(response_path),
                ],
                check=True,
                capture_output=True,
                text=True,
                env=env,
                cwd=str(root),
            )
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or "").strip() or (exc.stdout or "").strip()
            if response_path.is_file():
                try:
                    err_payload = json.loads(response_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    err_payload = {}
                if isinstance(err_payload, dict) and err_payload.get("error"):
                    detail = str(err_payload["error"])
            msg = (
                f"Reference worker failed for {book.book_id} "
                f"(exit {exc.returncode}): {detail}"
            )
            raise RuntimeError(msg) from exc
        if not response_path.is_file():
            msg = f"Reference worker produced no response for {book.book_id}"
            raise RuntimeError(msg)
        payload = json.loads(response_path.read_text(encoding="utf-8"))

    if (
        not isinstance(payload, dict)
        or "apexbt" not in payload
        or "apexlive" not in payload
    ):
        msg = f"Reference worker response missing engine traces for {book.book_id}"
        raise RuntimeError(msg)
    apexbt = engine_trace_from_dict(payload["apexbt"])
    apexlive = engine_trace_from_dict(payload["apexlive"])
    if apexbt.engine_id != ENGINE_APEXBT or apexlive.engine_id != ENGINE_APEXLIVE:
        msg = (
            f"Reference worker returned unexpected engine ids "
            f"{apexbt.engine_id!r}, {apexlive.engine_id!r}"
        )
        raise RuntimeError(msg)
    return apexbt, apexlive

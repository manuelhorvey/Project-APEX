"""Isolated apexbt / apexlive worker for the dual-run harness.

Executed by ``research/live/.venv/bin/python``. Imports the unmodified
reference engines, never places orders, never talks to MT5, and writes only
the response JSON file.
"""

from __future__ import annotations

import sys

# Running this file as a script puts ``research/dual_run`` on sys.path[0],
# which shadows the stdlib ``types`` module with ``dual_run/types.py``.
sys.path = [
    entry
    for entry in sys.path
    if entry
    and not (
        entry.replace("\\", "/").rstrip("/").endswith("/dual_run")
        or entry.replace("\\", "/").rstrip("/") == "dual_run"
    )
]

import argparse  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
from dataclasses import replace  # noqa: E402
from datetime import UTC, datetime, timedelta  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from apexbt.config import BacktestConfig  # noqa: E402
from apexbt.engine import BacktestEngine  # noqa: E402
from apexbt.strategy import BarHistoryView  # noqa: E402
from apexbt.types import (  # noqa: E402
    BacktestResult,
    EquityPoint,
    Position,
    Signal,
    Trade,
)
from apexlive.engine import ShadowDecisionLoop  # noqa: E402
from apexlive.feed import FeedBar, get_timeframe_spec  # noqa: E402
from apexlive.registry import (  # noqa: E402
    StrategySpec,
    build_config_backtest_config,
    build_shadow_candidates_registry,
    load_profile_for_spec,
)

ENGINE_APEXBT = "apexbt"
ENGINE_APEXLIVE = "apexlive"


def _parse_ts(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _iso(ts: datetime) -> str:
    return ts.astimezone(UTC).isoformat()


def _canonical_to_frame(bars: list[dict[str, Any]]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for bar in bars:
        rows.append(
            {
                "ts": _parse_ts(str(bar["timestamp"])),
                "open": float(bar["open"]),
                "high": float(bar["high"]),
                "low": float(bar["low"]),
                "close": float(bar["close"]),
                "volume": float(bar.get("volume", 0.0)),
                # NaN spread so modelled profile spreads are used, matching
                # research/live/scripts/replay_shadow_parity.py.
                "spread": float("nan"),
            }
        )
    frame = pd.DataFrame(rows)
    frame["ts"] = pd.to_datetime(frame["ts"], utc=True).astype("datetime64[ns, UTC]")
    return frame[["ts", "open", "high", "low", "close", "volume", "spread"]]


def _feed_bars(frame: pd.DataFrame, symbol: str, timeframe: str) -> list[FeedBar]:
    step = timedelta(seconds=get_timeframe_spec(timeframe).duration_seconds)
    out: list[FeedBar] = []
    ts_list = [pd.Timestamp(t).to_pydatetime() for t in pd.DatetimeIndex(frame["ts"])]
    cols = {
        col: frame[col].to_numpy(dtype=float)
        for col in ("open", "high", "low", "close", "volume")
    }
    for idx, ts in enumerate(ts_list):
        open_time = ts if ts.tzinfo is not None else ts.replace(tzinfo=UTC)
        out.append(
            FeedBar(
                symbol=symbol,
                timeframe=timeframe,
                open_time=open_time.astimezone(UTC),
                close_time=open_time.astimezone(UTC) + step - timedelta(milliseconds=1),
                open=float(cols["open"][idx]),
                high=float(cols["high"][idx]),
                low=float(cols["low"][idx]),
                close=float(cols["close"][idx]),
                volume=float(cols["volume"][idx]),
                spread=None,
                source="dual_run",
            )
        )
    return out


def _history_views(
    frames: dict[str, pd.DataFrame],
    as_of: datetime,
) -> dict[str, BarHistoryView]:
    views: dict[str, BarHistoryView] = {}
    as_of_ts = pd.Timestamp(as_of)
    for symbol, frame in frames.items():
        causal = frame.loc[frame["ts"] <= as_of_ts]
        if causal.empty:
            continue
        ts_idx = pd.DatetimeIndex(pd.to_datetime(causal["ts"], utc=True)).as_unit("ns")
        n_rows = len(causal)
        spread = causal["spread"].to_numpy(dtype=np.float64, copy=True)
        views[symbol] = BarHistoryView(
            ts=ts_idx.astype("int64").to_numpy(),
            open_=causal["open"].to_numpy(dtype=np.float64, copy=True),
            high=causal["high"].to_numpy(dtype=np.float64, copy=True),
            low=causal["low"].to_numpy(dtype=np.float64, copy=True),
            close=causal["close"].to_numpy(dtype=np.float64, copy=True),
            volume=causal["volume"].to_numpy(dtype=np.float64, copy=True),
            spread=spread,
            end_exclusive=n_rows,
        )
    return views


def _signal_dict(
    signal: Signal,
    *,
    timestamp: datetime,
    strategy_id: str,
) -> dict[str, Any]:
    return {
        "timestamp": _iso(timestamp),
        "strategy_id": strategy_id,
        "symbol": signal.symbol,
        "direction": int(signal.direction),
        "strength": float(signal.strength),
        "stop_distance": signal.stop_distance,
        "target_distance": signal.target_distance,
        "tag": signal.tag,
    }


def observe_signals(
    spec: StrategySpec,
    frames: dict[str, pd.DataFrame],
    *,
    start: datetime,
    end: datetime,
) -> dict[str, list[dict[str, Any]]]:
    """Walk causal history with a fresh strategy and record eval-bar signals.

    Read-only observation: the engine strategy instance is not reused or patched.
    """
    strategy = spec.builder()
    primary = frames[spec.symbol]
    timeline = sorted(
        {
            pd.Timestamp(ts).to_pydatetime().astimezone(UTC)
            for frame in frames.values()
            for ts in frame["ts"]
        }
    )
    primary_eval = {
        pd.Timestamp(ts).to_pydatetime().astimezone(UTC)
        for ts in primary["ts"]
        if start <= pd.Timestamp(ts).to_pydatetime().astimezone(UTC) <= end
    }
    observed: dict[str, list[dict[str, Any]]] = {_iso(ts): [] for ts in primary_eval}
    for ts in timeline:
        views = _history_views(frames, ts)
        signals = strategy.generate_signals(ts, views)
        if ts not in primary_eval:
            continue
        observed[_iso(ts)] = [
            _signal_dict(sig, timestamp=ts, strategy_id=spec.config_id)
            for sig in signals
        ]
    return observed


def _side_value(side: object) -> str:
    return side.value if hasattr(side, "value") else str(side)


def _position_dict(position: Position, timestamp: datetime) -> dict[str, Any]:
    return {
        "timestamp": _iso(timestamp),
        "symbol": position.symbol,
        "side": _side_value(position.side),
        "lots": float(position.lots),
        "entry_price": float(position.entry_price),
        "stop_price": float(position.stop_price),
    }


def _fill_dict(
    *,
    timestamp: datetime,
    symbol: str,
    side: str,
    lots: float,
    price: float,
    commission_usd: float,
    kind: str,
) -> dict[str, Any]:
    return {
        "timestamp": _iso(timestamp),
        "symbol": symbol,
        "side": side,
        "lots": float(lots),
        "price": float(price),
        "commission_usd": float(commission_usd),
        "kind": kind,
    }


def _reconstruct_apexbt_positions(
    trades: list[Trade],
    timestamp: datetime,
) -> list[dict[str, Any]]:
    open_positions: list[dict[str, Any]] = []
    for trade in trades:
        entry_ts = trade.entry_ts.astimezone(UTC)
        exit_ts = trade.exit_ts.astimezone(UTC)
        if entry_ts <= timestamp < exit_ts:
            open_positions.append(
                {
                    "timestamp": _iso(timestamp),
                    "symbol": trade.symbol,
                    "side": _side_value(trade.side),
                    "lots": float(trade.lots),
                    "entry_price": float(trade.entry_price),
                    "stop_price": float(trade.stop_price),
                }
            )
    return open_positions


def _fills_at(
    trades: list[Trade],
    timestamp: datetime,
) -> list[dict[str, Any]]:
    fills: list[dict[str, Any]] = []
    for trade in trades:
        entry_ts = trade.entry_ts.astimezone(UTC)
        exit_ts = trade.exit_ts.astimezone(UTC)
        side = _side_value(trade.side)
        exit_side = "SHORT" if side == "LONG" else "LONG"
        if entry_ts == timestamp:
            fills.append(
                _fill_dict(
                    timestamp=timestamp,
                    symbol=trade.symbol,
                    side=side,
                    lots=trade.lots,
                    price=trade.entry_price,
                    commission_usd=0.0,
                    kind="entry",
                )
            )
        if exit_ts == timestamp:
            fills.append(
                _fill_dict(
                    timestamp=timestamp,
                    symbol=trade.symbol,
                    side=exit_side,
                    lots=trade.lots,
                    price=trade.exit_price,
                    commission_usd=float(trade.commission_usd),
                    kind="exit",
                )
            )
    return fills


def _equity_by_ts(curve: list[EquityPoint]) -> dict[datetime, EquityPoint]:
    return {point.ts.astimezone(UTC): point for point in curve}


def _trace_from_backtest(
    *,
    engine_id: str,
    spec: StrategySpec,
    book_id: str,
    result: BacktestResult,
    signals_by_ts: dict[str, list[dict[str, Any]]],
    start: datetime,
    end: datetime,
    initial_equity_usd: float,
    extra_metadata: dict[str, Any],
    live_positions_by_ts: dict[str, list[dict[str, Any]]] | None = None,
    live_fills_by_ts: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    primary_eval = [
        ts for ts in (_parse_ts(key) for key in signals_by_ts) if start <= ts <= end
    ]
    primary_eval.sort()
    equity_map = _equity_by_ts(result.equity_curve)
    skipped_by_ts: dict[str, list[str]] = {}
    for skipped in result.skipped:
        key = _iso(skipped.ts.astimezone(UTC))
        skipped_by_ts.setdefault(key, []).append(
            f"{skipped.reason.value}:{skipped.symbol}:{skipped.detail}"
        )

    cycles: list[dict[str, Any]] = []
    halt_events: list[str] = []
    fill_count = 0
    previously_halted = False
    last_equity = float(initial_equity_usd)
    for ts in primary_eval:
        key = _iso(ts)
        point = equity_map.get(ts)
        if point is None:
            msg = (
                f"{engine_id} equity curve missing primary timestamp {key} "
                f"for {book_id}"
            )
            raise RuntimeError(msg)
        last_equity = float(point.equity_usd)
        if live_positions_by_ts is not None:
            positions = live_positions_by_ts.get(key, [])
        else:
            positions = _reconstruct_apexbt_positions(result.trades, ts)
        if live_fills_by_ts is not None:
            fills = live_fills_by_ts.get(key, [])
        else:
            fills = _fills_at(result.trades, ts)
        fill_count += len(fills)
        halted = bool(point.halted)
        if halted and not previously_halted:
            halt_events.append(f"{key}:halted")
        previously_halted = halted
        cycles.append(
            {
                "timestamp": key,
                "signals": signals_by_ts.get(key, []),
                "positions": positions,
                "fills": fills,
                "equity_usd": last_equity,
                "halted": halted,
                "risk_events": skipped_by_ts.get(key, []),
                "open_position_count": int(point.open_positions),
            }
        )

    eval_trades = [
        trade
        for trade in result.trades
        if start <= trade.exit_ts.astimezone(UTC) <= end
        or start <= trade.entry_ts.astimezone(UTC) <= end
    ]
    metadata = {
        "trade_count_source": "closed_trades_overlapping_eval_window",
        "strategy_name": result.strategy_name,
        "profile_id": result.profile_id,
        "run_id": result.run_id,
        "eval_closed_trades": len(
            [
                trade
                for trade in result.trades
                if start <= trade.exit_ts.astimezone(UTC) <= end
            ]
        ),
        "open_positions_last": (
            int(result.equity_curve[-1].open_positions) if result.equity_curve else 0
        ),
        **extra_metadata,
    }
    return {
        "engine_id": engine_id,
        "book_id": book_id,
        "symbol": spec.symbol,
        "timeframe": spec.timeframe,
        "initial_equity_usd": float(initial_equity_usd),
        "final_equity_usd": last_equity,
        "trade_count": len(eval_trades),
        "fill_count": fill_count,
        "halt_events": halt_events,
        "cycles": cycles,
        "metadata": metadata,
    }


def _apply_initial_equity(
    spec: StrategySpec, initial_equity_usd: float
) -> BacktestConfig:
    cfg = build_config_backtest_config(spec)
    if math.isclose(cfg.risk.initial_equity_usd, initial_equity_usd):
        return cfg
    return replace(
        cfg,
        risk=replace(cfg.risk, initial_equity_usd=float(initial_equity_usd)),
    )


def run_reference(request: dict[str, Any]) -> dict[str, Any]:
    """Run unmodified apexbt and apexlive engines on the request bars."""
    book = request["book"]
    book_id = str(book["book_id"])
    config_id = str(book["reference_config_id"])
    start = _parse_ts(str(request["start"]))
    end = _parse_ts(str(request["end"]))
    initial_equity = float(request["initial_equity_usd"])

    registry = build_shadow_candidates_registry()
    spec = registry.get(config_id)
    frames: dict[str, pd.DataFrame] = {
        spec.symbol: _canonical_to_frame(list(request["bars"]))
    }
    aux_payload = request.get("aux_bars") or {}
    for aux_symbol in spec.aux_symbols:
        if aux_symbol not in aux_payload:
            msg = f"Request missing auxiliary bars for {aux_symbol} ({book_id})"
            raise RuntimeError(msg)
        frames[aux_symbol] = _canonical_to_frame(list(aux_payload[aux_symbol]))

    profile = load_profile_for_spec(spec)
    cfg = _apply_initial_equity(spec, initial_equity)
    signals_by_ts = observe_signals(spec, frames, start=start, end=end)

    bt_result = BacktestEngine(profile=profile, config=cfg).run(
        frames,
        spec.builder(),
        run_id="dual_run_apexbt",
    )

    loop = ShadowDecisionLoop(
        profile=profile,
        config=cfg,
        strategy=spec.builder(),
        ledger=None,
    )
    primary_feed = _feed_bars(frames[spec.symbol], spec.symbol, spec.timeframe)
    aux_maps: dict[str, dict[datetime, FeedBar]] = {}
    for aux_symbol in spec.aux_symbols:
        aux_maps[aux_symbol] = {
            bar.open_time: bar
            for bar in _feed_bars(frames[aux_symbol], aux_symbol, spec.timeframe)
        }
    aux_times = {symbol: sorted(mapping) for symbol, mapping in aux_maps.items()}
    aux_index = dict.fromkeys(aux_maps, 0)

    live_positions_by_ts: dict[str, list[dict[str, Any]]] = {}
    live_fills_by_ts: dict[str, list[dict[str, Any]]] = {}

    for bar in primary_feed:
        ts = bar.open_time.astimezone(UTC)
        if ts < start:
            for aux_symbol, mapping in aux_maps.items():
                times = aux_times[aux_symbol]
                idx = aux_index[aux_symbol]
                while idx < len(times) and times[idx] <= ts:
                    loop.ingest_context_bar(mapping[times[idx]])
                    idx += 1
                aux_index[aux_symbol] = idx
            loop.warmup_bar(bar)
            continue
        if ts > end:
            break
        slice_bars = [bar]
        for aux_symbol, mapping in aux_maps.items():
            times = aux_times[aux_symbol]
            idx = aux_index[aux_symbol]
            while idx < len(times) and times[idx] < ts:
                loop.ingest_context_bar(mapping[times[idx]])
                idx += 1
            if ts in mapping:
                slice_bars.append(mapping[ts])
                if idx < len(times) and times[idx] == ts:
                    idx += 1
            aux_index[aux_symbol] = idx
        event = loop.on_closed_bars(slice_bars, record_to_ledger=False)
        key = _iso(ts)
        live_positions_by_ts[key] = [
            _position_dict(pos, ts) for pos in loop.open_positions
        ]
        fills: list[dict[str, Any]] = []
        for opened in event.opened_positions:
            fills.append(
                _fill_dict(
                    timestamp=ts,
                    symbol=opened.symbol,
                    side=_side_value(opened.side),
                    lots=opened.lots,
                    price=opened.entry_price,
                    commission_usd=0.0,
                    kind="entry",
                )
            )
        for closed in event.closed_trades:
            side = _side_value(closed.side)
            fills.append(
                _fill_dict(
                    timestamp=ts,
                    symbol=closed.symbol,
                    side="SHORT" if side == "LONG" else "LONG",
                    lots=closed.lots,
                    price=closed.exit_price,
                    commission_usd=float(closed.commission_usd),
                    kind="exit",
                )
            )
        live_fills_by_ts[key] = fills

    live_result = loop.to_backtest_result(run_id="dual_run_apexlive")
    apexbt_trace = _trace_from_backtest(
        engine_id=ENGINE_APEXBT,
        spec=spec,
        book_id=book_id,
        result=bt_result,
        signals_by_ts=signals_by_ts,
        start=start,
        end=end,
        initial_equity_usd=initial_equity,
        extra_metadata={
            "positions_source": "reconstructed_from_closed_trades",
            "signals_source": "independent_generate_signals_observation",
            "spread_mode": "nan_modelled_profile_spreads",
            "warmup_included_in_engine_data": True,
        },
    )
    apexlive_trace = _trace_from_backtest(
        engine_id=ENGINE_APEXLIVE,
        spec=spec,
        book_id=book_id,
        result=live_result,
        signals_by_ts=signals_by_ts,
        start=start,
        end=end,
        initial_equity_usd=initial_equity,
        extra_metadata={
            "positions_source": "shadow_loop_open_positions",
            "signals_source": "independent_generate_signals_observation",
            "spread_mode": "nan_modelled_profile_spreads",
            "warmup_mode": "warmup_bar_before_start",
        },
        live_positions_by_ts=live_positions_by_ts,
        live_fills_by_ts=live_fills_by_ts,
    )
    return {"apexbt": apexbt_trace, "apexlive": apexlive_trace}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dual-run reference engine worker")
    parser.add_argument("--request", required=True, type=Path)
    parser.add_argument("--response", required=True, type=Path)
    args = parser.parse_args(argv)
    request = json.loads(args.request.read_text(encoding="utf-8"))
    try:
        payload = run_reference(request)
    except Exception as exc:
        error_payload = {"error": f"{type(exc).__name__}: {exc}"}
        args.response.write_text(
            json.dumps(error_payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(error_payload["error"], file=sys.stderr)
        return 1
    args.response.write_text(
        json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

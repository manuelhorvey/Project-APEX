"""Causal single-run executor for the 162-run harness.

Smoke and synthetic runs use a deterministic stub entry so CI can execute
without parquet or pandas. Parquet runs load local Exness bars and the
registered production strategy for that cell. Both paths apply the same
``apex.trade_management`` policy objects. This module never places live
orders and never claims performance.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from research.trade_management.data import (
    load_json_bars,
    load_parquet_bars,
    parquet_path,
    synthetic_bars,
)
from research.trade_management.hashes import sha256_json

from apex.domain import Bar, Side, Timeframe
from apex.strategies.factory import build_shadow_strategy_registry
from apex.strategies.interfaces import StrategyContext
from apex.trade_management import (
    BrokerPositionView,
    BrokerSpecView,
    ManagedPosition,
    ManagementAction,
    ManagementContext,
    MarketView,
    NoOpTradeManagementPolicy,
    PolicyConfig,
    PositionMgmtState,
    PositionStateMachine,
    ProtectionStatus,
    QuoteView,
    TradeManagementPolicy,
    build_policy_from_config,
)

DEFAULT_SPEC = BrokerSpecView(
    tick_size=0.01,
    digits=2,
    stops_level_price=0.0,
    freeze_level_price=0.0,
    min_lot=0.01,
    lot_step=0.01,
)


def policy_for_variant(variant: dict[str, Any]) -> TradeManagementPolicy:
    """Build the documented policy for one manifest variant."""
    if variant["variant_id"] == "baseline_off":
        return NoOpTradeManagementPolicy()
    rules = tuple(variant.get("rules") or ())
    # Isolated initial_stop still needs a stop already on the position; keep
    # the documented rule in the composite for auditability.
    config = PolicyConfig(
        policy_id=str(variant["policy_id"]),
        rules=rules,
    )
    if not rules:
        return NoOpTradeManagementPolicy(policy_id=str(variant["policy_id"]))
    return build_policy_from_config(config)


def execute_run(
    run: dict[str, Any],
    *,
    mode: str,
    data_dir: Path | None,
    fixture_path: Path | None,
) -> dict[str, Any]:
    """Execute one manifest cell and return a deterministic result payload."""
    bars = _load_bars(run, mode=mode, data_dir=data_dir, fixture_path=fixture_path)
    policy = policy_for_variant(run)
    if mode == "synthetic":
        outcome = _run_stub_entry(run, bars, policy)
    else:
        outcome = _run_registered_strategy(run, bars, policy)
    result = {
        "run_id": run["run_id"],
        "strategy_id": run["strategy_id"],
        "variant_id": run["variant_id"],
        "symbol": run["symbol"],
        "timeframe": run["timeframe"],
        "mode": mode,
        "bar_count": len(bars),
        "trade_count": outcome["trade_count"],
        "proposal_count": outcome["proposal_count"],
        "exit_reason": outcome["exit_reason"],
        "final_stop": outcome["final_stop"],
        "performance_claim": None,
        "label": (
            "synthetic_harness_smoke"
            if mode == "synthetic"
            else "local_parquet_harness_run"
        ),
    }
    result["output_sha256"] = sha256_json(
        {key: value for key, value in result.items() if key != "output_sha256"}
    )
    return result


def _load_bars(
    run: dict[str, Any],
    *,
    mode: str,
    data_dir: Path | None,
    fixture_path: Path | None,
) -> tuple[Bar, ...]:
    if mode == "synthetic":
        if fixture_path is not None:
            return load_json_bars(fixture_path)
        return synthetic_bars(
            symbol=str(run["symbol"]),
            timeframe=str(run["timeframe"]),
        )
    if data_dir is None:
        raise FileNotFoundError("parquet mode requires --data-dir")
    path = parquet_path(data_dir, str(run["symbol"]), str(run["timeframe"]))
    return load_parquet_bars(
        path, symbol=str(run["symbol"]), timeframe=str(run["timeframe"])
    )


def _run_stub_entry(
    run: dict[str, Any],
    bars: tuple[Bar, ...],
    policy: TradeManagementPolicy,
) -> dict[str, Any]:
    """Enter long on bar 5 of the synthetic path and manage thereafter."""
    if len(bars) < 8:
        raise ValueError("synthetic fixture needs at least 8 bars")
    entry_index = 5
    entry_bar = bars[entry_index]
    entry = float(entry_bar.close)
    stop = entry - 5.0
    target = entry + 12.5
    return _manage_position(
        run=run,
        bars=bars,
        policy=policy,
        entry_index=entry_index,
        entry_price=entry,
        initial_stop=stop,
        initial_target=target,
        side=Side.LONG,
    )


def _run_registered_strategy(
    run: dict[str, Any],
    bars: tuple[Bar, ...],
    policy: TradeManagementPolicy,
) -> dict[str, Any]:
    registry = build_shadow_strategy_registry(include_portfolio_replica=False)
    strategy = registry.get(str(run["strategy_id"]))
    timeframe = Timeframe(str(run["timeframe"]))
    entry_index: int | None = None
    side = Side.LONG
    stop_distance = 5.0
    target_distance: float | None = None
    for i in range(len(bars)):
        context = StrategyContext(
            symbol=str(run["symbol"]),
            timeframe=timeframe,
            bars=bars[: i + 1],
        )
        signal = strategy.generate_signal(context)
        if signal is None or signal.direction == 0:
            continue
        entry_index = i
        side = Side.LONG if signal.direction > 0 else Side.SHORT
        if signal.stop_distance is not None:
            stop_distance = float(signal.stop_distance)
        if signal.target_distance is not None:
            target_distance = float(signal.target_distance)
        break
    if entry_index is None or entry_index >= len(bars) - 1:
        return {
            "trade_count": 0,
            "proposal_count": 0,
            "exit_reason": "no_signal",
            "final_stop": None,
        }
    fill_index = entry_index + 1
    entry_price = float(bars[fill_index].open)
    if side is Side.LONG:
        initial_stop = entry_price - stop_distance
        initial_target = (
            None if target_distance is None else entry_price + target_distance
        )
    else:
        initial_stop = entry_price + stop_distance
        initial_target = (
            None if target_distance is None else entry_price - target_distance
        )
    return _manage_position(
        run=run,
        bars=bars,
        policy=policy,
        entry_index=fill_index,
        entry_price=entry_price,
        initial_stop=initial_stop,
        initial_target=initial_target,
        side=side,
    )


def _manage_position(
    *,
    run: dict[str, Any],
    bars: tuple[Bar, ...],
    policy: TradeManagementPolicy,
    entry_index: int,
    entry_price: float,
    initial_stop: float,
    initial_target: float | None,
    side: Side,
) -> dict[str, Any]:
    machine = PositionStateMachine()
    opened_at = bars[entry_index].timestamp
    position, _ = machine.create_initial(
        position_id=str(run["run_id"]),
        strategy_id=str(run["strategy_id"]),
        symbol=str(run["symbol"]),
        side=side,
        lots=0.10,
        entry_price=entry_price,
        initial_stop=initial_stop,
        initial_target=initial_target,
        opened_at=opened_at,
    )
    position, _ = machine.on_broker_snapshot(
        position,
        BrokerPositionView(
            position_id=str(run["run_id"]),
            symbol=str(run["symbol"]),
            side=side,
            lots=0.10,
            entry_price=entry_price,
            stop_price=initial_stop,
            target_price=initial_target,
            ts=opened_at,
        ),
        ProtectionStatus.PROTECTED,
        opened_at,
        tick_size=DEFAULT_SPEC.tick_size,
    )
    proposal_count = 0
    exit_reason = "end_of_data"
    pending: tuple[Any, ...] = ()
    for i in range(entry_index, len(bars)):
        bar = bars[i]
        if pending:
            position = _apply_proposals(position, pending)
            pending = ()
        if _stop_hit(position, bar) or _target_hit(position, bar):
            exit_reason = "stop_or_target"
            break
        position = machine.update_bar_extremes(position, bar)
        half = (bar.spread or 0.0) * 0.5
        ctx = ManagementContext(
            position=position,
            market=MarketView(
                closed_bars=bars[: i + 1],
                atr=_simple_atr(bars[: i + 1]),
                bar_index=i,
            ),
            quote=QuoteView(
                bid=bar.close - half,
                ask=bar.close + half,
                ts=bar.timestamp,
            ),
            spec=DEFAULT_SPEC,
            now=bar.timestamp,
        )
        proposals = policy.evaluate(ctx)
        proposal_count += len(proposals)
        pending = proposals
        if any(item.action is ManagementAction.CLOSE for item in proposals):
            exit_reason = "policy_close"
            break
    return {
        "trade_count": 1,
        "proposal_count": proposal_count,
        "exit_reason": exit_reason,
        "final_stop": position.confirmed_stop,
    }


def _apply_proposals(
    position: ManagedPosition, proposals: tuple[Any, ...]
) -> ManagedPosition:
    updated = position
    for proposal in proposals:
        if (
            proposal.action is ManagementAction.MOVE_STOP
            and proposal.requested_stop is not None
        ):
            updated = replace(
                updated,
                confirmed_stop=float(proposal.requested_stop),
                last_modified_at=proposal.decided_at,
                state=PositionMgmtState.TRAILING,
            )
        elif (
            proposal.action is ManagementAction.MOVE_TARGET
            and proposal.requested_target is not None
        ):
            updated = replace(
                updated,
                confirmed_target=float(proposal.requested_target),
                last_modified_at=proposal.decided_at,
            )
        elif proposal.action is ManagementAction.PARTIAL_CLOSE:
            close_lots = float(proposal.close_lots or 0.0)
            remaining = max(0.0, updated.confirmed_lots - close_lots)
            if remaining > 0:
                updated = replace(
                    updated,
                    confirmed_lots=remaining,
                    partials_done=updated.partials_done + 1,
                    last_modified_at=proposal.decided_at,
                    state=PositionMgmtState.PARTIAL_TAKEN,
                )
    return updated


def _stop_hit(position: ManagedPosition, bar: Bar) -> bool:
    stop = position.confirmed_stop
    if stop is None:
        return False
    if position.side is Side.LONG:
        return bar.low <= stop
    return bar.high >= stop


def _target_hit(position: ManagedPosition, bar: Bar) -> bool:
    target = position.confirmed_target
    if target is None:
        return False
    if position.side is Side.LONG:
        return bar.high >= target
    return bar.low <= target


def _simple_atr(bars: tuple[Bar, ...], period: int = 14) -> float:
    if len(bars) < 2:
        return 0.0
    window = bars[-period:] if len(bars) >= period else bars
    ranges = [max(0.0, bar.high - bar.low) for bar in window]
    return sum(ranges) / float(len(ranges))

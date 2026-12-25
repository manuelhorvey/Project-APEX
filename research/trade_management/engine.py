"""Causal multi-trade executor for the 162-run harness.

Each run walks the filtered bar series, entering at the next bar open after a
signal, managing stop/target/partial/trail/time-stop lifecycle, then re-entering
after the book is flat. Synthetic mode uses a deterministic stub signal so CI
can execute without parquet. Parquet mode loads local Exness bars and the
registered production strategy. This module never places live orders.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from research.trade_management.config import (
    DEFAULT_LOTS,
    FIXED_TRAIL_STOP_MULT,
    StudyConfig,
)
from research.trade_management.costs import (
    CostProfile,
    fallback_spread_for,
    load_cost_profile,
)
from research.trade_management.data import (
    align_aux_close,
    load_aux_parquet_bars,
    load_json_bars,
    load_parquet_bars,
    parquet_path,
    synthetic_bars,
)
from research.trade_management.hashes import sha256_json
from research.trade_management.metrics import compute_metrics, split_walk_forward
from research.trade_management.resolution import (
    SeriesWindow,
    apply_series_window,
    bar_holding_days,
)
from research.trade_management.specs import load_contract_specs, resolve_symbol_spec

from apex.domain import Bar, Side, Timeframe
from apex.strategies.factory import build_shadow_strategy_registry
from apex.strategies.interfaces import Strategy, StrategyContext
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


@dataclass
class _OpenTrade:
    position: ManagedPosition
    machine: PositionStateMachine
    pending: tuple[Any, ...]
    entry_index: int
    remaining_lots: float
    realized_gross_price: float
    realized_cost_price: float
    fills: list[dict[str, Any]]
    initial_risk: float
    side: Side
    policy: TradeManagementPolicy


def policy_for_variant(
    variant: dict[str, Any],
    *,
    resolved_fixed_trail_distance: float | None = None,
) -> TradeManagementPolicy:
    """Build the documented policy for one manifest variant."""
    if variant["variant_id"] == "baseline_off":
        return NoOpTradeManagementPolicy()
    rules = tuple(
        _resolve_rule(rule, resolved_fixed_trail_distance)
        for rule in (variant.get("rules") or ())
    )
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
    mode: str | None = None,
    data_dir: Path | None = None,
    fixture_path: Path | None = None,
    config: StudyConfig | None = None,
) -> dict[str, Any]:
    """Execute one manifest cell and return a deterministic result payload."""
    study = config or StudyConfig(
        mode=mode or "synthetic",
        data_dir=data_dir,
        fixture_path=fixture_path,
    )
    if mode is not None:
        study = replace_config(
            study, mode=mode, data_dir=data_dir, fixture_path=fixture_path
        )
    cost_profile = load_cost_profile(study.cost_profile)
    loaded_specs = load_contract_specs(study.contract_specs_path)
    spec_view, spec_fields, spec_source = resolve_symbol_spec(
        str(run["symbol"]), loaded=loaded_specs
    )
    raw_bars = _load_primary_bars(run, study)
    window = apply_series_window(
        raw_bars,
        timeframe=str(run["timeframe"]),
        start_date=study.start_date,
        end_date=study.end_date,
        trim_to_true_resolution=study.trim_to_true_resolution,
    )
    aux_symbol = str(run.get("aux_symbol") or "")
    aux_bars, aux_window = _load_aux_series(run, study, aux_symbol)
    outcome = _simulate_series(
        run=run,
        bars=window.bars,
        aux_bars=aux_window.bars if aux_window is not None else aux_bars,
        spec=spec_view,
        spec_fields=spec_fields,
        costs=cost_profile,
        mode=study.mode,
    )
    first_ts = window.bars[0].timestamp if window.bars else None
    last_ts = window.bars[-1].timestamp if window.bars else None
    metrics = compute_metrics(outcome["trades"])
    walk_forward = split_walk_forward(
        outcome["trades"],
        first_ts=first_ts,
        last_ts=last_ts,
        oos_start=study.oos_start,
    )
    result: dict[str, Any] = {
        "run_id": run["run_id"],
        "strategy_id": run["strategy_id"],
        "variant_id": run["variant_id"],
        "symbol": run["symbol"],
        "timeframe": run["timeframe"],
        "aux_symbol": aux_symbol,
        "aux_bars_loaded": bool(aux_bars),
        "aux_bar_count": 0 if not aux_bars else len(aux_bars),
        "mode": study.mode,
        "bar_count": len(window.bars),
        "raw_bar_count": window.raw_bar_count,
        "trimmed_bars": window.trimmed_bars,
        "date_filtered_bars": window.date_filtered_bars,
        "effective_start_ts": window.effective_start_ts,
        "effective_end_ts": window.effective_end_ts,
        "resolution_trim_applied": window.resolution_trim_applied,
        "detected_prefix_step_seconds": window.detected_prefix_step_seconds,
        "contract_spec": {
            "source": spec_source,
            "tick_size": spec_view.tick_size,
            "digits": spec_view.digits,
            "min_lot": spec_view.min_lot,
            "lot_step": spec_view.lot_step,
            "contract_size": spec_fields.get("contract_size"),
        },
        "cost_profile": cost_profile.to_payload(),
        "study_config": study.to_payload(),
        "study_config_sha256": study.sha256(),
        "trade_count": metrics["trade_count"],
        "proposal_count": outcome["proposal_count"],
        "exit_reason": outcome["exit_reason"],
        "final_stop": outcome["final_stop"],
        "metrics": metrics,
        "walk_forward": walk_forward,
        "net_return_pct": metrics["net_return_pct"],
        "gross_r_total": metrics["gross_r_total"],
        "net_r_total": metrics["net_r_total"],
        "expectancy_r": metrics["expectancy_r"],
        "win_rate": metrics["win_rate"],
        "profit_factor": metrics["profit_factor"],
        "sharpe_ratio": metrics["sharpe_ratio"],
        "sortino_ratio": metrics["sortino_ratio"],
        "max_drawdown_pct": metrics["max_drawdown_pct"],
        "avg_holding_bars": metrics["avg_holding_bars"],
        "total_cost_r": metrics["total_cost_r"],
        "trades": outcome["trades"],
        "performance_claim": None,
        "label": (
            "synthetic_harness_smoke"
            if study.mode == "synthetic"
            else "local_parquet_harness_run"
        ),
    }
    result["output_sha256"] = sha256_json(
        {key: value for key, value in result.items() if key != "output_sha256"}
    )
    return result


def replace_config(
    study: StudyConfig,
    *,
    mode: str,
    data_dir: Path | None,
    fixture_path: Path | None,
) -> StudyConfig:
    """Return `study` with mode/path overrides applied."""
    return StudyConfig(
        mode=mode,
        data_dir=data_dir if data_dir is not None else study.data_dir,
        fixture_path=fixture_path if fixture_path is not None else study.fixture_path,
        start_date=study.start_date,
        end_date=study.end_date,
        trim_to_true_resolution=study.trim_to_true_resolution,
        contract_specs_path=study.contract_specs_path,
        cost_profile=study.cost_profile,
        oos_start=study.oos_start,
    )


def _resolve_rule(
    rule: object, resolved_fixed_trail_distance: float | None
) -> dict[str, Any]:
    payload = dict(rule) if isinstance(rule, dict) else {"type": str(rule)}
    if str(payload.get("type")) == "fixed_trail":
        distance = float(payload.get("distance_price") or 0.0)
        if distance <= 0.0 and resolved_fixed_trail_distance is not None:
            payload["distance_price"] = float(resolved_fixed_trail_distance)
    return payload


def _load_primary_bars(run: dict[str, Any], study: StudyConfig) -> tuple[Bar, ...]:
    if study.mode == "synthetic":
        if study.fixture_path is not None:
            return load_json_bars(study.fixture_path)
        return synthetic_bars(
            symbol=str(run["symbol"]),
            timeframe=str(run["timeframe"]),
        )
    if study.data_dir is None:
        raise FileNotFoundError("parquet mode requires --data-dir")
    path = parquet_path(study.data_dir, str(run["symbol"]), str(run["timeframe"]))
    return load_parquet_bars(
        path, symbol=str(run["symbol"]), timeframe=str(run["timeframe"])
    )


def _load_aux_series(
    run: dict[str, Any],
    study: StudyConfig,
    aux_symbol: str,
) -> tuple[tuple[Bar, ...] | None, SeriesWindow | None]:
    if not aux_symbol:
        return None, None
    bars: tuple[Bar, ...] | None
    if study.mode == "synthetic":
        bars = synthetic_bars(
            symbol=aux_symbol,
            timeframe=str(run["timeframe"]),
            count=32,
        )
    else:
        if study.data_dir is None:
            return None, None
        bars = load_aux_parquet_bars(
            study.data_dir,
            aux_symbol=aux_symbol,
            timeframe=str(run["timeframe"]),
        )
    if not bars:
        return None, None
    window = apply_series_window(
        bars,
        timeframe=str(run["timeframe"]),
        start_date=study.start_date,
        end_date=study.end_date,
        trim_to_true_resolution=study.trim_to_true_resolution,
    )
    return bars, window


def _simulate_series(
    *,
    run: dict[str, Any],
    bars: tuple[Bar, ...],
    aux_bars: tuple[Bar, ...] | None,
    spec: BrokerSpecView,
    spec_fields: dict[str, float | int],
    costs: CostProfile,
    mode: str,
) -> dict[str, Any]:
    if len(bars) < 3:
        return {
            "trades": [],
            "proposal_count": 0,
            "exit_reason": "insufficient_bars",
            "final_stop": None,
        }
    strategy = None if mode == "synthetic" else _fresh_strategy(str(run["strategy_id"]))
    trades: list[dict[str, Any]] = []
    proposal_count = 0
    open_trade: _OpenTrade | None = None
    pending_entry: dict[str, Any] | None = None
    pending_exit_reason: str | None = None
    last_exit_reason = "no_signal"
    last_stop: float | None = None
    timeframe = Timeframe(str(run["timeframe"]))

    for i, bar in enumerate(bars):
        if pending_exit_reason is not None and open_trade is not None:
            closed = _close_remaining(
                open_trade,
                fill_price=float(bar.open),
                bar=bar,
                reason=pending_exit_reason,
                spec=spec,
                spec_fields=spec_fields,
                costs=costs,
                aux_bars=aux_bars,
            )
            trades.append(closed)
            last_exit_reason = pending_exit_reason
            last_stop = open_trade.position.confirmed_stop
            open_trade = None
            pending_exit_reason = None

        if pending_entry is not None and open_trade is None:
            open_trade = _open_position(
                run=run,
                bar=bar,
                entry_index=i,
                side=pending_entry["side"],
                stop_distance=float(pending_entry["stop_distance"]),
                target_distance=pending_entry["target_distance"],
                spec=spec,
                spec_fields=spec_fields,
                costs=costs,
                aux_bars=aux_bars,
            )
            pending_entry = None

        if open_trade is not None:
            if open_trade.pending:
                open_trade = _apply_pending(
                    open_trade, bar, spec, spec_fields, costs, aux_bars
                )
            hit = _intrabar_exit(open_trade, bar)
            if hit is not None:
                reason, fill = hit
                closed = _close_remaining(
                    open_trade,
                    fill_price=fill,
                    bar=bar,
                    reason=reason,
                    spec=spec,
                    spec_fields=spec_fields,
                    costs=costs,
                    aux_bars=aux_bars,
                )
                trades.append(closed)
                last_exit_reason = reason
                last_stop = open_trade.position.confirmed_stop
                open_trade = None
            else:
                open_trade.position = open_trade.machine.update_bar_extremes(
                    open_trade.position, bar
                )
                proposals = _evaluate_policy(open_trade, bars[: i + 1], spec, i)
                proposal_count += len(proposals)
                open_trade.pending = proposals
                if any(item.action is ManagementAction.CLOSE for item in proposals):
                    pending_exit_reason = "policy_close"
                elif any(
                    item.action is ManagementAction.PARTIAL_CLOSE for item in proposals
                ):
                    open_trade = _apply_partials_now(
                        open_trade, bar, spec, spec_fields, costs, aux_bars
                    )
                    if open_trade.remaining_lots <= 1e-12:
                        closed = _finalize_trade(
                            open_trade,
                            bar=bar,
                            reason="partial_flat",
                            spec_fields=spec_fields,
                            costs=costs,
                            aux_bars=aux_bars,
                        )
                        trades.append(closed)
                        last_exit_reason = "partial_flat"
                        last_stop = open_trade.position.confirmed_stop
                        open_trade = None

        signal = _next_signal(
            mode=mode,
            run=run,
            strategy=strategy,
            bars=bars,
            index=i,
            timeframe=timeframe,
        )
        if open_trade is not None and pending_exit_reason is None:
            if signal is not None and int(signal["direction"]) == 0:
                pending_exit_reason = "strategy_exit"
            elif (
                signal is not None
                and int(signal["direction"]) != 0
                and (
                    (open_trade.side is Side.LONG and int(signal["direction"]) < 0)
                    or (open_trade.side is Side.SHORT and int(signal["direction"]) > 0)
                )
            ):
                pending_exit_reason = "strategy_reverse"
        elif (
            open_trade is None
            and pending_entry is None
            and pending_exit_reason is None
            and signal is not None
            and int(signal["direction"]) != 0
            and i < len(bars) - 1
        ):
            pending_entry = {
                "side": Side.LONG if int(signal["direction"]) > 0 else Side.SHORT,
                "stop_distance": float(signal["stop_distance"]),
                "target_distance": signal["target_distance"],
            }

    if open_trade is not None:
        last_bar = bars[-1]
        closed = _close_remaining(
            open_trade,
            fill_price=float(last_bar.close),
            bar=last_bar,
            reason="end_of_data",
            spec=spec,
            spec_fields=spec_fields,
            costs=costs,
            aux_bars=aux_bars,
        )
        trades.append(closed)
        last_exit_reason = "end_of_data"
        last_stop = open_trade.position.confirmed_stop

    if not trades and last_exit_reason == "no_signal":
        last_exit_reason = "no_signal"
    elif trades:
        last_exit_reason = str(trades[-1]["exit_reason"])
    return {
        "trades": trades,
        "proposal_count": proposal_count,
        "exit_reason": last_exit_reason,
        "final_stop": last_stop,
    }


def _fresh_strategy(strategy_id: str) -> Strategy:
    registry = build_shadow_strategy_registry(include_portfolio_replica=False)
    return registry.get(strategy_id)


def _next_signal(
    *,
    mode: str,
    run: dict[str, Any],
    strategy: Strategy | None,
    bars: tuple[Bar, ...],
    index: int,
    timeframe: Timeframe,
) -> dict[str, Any] | None:
    if mode == "synthetic":
        return _synthetic_signal(bars, index)
    if strategy is None:
        return None
    context = StrategyContext(
        symbol=str(run["symbol"]),
        timeframe=timeframe,
        bars=bars[: index + 1],
    )
    generated = strategy.generate_signal(context)
    if generated is None:
        return None
    stop_distance = (
        float(generated.stop_distance)
        if generated.stop_distance is not None
        else max(_simple_atr(bars[: index + 1]) * 2.0, 1e-6)
    )
    target_distance = (
        None if generated.target_distance is None else float(generated.target_distance)
    )
    return {
        "direction": int(generated.direction),
        "stop_distance": stop_distance,
        "target_distance": target_distance,
    }


def _synthetic_signal(bars: tuple[Bar, ...], index: int) -> dict[str, Any] | None:
    """Deterministic multi-trade stub: fade 3-bar momentum after warmup."""
    if index < 6:
        return None
    close = bars[index].close
    prev = bars[index - 3].close
    if close > prev + 1.0:
        return {"direction": 1, "stop_distance": 5.0, "target_distance": 12.5}
    if close < prev - 1.0:
        return {"direction": -1, "stop_distance": 5.0, "target_distance": 12.5}
    if abs(close - prev) < 0.25:
        return {"direction": 0, "stop_distance": 5.0, "target_distance": None}
    return None


def _open_position(
    *,
    run: dict[str, Any],
    bar: Bar,
    entry_index: int,
    side: Side,
    stop_distance: float,
    target_distance: float | None,
    spec: BrokerSpecView,
    spec_fields: dict[str, float | int],
    costs: CostProfile,
    aux_bars: tuple[Bar, ...] | None,
) -> _OpenTrade:
    raw_entry = float(bar.open)
    fill = _entry_fill(raw_entry, side, bar, spec, costs)
    if side is Side.LONG:
        initial_stop = fill - stop_distance
        initial_target = None if target_distance is None else fill + target_distance
    else:
        initial_stop = fill + stop_distance
        initial_target = None if target_distance is None else fill - target_distance
    machine = PositionStateMachine()
    position_id = f"{run['run_id']}-{entry_index}"
    position, _ = machine.create_initial(
        position_id=position_id,
        strategy_id=str(run["strategy_id"]),
        symbol=str(run["symbol"]),
        side=side,
        lots=DEFAULT_LOTS,
        entry_price=fill,
        initial_stop=initial_stop,
        initial_target=initial_target,
        opened_at=bar.timestamp,
    )
    position, _ = machine.on_broker_snapshot(
        position,
        BrokerPositionView(
            position_id=position_id,
            symbol=str(run["symbol"]),
            side=side,
            lots=DEFAULT_LOTS,
            entry_price=fill,
            stop_price=initial_stop,
            target_price=initial_target,
            ts=bar.timestamp,
        ),
        ProtectionStatus.PROTECTED,
        bar.timestamp,
        tick_size=spec.tick_size,
    )
    trail_distance = max(
        spec.tick_size,
        FIXED_TRAIL_STOP_MULT * abs(fill - initial_stop),
    )
    policy = policy_for_variant(run, resolved_fixed_trail_distance=trail_distance)
    entry_cost = abs(fill - raw_entry)
    return _OpenTrade(
        position=position,
        machine=machine,
        pending=(),
        entry_index=entry_index,
        remaining_lots=DEFAULT_LOTS,
        realized_gross_price=0.0,
        realized_cost_price=entry_cost * DEFAULT_LOTS,
        fills=[
            {
                "kind": "entry",
                "price": fill,
                "lots": DEFAULT_LOTS,
                "ts": bar.timestamp.isoformat(),
            }
        ],
        initial_risk=max(abs(fill - initial_stop), spec.tick_size),
        side=side,
        policy=policy,
    )


def _apply_pending(
    trade: _OpenTrade,
    bar: Bar,
    spec: BrokerSpecView,
    spec_fields: dict[str, float | int],
    costs: CostProfile,
    aux_bars: tuple[Bar, ...] | None,
) -> _OpenTrade:
    updated = trade.position
    remaining_partials: list[Any] = []
    for proposal in trade.pending:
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
            remaining_partials.append(proposal)
    trade.position = updated
    trade.pending = tuple(remaining_partials)
    if remaining_partials:
        trade = _apply_partials_now(trade, bar, spec, spec_fields, costs, aux_bars)
    else:
        trade.pending = ()
    return trade


def _apply_partials_now(
    trade: _OpenTrade,
    bar: Bar,
    spec: BrokerSpecView,
    spec_fields: dict[str, float | int],
    costs: CostProfile,
    aux_bars: tuple[Bar, ...] | None,
) -> _OpenTrade:
    for proposal in trade.pending:
        if proposal.action is not ManagementAction.PARTIAL_CLOSE:
            continue
        close_lots = min(float(proposal.close_lots or 0.0), trade.remaining_lots)
        if close_lots <= 0.0:
            continue
        fill = _exit_fill(float(bar.close), trade.side, bar, spec, costs)
        signed = _signed_move(trade.position.entry_price, fill, trade.side)
        trade.realized_gross_price += signed * close_lots
        trade.realized_cost_price += abs(fill - float(bar.close)) * close_lots
        trade.remaining_lots = max(0.0, trade.remaining_lots - close_lots)
        trade.fills.append(
            {
                "kind": "partial",
                "price": fill,
                "lots": close_lots,
                "ts": bar.timestamp.isoformat(),
            }
        )
        trade.position = replace(
            trade.position,
            confirmed_lots=trade.remaining_lots,
            partials_done=trade.position.partials_done + 1,
            last_modified_at=proposal.decided_at,
            state=PositionMgmtState.PARTIAL_TAKEN,
        )
    trade.pending = ()
    _ = (spec_fields, aux_bars)
    return trade


def _evaluate_policy(
    trade: _OpenTrade,
    closed_bars: tuple[Bar, ...],
    spec: BrokerSpecView,
    index: int,
) -> tuple[Any, ...]:
    bar = closed_bars[-1]
    half = (float(bar.spread) * 0.5) if bar.spread else 0.0
    ctx = ManagementContext(
        position=trade.position,
        market=MarketView(
            closed_bars=closed_bars,
            atr=_simple_atr(closed_bars),
            bar_index=index,
        ),
        quote=QuoteView(
            bid=bar.close - half,
            ask=bar.close + half,
            ts=bar.timestamp,
        ),
        spec=spec,
        now=bar.timestamp,
    )
    return trade.policy.evaluate(ctx)


def _intrabar_exit(trade: _OpenTrade, bar: Bar) -> tuple[str, float] | None:
    stop = trade.position.confirmed_stop
    target = trade.position.confirmed_target
    if trade.side is Side.LONG:
        if stop is not None and bar.open <= stop:
            return "stop", float(bar.open)
        if stop is not None and bar.low <= stop:
            return "stop", float(stop)
        if target is not None and bar.high >= target:
            return "target", float(target)
    else:
        if stop is not None and bar.open >= stop:
            return "stop", float(bar.open)
        if stop is not None and bar.high >= stop:
            return "stop", float(stop)
        if target is not None and bar.low <= target:
            return "target", float(target)
    return None


def _close_remaining(
    trade: _OpenTrade,
    *,
    fill_price: float,
    bar: Bar,
    reason: str,
    spec: BrokerSpecView,
    spec_fields: dict[str, float | int],
    costs: CostProfile,
    aux_bars: tuple[Bar, ...] | None,
) -> dict[str, Any]:
    lots = trade.remaining_lots
    fill = _exit_fill(fill_price, trade.side, bar, spec, costs)
    signed = _signed_move(trade.position.entry_price, fill, trade.side)
    trade.realized_gross_price += signed * lots
    trade.realized_cost_price += abs(fill - fill_price) * lots
    trade.remaining_lots = 0.0
    trade.fills.append(
        {
            "kind": "exit",
            "price": fill,
            "lots": lots,
            "ts": bar.timestamp.isoformat(),
            "reason": reason,
        }
    )
    return _finalize_trade(
        trade,
        bar=bar,
        reason=reason,
        spec_fields=spec_fields,
        costs=costs,
        aux_bars=aux_bars,
    )


def _finalize_trade(
    trade: _OpenTrade,
    *,
    bar: Bar,
    reason: str,
    spec_fields: dict[str, float | int],
    costs: CostProfile,
    aux_bars: tuple[Bar, ...] | None,
) -> dict[str, Any]:
    opened = datetime.fromisoformat(str(trade.fills[0]["ts"]))
    hold_days = bar_holding_days(opened, bar.timestamp)
    swap_rates = costs.swap_usd_per_lot_day.get(trade.position.symbol, (0.0, 0.0))
    swap_usd = (
        (swap_rates[0] if trade.side is Side.LONG else swap_rates[1])
        * DEFAULT_LOTS
        * hold_days
    )
    commission = costs.commission_per_lot_round_trip_usd * DEFAULT_LOTS
    contract_size = float(spec_fields.get("contract_size") or 1.0)
    gross_quote = trade.realized_gross_price * contract_size
    cost_quote = trade.realized_cost_price * contract_size
    quote_jpy = int(spec_fields.get("quote_currency_jpy") or 0)
    fx = 1.0
    if quote_jpy:
        aux_close = align_aux_close(aux_bars, bar.timestamp)
        fx = float(aux_close) if aux_close and aux_close > 0 else 135.0
        gross_usd = gross_quote / fx
        cost_usd = cost_quote / fx
    else:
        gross_usd = gross_quote
        cost_usd = cost_quote
    risk_price = trade.initial_risk * DEFAULT_LOTS * contract_size
    risk_usd = risk_price / fx if quote_jpy else risk_price
    risk_usd = max(risk_usd, 1e-12)
    gross_r = gross_usd / risk_usd
    cost_r = (cost_usd - swap_usd + commission) / risk_usd
    # swap_usd is signed PnL (usually negative); convert to cost drag.
    net_usd = gross_usd - cost_usd + swap_usd - commission
    net_r = net_usd / risk_usd
    cost_r = gross_r - net_r
    return {
        "entry_ts": trade.fills[0]["ts"],
        "exit_ts": bar.timestamp.isoformat(),
        "side": trade.side.value,
        "gross_r": round(gross_r, 10),
        "net_r": round(net_r, 10),
        "cost_r": round(cost_r, 10),
        "holding_bars": max(1, trade.position.bars_held),
        "exit_reason": reason,
        "swap_usd": round(swap_usd, 10),
        "commission_usd": round(commission, 10),
        "fills": trade.fills,
        "remaining_lots_at_exit": 0.0,
        "partial_fill_count": sum(
            1 for item in trade.fills if item["kind"] == "partial"
        ),
    }


def _entry_fill(
    price: float, side: Side, bar: Bar, spec: BrokerSpecView, costs: CostProfile
) -> float:
    half = _cost_spread(bar, spec, costs) * 0.5
    slip = costs.slippage_ticks * spec.tick_size
    if side is Side.LONG:
        return price + half + slip
    return price - half - slip


def _exit_fill(
    price: float, side: Side, bar: Bar, spec: BrokerSpecView, costs: CostProfile
) -> float:
    half = _cost_spread(bar, spec, costs) * 0.5
    slip = costs.slippage_ticks * spec.tick_size
    if side is Side.LONG:
        return price - half - slip
    return price + half + slip


def _cost_spread(bar: Bar, spec: BrokerSpecView, costs: CostProfile) -> float:
    if costs.name == "zero":
        return 0.0
    if costs.use_bar_spread and bar.spread is not None and bar.spread > 0:
        return float(bar.spread)
    profile_spread = fallback_spread_for(costs, bar.symbol, spec.tick_size)
    if (
        costs.slippage_ticks == 0.0
        and not costs.fallback_spread
        and not costs.use_bar_spread
    ):
        return 0.0
    return profile_spread


def _signed_move(entry: float, exit_price: float, side: Side) -> float:
    if side is Side.LONG:
        return exit_price - entry
    return entry - exit_price


def _simple_atr(bars: tuple[Bar, ...], period: int = 14) -> float:
    if len(bars) < 2:
        return 0.0
    window = bars[-period:] if len(bars) >= period else bars
    ranges = [max(0.0, bar.high - bar.low) for bar in window]
    return sum(ranges) / float(len(ranges))

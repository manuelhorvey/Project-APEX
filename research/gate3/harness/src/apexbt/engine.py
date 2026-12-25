"""Strictly causal event-driven bar backtesting engine for Project APEX Gate 3."""

from __future__ import annotations

import copy
import math
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from apexbt.broker import BrokerProfile, BrokerSpecError
from apexbt.config import BacktestConfig
from apexbt.costs import (
    apply_entry_fill_price,
    apply_exit_fill_price,
    daily_swap_usd,
    effective_spread_price,
    entry_adverse_price,
    exit_adverse_price,
    is_weekend_gap_bar,
    price_basis_for_symbol,
    round_trip_commission_usd,
    slippage_per_side_price,
    stop_or_target_fill_price,
    trigger_offset,
)
from apexbt.metrics import compute_metrics
from apexbt.risk import (
    DailyDrawdownTracker,
    RollingDrawdownBreaker,
    compute_atr,
    compute_ewma_vol_scale,
    evaluate_and_size_order,
    trading_day_key,
)
from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import (
    BacktestResult,
    EquityPoint,
    PendingOrder,
    Position,
    Side,
    SkippedOrder,
    Trade,
)


class _SymbolArrays:
    __slots__ = ("ts_dt", "ts_ns", "open", "high", "low", "close", "volume", "spread", "idx_by_ns")

    def __init__(self, df: pd.DataFrame) -> None:
        # Normalise to nanosecond UTC: astype("int64") returns the raw unit of the column,
        # so a datetime64[us] column would otherwise be read as nanoseconds (1970 dates).
        ts_idx = pd.DatetimeIndex(pd.to_datetime(df["ts"], utc=True)).as_unit("ns")
        self.ts_dt: list[datetime] = [t.to_pydatetime() for t in ts_idx]
        self.ts_ns: np.ndarray = ts_idx.astype("int64").to_numpy()
        self.open: np.ndarray = df["open"].to_numpy(dtype=np.float64, copy=True)
        self.high: np.ndarray = df["high"].to_numpy(dtype=np.float64, copy=True)
        self.low: np.ndarray = df["low"].to_numpy(dtype=np.float64, copy=True)
        self.close: np.ndarray = df["close"].to_numpy(dtype=np.float64, copy=True)
        self.volume: np.ndarray = df["volume"].to_numpy(dtype=np.float64, copy=True)
        self.spread: np.ndarray = df["spread"].to_numpy(dtype=np.float64, copy=True)
        self.idx_by_ns: dict[int, int] = {int(ns): i for i, ns in enumerate(self.ts_ns)}


class BacktestEngine:
    """Strictly causal multi-symbol event-driven bar engine."""

    def __init__(self, profile: BrokerProfile, config: BacktestConfig | None = None) -> None:
        self.profile = profile
        self.config = config or BacktestConfig()

    def run(
        self,
        data: dict[str, pd.DataFrame],
        strategy: Strategy,
        run_id: str | None = None,
        *,
        trade_management_hook: Any | None = None,
    ) -> BacktestResult:
        """Run a strictly causal backtest over data (canonical symbol -> OHLC DataFrame)."""
        if not data:
            raise ValueError("data dictionary must not be empty")

        cfg = self.config
        symbols = sorted(data.keys())
        arrays: dict[str, _SymbolArrays] = {sym: _SymbolArrays(data[sym]) for sym in symbols}

        all_ns = np.unique(np.concatenate([arr.ts_ns for arr in arrays.values()]))
        timeline: list[tuple[int, datetime]] = [
            (int(ns), pd.Timestamp(int(ns), tz="UTC").to_pydatetime()) for ns in all_ns
        ]

        balance_usd = cfg.risk.initial_equity_usd
        open_positions: list[Position] = []
        pending_orders: list[PendingOrder] = []
        trades: list[Trade] = []
        skipped: list[SkippedOrder] = []
        equity_curve: list[EquityPoint] = []
        next_pos_id = 1

        dd_tracker = DailyDrawdownTracker(
            halt_pct=cfg.risk.daily_dd_halt_pct,
            reset_hour_utc=cfg.risk.daily_reset_hour_utc,
        )
        rolling_breaker = RollingDrawdownBreaker(
            windows=tuple(cfg.risk.rolling_dd_windows),
            enabled=cfg.risk.rolling_dd_breaker_enabled,
        )
        rolling_halted = False
        rolling_window = None
        rolling_halt_events: list[dict[str, object]] = []
        rolling_flatten_count = 0

        def _flatten_all(ts_dt: datetime, bar_num: int, use_close: bool) -> None:
            nonlocal balance_usd, rolling_flatten_count
            for pos in list(open_positions):
                # Flatten at the current bar's price when the symbol trades now; otherwise at
                # its last known close (the position is closed at the next opportunity).
                active_idx = active_syms_now.get(pos.symbol)
                idx = active_idx if active_idx is not None else last_seen_idx.get(pos.symbol)
                if idx is None:
                    continue
                arr = arrays[pos.symbol]
                px = float(arr.close[idx] if (use_close or active_idx is None) else arr.open[idx])
                raw_sp = float(arr.spread[idx])
                bar_sp = raw_sp if math.isfinite(raw_sp) else None
                sp = effective_spread_price(pos.symbol, bar_sp, self.profile, cfg.costs)
                slip = slippage_per_side_price(pos.symbol, sp, cfg.costs, is_weekend_gap=False)
                basis = price_basis_for_symbol(pos.symbol, cfg.costs)
                exit_px = apply_exit_fill_price(pos.side, px, sp, slip, basis)
                held = max(1, bar_num - pos_entry_bar_count.get(pos.position_id, bar_num))
                fx_now = dict(cfg.fx_rates_fallback_to_usd)
                fx_now.update(last_close)
                if not use_close and pos.symbol in active_syms_now:
                    fx_now[pos.symbol] = float(arr.open[idx])
                trade, realized_net = self._close_position(
                    pos=pos,
                    exit_ts=ts_dt,
                    exit_price=exit_px,
                    spread_price=sp,
                    slippage_price=slip,
                    exit_reason="rolling_dd_flatten",
                    exit_adverse=exit_adverse_price(pos.side, sp, slip, basis),
                    bars_held=held,
                    fx_to_usd=fx_now,
                )
                trades.append(trade)
                balance_usd += realized_net
                open_positions.remove(pos)
                rolling_flatten_count += 1

        last_seen_idx: dict[str, int] = {}
        last_close: dict[str, float] = {}
        prev_ts_by_sym: dict[str, datetime] = {}
        pos_entry_bar_count: dict[int, int] = {}

        for bar_num, (ts_ns, ts_dt) in enumerate(timeline):
            active_syms_now: dict[str, int] = {}
            for sym in symbols:
                idx = arrays[sym].idx_by_ns.get(ts_ns)
                if idx is not None:
                    active_syms_now[sym] = idx
                    last_seen_idx[sym] = idx

            fx_open = dict(cfg.fx_rates_fallback_to_usd)
            fx_open.update(last_close)
            for sym, idx in active_syms_now.items():
                fx_open[sym] = float(arrays[sym].open[idx])

            # 1. Rollover swaps when a new swap trading day begins
            swap_day = trading_day_key(ts_dt, cfg.costs.swap_rollover_hour_utc)
            for pos in open_positions:
                if pos.last_swap_date is not None and pos.last_swap_date != swap_day:
                    mid_px = fx_open.get(pos.symbol, pos.entry_price)
                    try:
                        val_pp = self.profile.value_per_price_unit_per_lot_usd(pos.symbol, fx_open)
                    except BrokerSpecError:
                        val_pp = 0.0
                    sw = daily_swap_usd(
                        symbol=pos.symbol,
                        side=pos.side,
                        lots=pos.lots,
                        mid_price=mid_px,
                        val_per_price_per_lot_usd=val_pp,
                        rollover_ts=ts_dt,
                        profile=self.profile,
                        cost_cfg=cfg.costs,
                    )
                    pos.accumulated_swap_usd += sw
                    balance_usd += sw
                pos.last_swap_date = swap_day

            # 2. Update daily DD tracker at bar open mark-to-market
            mtm_open = self._mark_to_market(balance_usd, open_positions, fx_open)
            _, daily_halted = dd_tracker.update(ts_dt, mtm_open)
            if rolling_breaker.enabled:
                was_halted = rolling_halted
                rolling_halted, rolling_window = rolling_breaker.update(ts_dt, mtm_open)
                if rolling_halted and not was_halted:
                    rolling_halt_events.append(
                        {
                            "ts": ts_dt.isoformat(),
                            "window_days": rolling_window.days if rolling_window else None,
                            "equity_usd": mtm_open,
                        }
                    )
                if rolling_halted and cfg.risk.rolling_dd_flatten and open_positions:
                    _flatten_all(ts_dt, bar_num, use_close=False)

            # 3. Execute pending orders from previous bar at CURRENT bar open
            remaining_pending: list[PendingOrder] = []
            for order in pending_orders:
                idx = active_syms_now.get(order.symbol)
                if idx is None:
                    remaining_pending.append(order)
                    continue

                arr = arrays[order.symbol]
                bar_open = float(arr.open[idx])
                raw_sp = float(arr.spread[idx])
                bar_sp = raw_sp if math.isfinite(raw_sp) else None
                wk_gap = is_weekend_gap_bar(prev_ts_by_sym.get(order.symbol), ts_dt)
                sp = effective_spread_price(order.symbol, bar_sp, self.profile, cfg.costs)
                slip = slippage_per_side_price(order.symbol, sp, cfg.costs, is_weekend_gap=wk_gap)

                same_sym_positions = [p for p in open_positions if p.symbol == order.symbol]
                for pos in list(same_sym_positions):
                    want_close = (order.direction == 0 and cfg.close_on_flat_signal) or (
                        order.direction != 0
                        and cfg.close_on_opposite_signal
                        and (
                            (pos.side == Side.LONG and order.direction < 0)
                            or (pos.side == Side.SHORT and order.direction > 0)
                        )
                    )
                    if want_close:
                        basis = price_basis_for_symbol(pos.symbol, cfg.costs)
                        exit_px = apply_exit_fill_price(pos.side, bar_open, sp, slip, basis)
                        held = max(1, bar_num - pos_entry_bar_count.get(pos.position_id, bar_num))
                        trade, realized_net = self._close_position(
                            pos=pos,
                            exit_ts=ts_dt,
                            exit_price=exit_px,
                            spread_price=sp,
                            slippage_price=slip,
                            exit_reason="signal",
                            exit_adverse=exit_adverse_price(pos.side, sp, slip, basis),
                            bars_held=held,
                            fx_to_usd=fx_open,
                        )
                        trades.append(trade)
                        balance_usd += realized_net
                        open_positions.remove(pos)

                if order.direction == 0:
                    continue

                if not cfg.allow_multiple_positions_per_symbol and any(
                    p.symbol == order.symbol for p in open_positions
                ):
                    continue

                live_equity = self._mark_to_market(balance_usd, open_positions, fx_open)
                _, daily_halted = dd_tracker.update(ts_dt, live_equity)

                decision = evaluate_and_size_order(
                    symbol=order.symbol,
                    equity_usd=live_equity,
                    open_positions=open_positions,
                    daily_halted=daily_halted,
                    atr=order.atr_at_signal,
                    stop_distance=order.stop_distance,
                    target_distance=order.target_distance,
                    strength=order.strength,
                    vol_scale=order.vol_scale,
                    bar_spread=bar_sp,
                    fx_to_usd=fx_open,
                    profile=self.profile,
                    risk_cfg=cfg.risk,
                    cost_cfg=cfg.costs,
                    rolling_halt_window=rolling_window if rolling_halted else None,
                )
                if not decision.approved:
                    assert decision.skip_reason is not None
                    skipped.append(
                        SkippedOrder(
                            ts=ts_dt,
                            symbol=order.symbol,
                            direction=order.direction,
                            reason=decision.skip_reason,
                            detail=decision.detail,
                        )
                    )
                    continue

                side = Side.LONG if order.direction > 0 else Side.SHORT
                basis = price_basis_for_symbol(order.symbol, cfg.costs)
                entry_px = apply_entry_fill_price(side, bar_open, sp, slip, basis)
                if not order.attach_stop:
                    # Unstopped position: sized from the stop distance, but never stopped out.
                    stop_px = -math.inf if side == Side.LONG else math.inf
                elif side == Side.LONG:
                    stop_px = entry_px - decision.stop_distance
                else:
                    stop_px = entry_px + decision.stop_distance
                target_px: float | None = None
                if decision.target_distance is not None:
                    target_px = (
                        entry_px + decision.target_distance
                        if side == Side.LONG
                        else entry_px - decision.target_distance
                    )

                val_pp = self.profile.value_per_price_unit_per_lot_usd(order.symbol, fx_open)
                entry_cost_usd = entry_adverse_price(side, sp, slip, basis) * val_pp * decision.lots

                pos = Position(
                    position_id=next_pos_id,
                    symbol=order.symbol,
                    side=side,
                    lots=decision.lots,
                    entry_ts=ts_dt,
                    entry_price=entry_px,
                    stop_price=stop_px,
                    target_price=target_px,
                    initial_risk_usd=decision.risk_usd,
                    entry_cost_usd=entry_cost_usd,
                    last_swap_date=swap_day,
                    tag=order.tag,
                )
                open_positions.append(pos)
                pos_entry_bar_count[next_pos_id] = bar_num
                next_pos_id += 1

            pending_orders = remaining_pending

            # 3b. Apply trade-management modifications decided at bar t-1 close (default OFF)
            if trade_management_hook is not None:
                pos_by_id = {p.position_id: p for p in open_positions}
                for qm in trade_management_hook.pop_queued_for_open():
                    tm_pos = pos_by_id.get(qm.position_id)
                    if tm_pos is None or tm_pos not in open_positions:
                        continue
                    idx = active_syms_now.get(tm_pos.symbol)
                    if idx is None:
                        continue
                    prop = qm.proposal
                    act = str(prop.action.value)
                    if act == "MOVE_STOP" and prop.requested_stop is not None:
                        if (
                            tm_pos.side == Side.LONG and prop.requested_stop > tm_pos.stop_price
                        ) or (
                            tm_pos.side == Side.SHORT and prop.requested_stop < tm_pos.stop_price
                        ):
                            tm_pos.stop_price = float(prop.requested_stop)
                            trade_management_hook.record_applied(prop)
                    elif act == "MOVE_TARGET" and prop.requested_target is not None:
                        tm_pos.target_price = float(prop.requested_target)
                        trade_management_hook.record_applied(prop)
                    elif act in ("PARTIAL_CLOSE", "CLOSE"):
                        arr = arrays[tm_pos.symbol]
                        b_open = float(arr.open[idx])
                        raw_sp = float(arr.spread[idx])
                        bar_sp = raw_sp if math.isfinite(raw_sp) else None
                        wk_gap = is_weekend_gap_bar(prev_ts_by_sym.get(tm_pos.symbol), ts_dt)
                        sp = effective_spread_price(tm_pos.symbol, bar_sp, self.profile, cfg.costs)
                        slip = slippage_per_side_price(
                            tm_pos.symbol, sp, cfg.costs, is_weekend_gap=wk_gap
                        )
                        basis = price_basis_for_symbol(tm_pos.symbol, cfg.costs)
                        exit_px = apply_exit_fill_price(tm_pos.side, b_open, sp, slip, basis)
                        held = max(
                            1, bar_num - pos_entry_bar_count.get(tm_pos.position_id, bar_num)
                        )
                        req_lots = float(prop.close_lots or tm_pos.lots)
                        if act == "CLOSE" or req_lots >= tm_pos.lots - 1e-9:
                            trade, realized_net = self._close_position(
                                pos=tm_pos,
                                exit_ts=ts_dt,
                                exit_price=exit_px,
                                spread_price=sp,
                                slippage_price=slip,
                                exit_reason=f"tm_{prop.reason_code.lower()}",
                                exit_adverse=exit_adverse_price(tm_pos.side, sp, slip, basis),
                                bars_held=held,
                                fx_to_usd=fx_open,
                            )
                            trades.append(trade)
                            balance_usd += realized_net
                            open_positions.remove(tm_pos)
                            trade_management_hook.record_applied(prop)
                        elif req_lots > 0:
                            frac = req_lots / tm_pos.lots
                            partial_pos = Position(
                                position_id=tm_pos.position_id,
                                symbol=tm_pos.symbol,
                                side=tm_pos.side,
                                lots=req_lots,
                                entry_ts=tm_pos.entry_ts,
                                entry_price=tm_pos.entry_price,
                                stop_price=tm_pos.stop_price,
                                target_price=tm_pos.target_price,
                                initial_risk_usd=tm_pos.initial_risk_usd * frac,
                                entry_cost_usd=tm_pos.entry_cost_usd * frac,
                                accumulated_swap_usd=tm_pos.accumulated_swap_usd * frac,
                                last_swap_date=tm_pos.last_swap_date,
                                tag=tm_pos.tag,
                            )
                            trade, realized_net = self._close_position(
                                pos=partial_pos,
                                exit_ts=ts_dt,
                                exit_price=exit_px,
                                spread_price=sp,
                                slippage_price=slip,
                                exit_reason=f"tm_{prop.reason_code.lower()}",
                                exit_adverse=exit_adverse_price(tm_pos.side, sp, slip, basis),
                                bars_held=held,
                                fx_to_usd=fx_open,
                            )
                            trades.append(trade)
                            balance_usd += realized_net
                            tm_pos.lots = round(tm_pos.lots - req_lots, 8)
                            tm_pos.initial_risk_usd *= 1.0 - frac
                            tm_pos.entry_cost_usd *= 1.0 - frac
                            tm_pos.accumulated_swap_usd *= 1.0 - frac
                            trade_management_hook.record_applied(prop)

            # 4. Check stop-loss and take-profit hits on current bar (OHLC)
            for pos in list(open_positions):
                idx = active_syms_now.get(pos.symbol)
                if idx is None:
                    continue
                arr = arrays[pos.symbol]
                b_open = float(arr.open[idx])
                b_high = float(arr.high[idx])
                b_low = float(arr.low[idx])
                raw_sp = float(arr.spread[idx])
                bar_sp = raw_sp if math.isfinite(raw_sp) else None
                wk_gap = is_weekend_gap_bar(prev_ts_by_sym.get(pos.symbol), ts_dt)
                sp = effective_spread_price(pos.symbol, bar_sp, self.profile, cfg.costs)
                slip = slippage_per_side_price(pos.symbol, sp, cfg.costs, is_weekend_gap=wk_gap)

                hit_reason: str | None = None
                hit_mid: float | None = None
                hit_at_open = False

                # Price basis (WP-07a): stops/targets trigger on the closing side of the quote.
                # Longs close on the bid, shorts on the ask. Offsets are zero for the legacy
                # "mid" basis, so published results are unchanged.
                basis = price_basis_for_symbol(pos.symbol, cfg.costs)
                trig = trigger_offset(pos.side, basis, sp)
                t_open = b_open + trig
                t_high = b_high + trig
                t_low = b_low + trig

                if pos.side == Side.LONG:
                    if t_open <= pos.stop_price:
                        hit_reason = "stop_gap" if wk_gap else "stop"
                        hit_mid = t_open
                        hit_at_open = True
                    elif pos.target_price is not None and t_open >= pos.target_price:
                        hit_reason = "target_gap" if wk_gap else "target"
                        hit_mid = t_open
                        hit_at_open = True
                    else:
                        if t_low <= pos.stop_price:
                            hit_reason = "stop"
                            hit_mid = pos.stop_price
                        elif pos.target_price is not None and t_high >= pos.target_price:
                            hit_reason = "target"
                            hit_mid = pos.target_price
                else:
                    if t_open >= pos.stop_price:
                        hit_reason = "stop_gap" if wk_gap else "stop"
                        hit_mid = t_open
                        hit_at_open = True
                    elif pos.target_price is not None and t_open <= pos.target_price:
                        hit_reason = "target_gap" if wk_gap else "target"
                        hit_mid = t_open
                        hit_at_open = True
                    else:
                        if t_high >= pos.stop_price:
                            hit_reason = "stop"
                            hit_mid = pos.stop_price
                        elif pos.target_price is not None and t_low <= pos.target_price:
                            hit_reason = "target"
                            hit_mid = pos.target_price

                if hit_reason is not None and hit_mid is not None:
                    if basis == "mid" or hit_at_open:
                        # Open gaps are filled from the recorded open; legacy mid treats
                        # levels as mid prices.
                        ref = b_open if (hit_at_open and basis != "mid") else hit_mid
                        exit_px = apply_exit_fill_price(pos.side, ref, sp, slip, basis)
                        adverse = exit_adverse_price(pos.side, sp, slip, basis)
                    else:
                        exit_px = stop_or_target_fill_price(pos.side, hit_mid, sp, slip, basis)
                        adverse = slip
                    held = max(1, bar_num - pos_entry_bar_count.get(pos.position_id, bar_num))
                    trade, realized_net = self._close_position(
                        pos=pos,
                        exit_ts=ts_dt,
                        exit_price=exit_px,
                        spread_price=sp,
                        slippage_price=slip,
                        exit_reason=hit_reason,
                        bars_held=held,
                        exit_adverse=adverse,
                        fx_to_usd=fx_open,
                    )
                    trades.append(trade)
                    balance_usd += realized_net
                    open_positions.remove(pos)

            # 5. Update closes at bar t close and record mark-to-market equity
            for sym, idx in active_syms_now.items():
                last_close[sym] = float(arrays[sym].close[idx])
                prev_ts_by_sym[sym] = ts_dt

            fx_close = dict(cfg.fx_rates_fallback_to_usd)
            fx_close.update(last_close)

            equity_close = self._mark_to_market(balance_usd, open_positions, fx_close)
            daily_dd, daily_halted = dd_tracker.update(ts_dt, equity_close)
            if rolling_breaker.enabled:
                was_halted = rolling_halted
                rolling_halted, rolling_window = rolling_breaker.update(ts_dt, equity_close)
                if rolling_halted and not was_halted:
                    rolling_halt_events.append(
                        {
                            "ts": ts_dt.isoformat(),
                            "window_days": rolling_window.days if rolling_window else None,
                            "equity_usd": equity_close,
                        }
                    )
                if rolling_halted and cfg.risk.rolling_dd_flatten and open_positions:
                    _flatten_all(ts_dt, bar_num, use_close=True)
                    equity_close = self._mark_to_market(balance_usd, open_positions, fx_close)
                    daily_dd, daily_halted = dd_tracker.update(ts_dt, equity_close)
                    rolling_halted, rolling_window = rolling_breaker.update(ts_dt, equity_close)
            equity_curve.append(
                EquityPoint(
                    ts=ts_dt,
                    balance_usd=balance_usd,
                    equity_usd=equity_close,
                    open_positions=len(open_positions),
                    open_risk_usd=sum(p.initial_risk_usd for p in open_positions),
                    daily_dd_pct=daily_dd,
                    halted=daily_halted or rolling_halted,
                )
            )

            # 6. Strictly causal signal generation at bar t close -> executes at bar t+1 open
            history_views: dict[str, BarHistoryView] = {}
            for sym, idx in last_seen_idx.items():
                arr = arrays[sym]
                history_views[sym] = BarHistoryView(
                    ts=arr.ts_ns,
                    open_=arr.open,
                    high=arr.high,
                    low=arr.low,
                    close=arr.close,
                    volume=arr.volume,
                    spread=arr.spread,
                    end_exclusive=idx + 1,
                )

            signals = strategy.generate_signals(ts_dt, history_views)
            for sig in signals:
                if sig.symbol not in arrays or sig.symbol not in last_seen_idx:
                    continue
                end = last_seen_idx[sig.symbol] + 1
                arr = arrays[sig.symbol]
                atr_val = compute_atr(
                    arr.high[:end],
                    arr.low[:end],
                    arr.close[:end],
                    period=cfg.risk.atr_period,
                )
                vol_scale = compute_ewma_vol_scale(arr.close[:end], cfg.vol_overlay)
                pending_orders.append(
                    PendingOrder(
                        signal_ts=ts_dt,
                        symbol=sig.symbol,
                        direction=int(sig.direction),
                        strength=float(sig.strength),
                        stop_distance=sig.stop_distance,
                        target_distance=sig.target_distance,
                        atr_at_signal=atr_val,
                        vol_scale=vol_scale,
                        tag=sig.tag,
                        attach_stop=bool(sig.attach_stop),
                    )
                )

            if trade_management_hook is not None and open_positions:
                trade_management_hook.on_bar_close(
                    ts_dt=ts_dt,
                    open_positions=open_positions,
                    arrays=arrays,
                    last_seen_idx=last_seen_idx,
                    profile=self.profile,
                    atr_period=cfg.risk.atr_period,
                    daily_halted=daily_halted or rolling_halted,
                )

        metrics = compute_metrics(
            equity_curve=equity_curve,
            trades=trades,
            skipped=skipped,
            initial_equity=cfg.risk.initial_equity_usd,
            bars_per_year=cfg.bars_per_year,
        )

        overrides_applied = {
            sym: list(self.profile.symbols[sym].applied_overrides)
            for sym in symbols
            if sym in self.profile.symbols and self.profile.symbols[sym].applied_overrides
        }

        return BacktestResult(
            run_id=run_id or str(uuid.uuid4())[:8],
            strategy_name=strategy.name,
            profile_id=self.profile.profile_id,
            timeframe=cfg.timeframe,
            symbols=symbols,
            params=strategy.params(),
            trades=trades,
            skipped=skipped,
            equity_curve=equity_curve,
            metrics=metrics,
            metadata={
                "initial_equity_usd": cfg.risk.initial_equity_usd,
                "spread_stress_mult": cfg.costs.spread_stress_mult,
                "vol_overlay_enabled": cfg.vol_overlay.enabled,
                "rolling_dd_breaker_enabled": cfg.risk.rolling_dd_breaker_enabled,
                "rolling_dd_windows": [
                    {"days": w.days, "limit_pct": w.limit_pct} for w in cfg.risk.rolling_dd_windows
                ]
                if cfg.risk.rolling_dd_breaker_enabled
                else [],
                "rolling_dd_flatten": cfg.risk.rolling_dd_flatten,
                "rolling_dd_halt_events": rolling_halt_events,
                "rolling_dd_flatten_count": rolling_flatten_count,
                "overrides_applied": overrides_applied,
            },
        )

    def _liquidation_price(self, pos: Position, recorded: float, bar_spread: float | None) -> float:
        """Price a position could be closed at, given the recorded price and its basis."""
        basis = price_basis_for_symbol(pos.symbol, self.config.costs)
        if basis == "mid":
            return recorded
        sp = effective_spread_price(pos.symbol, bar_spread, self.profile, self.config.costs)
        return recorded + trigger_offset(pos.side, basis, sp)

    def _mark_to_market(
        self,
        balance_usd: float,
        positions: list[Position],
        fx_to_usd: dict[str, float],
    ) -> float:
        eq = balance_usd
        for pos in positions:
            px = fx_to_usd.get(pos.symbol, pos.entry_price)
            if pos.symbol in fx_to_usd:
                px = self._liquidation_price(pos, px, None)
            try:
                val_pp = self.profile.value_per_price_unit_per_lot_usd(pos.symbol, fx_to_usd)
            except BrokerSpecError:
                continue
            delta = (px - pos.entry_price) if pos.side == Side.LONG else (pos.entry_price - px)
            eq += delta * val_pp * pos.lots
        return eq

    def _close_position(
        self,
        *,
        pos: Position,
        exit_ts: datetime,
        exit_price: float,
        spread_price: float,
        slippage_price: float,
        exit_reason: str,
        bars_held: int,
        fx_to_usd: dict[str, float],
        exit_adverse: float | None = None,
    ) -> tuple[Trade, float]:
        val_pp = self.profile.value_per_price_unit_per_lot_usd(pos.symbol, fx_to_usd)
        price_diff = (
            (exit_price - pos.entry_price)
            if pos.side == Side.LONG
            else (pos.entry_price - exit_price)
        )
        if exit_adverse is None:
            exit_adverse = 0.5 * spread_price + slippage_price
        exit_cost_usd = exit_adverse * val_pp * pos.lots
        spread_slip_total = pos.entry_cost_usd + exit_cost_usd
        net_before_comm_swap = price_diff * val_pp * pos.lots
        gross_pnl_usd = net_before_comm_swap + spread_slip_total
        comm_usd = round_trip_commission_usd(pos.symbol, pos.lots, self.profile, self.config.costs)
        realized_cash_delta = net_before_comm_swap - comm_usd
        net_pnl_usd = realized_cash_delta + pos.accumulated_swap_usd

        trade = Trade(
            position_id=pos.position_id,
            symbol=pos.symbol,
            side=pos.side,
            lots=pos.lots,
            entry_ts=pos.entry_ts,
            exit_ts=exit_ts,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            stop_price=pos.stop_price,
            target_price=pos.target_price,
            initial_risk_usd=pos.initial_risk_usd,
            gross_pnl_usd=gross_pnl_usd,
            spread_slippage_cost_usd=spread_slip_total,
            commission_usd=comm_usd,
            swap_usd=pos.accumulated_swap_usd,
            net_pnl_usd=net_pnl_usd,
            exit_reason=exit_reason,
            bars_held=bars_held,
            tag=pos.tag,
        )
        return trade, realized_cash_delta


def verify_no_lookahead(
    engine: BacktestEngine,
    data: dict[str, pd.DataFrame],
    strategy_factory: Callable[[], Strategy],
    split_frac: float = 0.6,
) -> tuple[bool, str]:
    """Causal self-test: compare prefix run vs full run truncated at split_frac."""
    full_res = engine.run(data, strategy_factory(), run_id="la_full")
    if len(full_res.equity_curve) < 10:
        return False, "Insufficient bars for look-ahead test"

    split_idx = max(5, int(len(full_res.equity_curve) * split_frac))
    split_ts = full_res.equity_curve[split_idx - 1].ts

    prefix_data: dict[str, pd.DataFrame] = {}
    for sym, df in data.items():
        sub = df[df["ts"] <= pd.Timestamp(split_ts)].reset_index(drop=True)
        if len(sub) > 0:
            prefix_data[sym] = sub

    pref_res = engine.run(copy.deepcopy(prefix_data), strategy_factory(), run_id="la_prefix")

    if len(pref_res.equity_curve) != split_idx:
        return (
            False,
            f"Prefix equity length {len(pref_res.equity_curve)} != expected {split_idx}",
        )

    for i in range(split_idx):
        e_full = full_res.equity_curve[i]
        e_pref = pref_res.equity_curve[i]
        if (
            abs(e_full.equity_usd - e_pref.equity_usd) > 1e-9
            or abs(e_full.balance_usd - e_pref.balance_usd) > 1e-9
        ):
            return (
                False,
                f"Look-ahead divergence at bar {i} ({e_full.ts}): "
                f"full={e_full.equity_usd:.6f} vs prefix={e_pref.equity_usd:.6f}",
            )

    full_trades_before = [t for t in full_res.trades if t.exit_ts <= split_ts]
    if len(full_trades_before) != len(pref_res.trades):
        return (
            False,
            f"Trade count mismatch up to split: full={len(full_trades_before)} "
            f"vs prefix={len(pref_res.trades)}",
        )
    return True, "OK"

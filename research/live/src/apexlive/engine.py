"""Engine 02 live shadow decision loop with exact apexbt.BacktestEngine parity."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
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
    is_weekend_gap_bar,
    round_trip_commission_usd,
    slippage_per_side_price,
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
    Signal,
    SkippedOrder,
    Trade,
)

from apexlive.feed import FeedBar, get_timeframe_spec
from apexlive.ledger import HashChainLedger


class RollingDrawdownTracker:
    """Computes rolling N-day peak-to-trough drawdown percentage from UTC equity points."""

    def __init__(self, window_days: int) -> None:
        self.window = timedelta(days=window_days)
        self._points: deque[tuple[datetime, float]] = deque()

    def update(self, ts: datetime, equity_usd: float) -> float:
        cutoff = ts - self.window
        self._points.append((ts, equity_usd))
        while self._points and self._points[0][0] < cutoff:
            self._points.popleft()
        peak = max(eq for _, eq in self._points)
        if peak <= 0.0:
            return 0.0
        return max(0.0, (peak - equity_usd) / peak)


class _LiveSymbolBuffer:
    """Append-only O(1)-amortized numpy bar history buffer convertible to BarHistoryView."""

    __slots__ = ("_cap", "_len", "ts_ns", "open", "high", "low", "close", "volume", "spread")

    def __init__(self, initial_cap: int = 1024) -> None:
        self._cap = initial_cap
        self._len = 0
        self.ts_ns: np.ndarray = np.empty(initial_cap, dtype=np.int64)
        self.open: np.ndarray = np.empty(initial_cap, dtype=np.float64)
        self.high: np.ndarray = np.empty(initial_cap, dtype=np.float64)
        self.low: np.ndarray = np.empty(initial_cap, dtype=np.float64)
        self.close: np.ndarray = np.empty(initial_cap, dtype=np.float64)
        self.volume: np.ndarray = np.empty(initial_cap, dtype=np.float64)
        self.spread: np.ndarray = np.empty(initial_cap, dtype=np.float64)

    def _grow(self) -> None:
        new_cap = self._cap * 2
        for attr, dtype in (
            ("ts_ns", np.int64),
            ("open", np.float64),
            ("high", np.float64),
            ("low", np.float64),
            ("close", np.float64),
            ("volume", np.float64),
            ("spread", np.float64),
        ):
            old_arr: np.ndarray = getattr(self, attr)
            new_arr = np.empty(new_cap, dtype=dtype)
            new_arr[: self._len] = old_arr[: self._len]
            setattr(self, attr, new_arr)
        self._cap = new_cap

    def append(self, bar: FeedBar) -> int:
        if self._len >= self._cap:
            self._grow()
        i = self._len
        self.ts_ns[i] = int(pd.Timestamp(bar.open_time).tz_convert("UTC").as_unit("ns").value)
        self.open[i] = float(bar.open)
        self.high[i] = float(bar.high)
        self.low[i] = float(bar.low)
        self.close[i] = float(bar.close)
        self.volume[i] = float(bar.volume)
        self.spread[i] = float("nan") if bar.spread is None else float(bar.spread)
        self._len += 1
        return i

    def to_view(self) -> BarHistoryView:
        return BarHistoryView(
            ts=self.ts_ns,
            open_=self.open,
            high=self.high,
            low=self.low,
            close=self.close,
            volume=self.volume,
            spread=self.spread,
            end_exclusive=self._len,
        )


@dataclass(frozen=True, slots=True)
class BarDecisionEvent:
    """Structured result emitted after processing one closed bar."""

    ts: datetime
    close_time: datetime
    equity_point: EquityPoint
    rolling_5d_dd_pct: float
    rolling_20d_dd_pct: float
    signals: tuple[Signal, ...]
    opened_positions: tuple[Position, ...]
    closed_trades: tuple[Trade, ...]
    skipped_orders: tuple[SkippedOrder, ...]
    pending_orders_after: tuple[PendingOrder, ...]
    ledger_record: dict[str, Any] | None = None


class ShadowDecisionLoop:
    """Strictly causal live shadow engine with exact parity to apexbt.BacktestEngine.

    No broker connections, no live orders. All fills are virtual paper fills using
    the exact BrokerProfile, RiskConfig, CostConfig, and Strategy ABC from apexbt.
    """

    def __init__(
        self,
        *,
        profile: BrokerProfile,
        config: BacktestConfig,
        strategy: Strategy,
        ledger: HashChainLedger | None = None,
    ) -> None:
        self.profile = profile
        self.config = config
        self.strategy = strategy
        self.ledger = ledger

        self.balance_usd: float = float(config.risk.initial_equity_usd)
        self.open_positions: list[Position] = []
        self.pending_orders: list[PendingOrder] = []
        self.trades: list[Trade] = []
        self.skipped: list[SkippedOrder] = []
        self.equity_curve: list[EquityPoint] = []

        self._next_pos_id: int = 1
        self._bar_num: int = 0
        self._dd_tracker = DailyDrawdownTracker(
            halt_pct=config.risk.daily_dd_halt_pct,
            reset_hour_utc=config.risk.daily_reset_hour_utc,
        )
        self._dd_5d = RollingDrawdownTracker(window_days=5)
        self._dd_20d = RollingDrawdownTracker(window_days=20)
        # Same rolling multi-day breaker as apexbt.BacktestEngine (off unless configured).
        self._rolling_breaker = RollingDrawdownBreaker(
            windows=tuple(config.risk.rolling_dd_windows),
            enabled=config.risk.rolling_dd_breaker_enabled,
        )
        self._rolling_halted = False
        self._rolling_window: Any = None

        self._buffers: dict[str, _LiveSymbolBuffer] = {}
        self._last_close: dict[str, float] = {}
        self._prev_ts_by_sym: dict[str, datetime] = {}
        self._pos_entry_bar_count: dict[int, int] = {}
        self._last_processed_ts: dict[str, datetime] = {}

    def last_processed_open_time(self, symbol: str) -> datetime | None:
        return self._last_processed_ts.get(symbol.upper())

    def warmup_bar(self, bar: FeedBar) -> None:
        """Feed a historical bar to warm up indicator/channel state without trading or logging."""
        sym = bar.symbol.upper()
        prev = self._last_processed_ts.get(sym)
        if prev is not None and bar.open_time <= prev:
            return
        buf = self._buffers.setdefault(sym, _LiveSymbolBuffer())
        buf.append(bar)
        self._last_close[sym] = float(bar.close)
        self._prev_ts_by_sym[sym] = bar.open_time
        self._last_processed_ts[sym] = bar.open_time

        views = {s: b.to_view() for s, b in self._buffers.items()}
        _ = self.strategy.generate_signals(bar.open_time, views)

    def ingest_context_bar(self, bar: FeedBar) -> None:
        """Store an auxiliary (conversion-only) bar without generating signals or trading.

        Used for FX conversion series such as USDJPY alongside NZDJPY, matching backtests
        that pass the conversion pair in the data dict (the engine never trades a symbol
        that receives no signal).
        """
        sym = bar.symbol.upper()
        prev = self._last_processed_ts.get(sym)
        if prev is not None and bar.open_time <= prev:
            return
        buf = self._buffers.setdefault(sym, _LiveSymbolBuffer())
        buf.append(bar)
        self._last_close[sym] = float(bar.close)
        self._prev_ts_by_sym[sym] = bar.open_time
        self._last_processed_ts[sym] = bar.open_time

    def on_closed_bar(
        self,
        bar: FeedBar,
        *,
        record_to_ledger: bool = True,
    ) -> BarDecisionEvent:
        """Process one newly closed bar through the exact 6-step apexbt state machine."""
        return self.on_closed_bars([bar], record_to_ledger=record_to_ledger)

    def on_closed_bars(
        self,
        bars: list[FeedBar],
        *,
        record_to_ledger: bool = True,
        entry_block_reasons: tuple[str, ...] = (),
    ) -> BarDecisionEvent:
        """Process one timestamp slice (1+ symbols sharing the same bar open_time)."""
        if not bars:
            raise ValueError("bars must not be empty")

        ts_dt = bars[0].open_time.astimezone(UTC)
        close_dt = max(b.close_time.astimezone(UTC) for b in bars)
        for b in bars:
            if b.open_time.astimezone(UTC) != ts_dt:
                raise ValueError("All bars in a single slice must share open_time")

        cfg = self.config
        bar_by_sym: dict[str, FeedBar] = {}
        for b in bars:
            sym = b.symbol.upper()
            prev = self._last_processed_ts.get(sym)
            if prev is not None and ts_dt <= prev:
                raise ValueError(
                    f"Non-monotonic bar for {sym}: {ts_dt.isoformat()} <= {prev.isoformat()}"
                )
            buf = self._buffers.setdefault(sym, _LiveSymbolBuffer())
            buf.append(b)
            bar_by_sym[sym] = b

        fx_open = dict(cfg.fx_rates_fallback_to_usd)
        fx_open.update(self._last_close)
        for sym, b in bar_by_sym.items():
            fx_open[sym] = float(b.open)

        opened_now: list[Position] = []
        closed_now: list[Trade] = []
        skipped_now: list[SkippedOrder] = []

        # 1. Rollover swaps when a new swap trading day begins
        swap_day = trading_day_key(ts_dt, cfg.costs.swap_rollover_hour_utc)
        for pos in self.open_positions:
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
                self.balance_usd += sw
            pos.last_swap_date = swap_day

        # 2. Update daily DD tracker at bar open mark-to-market
        mtm_open = self._mark_to_market(self.balance_usd, self.open_positions, fx_open)
        _, daily_halted = self._dd_tracker.update(ts_dt, mtm_open)
        if self._rolling_breaker.enabled:
            self._rolling_halted, self._rolling_window = self._rolling_breaker.update(
                ts_dt, mtm_open
            )
            if self._rolling_halted and cfg.risk.rolling_dd_flatten and self.open_positions:
                raise NotImplementedError(
                    "rolling_dd_flatten is not supported by the live shadow loop"
                )

        # 3. Execute pending orders from previous bar at CURRENT bar open
        remaining_pending: list[PendingOrder] = []
        for order in self.pending_orders:
            b_opt = bar_by_sym.get(order.symbol)
            if b_opt is None:
                remaining_pending.append(order)
                continue

            bar_open = float(b_opt.open)
            bar_sp = (
                b_opt.spread if (b_opt.spread is not None and math.isfinite(b_opt.spread)) else None
            )
            wk_gap = is_weekend_gap_bar(self._prev_ts_by_sym.get(order.symbol), ts_dt)
            sp = effective_spread_price(order.symbol, bar_sp, self.profile, cfg.costs)
            slip = slippage_per_side_price(order.symbol, sp, cfg.costs, is_weekend_gap=wk_gap)

            same_sym_positions = [p for p in self.open_positions if p.symbol == order.symbol]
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
                    exit_px = apply_exit_fill_price(pos.side, bar_open, sp, slip)
                    held = max(
                        1,
                        self._bar_num
                        - self._pos_entry_bar_count.get(pos.position_id, self._bar_num),
                    )
                    trade, realized_net = self._close_position(
                        pos=pos,
                        exit_ts=ts_dt,
                        exit_price=exit_px,
                        spread_price=sp,
                        slippage_price=slip,
                        exit_reason="signal",
                        bars_held=held,
                        fx_to_usd=fx_open,
                    )
                    self.trades.append(trade)
                    closed_now.append(trade)
                    self.balance_usd += realized_net
                    self.open_positions.remove(pos)

            if order.direction == 0:
                continue

            if entry_block_reasons:
                continue

            if not cfg.allow_multiple_positions_per_symbol and any(
                p.symbol == order.symbol for p in self.open_positions
            ):
                continue

            live_equity = self._mark_to_market(self.balance_usd, self.open_positions, fx_open)
            _, daily_halted = self._dd_tracker.update(ts_dt, live_equity)

            decision = evaluate_and_size_order(
                symbol=order.symbol,
                equity_usd=live_equity,
                open_positions=self.open_positions,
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
                rolling_halt_window=(self._rolling_window if self._rolling_halted else None),
            )
            if not decision.approved:
                assert decision.skip_reason is not None
                sk = SkippedOrder(
                    ts=ts_dt,
                    symbol=order.symbol,
                    direction=order.direction,
                    reason=decision.skip_reason,
                    detail=decision.detail,
                )
                self.skipped.append(sk)
                skipped_now.append(sk)
                continue

            side = Side.LONG if order.direction > 0 else Side.SHORT
            entry_px = apply_entry_fill_price(side, bar_open, sp, slip)
            if not order.attach_stop:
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
            entry_cost_usd = (0.5 * sp + slip) * val_pp * decision.lots

            pos = Position(
                position_id=self._next_pos_id,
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
            self.open_positions.append(pos)
            opened_now.append(pos)
            self._pos_entry_bar_count[self._next_pos_id] = self._bar_num
            self._next_pos_id += 1

        self.pending_orders = remaining_pending

        # 4. Check stop-loss and take-profit hits on current bar (OHLC)
        for pos in list(self.open_positions):
            b_opt = bar_by_sym.get(pos.symbol)
            if b_opt is None:
                continue
            b_open = float(b_opt.open)
            b_high = float(b_opt.high)
            b_low = float(b_opt.low)
            bar_sp = (
                b_opt.spread if (b_opt.spread is not None and math.isfinite(b_opt.spread)) else None
            )
            wk_gap = is_weekend_gap_bar(self._prev_ts_by_sym.get(pos.symbol), ts_dt)
            sp = effective_spread_price(pos.symbol, bar_sp, self.profile, cfg.costs)
            slip = slippage_per_side_price(pos.symbol, sp, cfg.costs, is_weekend_gap=wk_gap)

            hit_reason: str | None = None
            hit_mid: float | None = None

            if pos.side == Side.LONG:
                if b_open <= pos.stop_price:
                    hit_reason = "stop_gap" if wk_gap else "stop"
                    hit_mid = b_open
                elif pos.target_price is not None and b_open >= pos.target_price:
                    hit_reason = "target_gap" if wk_gap else "target"
                    hit_mid = b_open
                elif b_low <= pos.stop_price:
                    hit_reason = "stop"
                    hit_mid = pos.stop_price
                elif pos.target_price is not None and b_high >= pos.target_price:
                    hit_reason = "target"
                    hit_mid = pos.target_price
            else:
                if b_open >= pos.stop_price:
                    hit_reason = "stop_gap" if wk_gap else "stop"
                    hit_mid = b_open
                elif pos.target_price is not None and b_open <= pos.target_price:
                    hit_reason = "target_gap" if wk_gap else "target"
                    hit_mid = b_open
                elif b_high >= pos.stop_price:
                    hit_reason = "stop"
                    hit_mid = pos.stop_price
                elif pos.target_price is not None and b_low <= pos.target_price:
                    hit_reason = "target"
                    hit_mid = pos.target_price

            if hit_reason is not None and hit_mid is not None:
                exit_px = apply_exit_fill_price(pos.side, hit_mid, sp, slip)
                held = max(
                    1, self._bar_num - self._pos_entry_bar_count.get(pos.position_id, self._bar_num)
                )
                trade, realized_net = self._close_position(
                    pos=pos,
                    exit_ts=ts_dt,
                    exit_price=exit_px,
                    spread_price=sp,
                    slippage_price=slip,
                    exit_reason=hit_reason,
                    bars_held=held,
                    fx_to_usd=fx_open,
                )
                self.trades.append(trade)
                closed_now.append(trade)
                self.balance_usd += realized_net
                self.open_positions.remove(pos)

        # 5. Update closes at bar t close and record mark-to-market equity
        for sym, b in bar_by_sym.items():
            self._last_close[sym] = float(b.close)
            self._prev_ts_by_sym[sym] = ts_dt
            self._last_processed_ts[sym] = ts_dt

        fx_close = dict(cfg.fx_rates_fallback_to_usd)
        fx_close.update(self._last_close)

        equity_close = self._mark_to_market(self.balance_usd, self.open_positions, fx_close)
        daily_dd, daily_halted = self._dd_tracker.update(ts_dt, equity_close)
        if self._rolling_breaker.enabled:
            self._rolling_halted, self._rolling_window = self._rolling_breaker.update(
                ts_dt, equity_close
            )
        dd_5d = self._dd_5d.update(ts_dt, equity_close)
        dd_20d = self._dd_20d.update(ts_dt, equity_close)

        eq_pt = EquityPoint(
            ts=ts_dt,
            balance_usd=self.balance_usd,
            equity_usd=equity_close,
            open_positions=len(self.open_positions),
            open_risk_usd=sum(p.initial_risk_usd for p in self.open_positions),
            daily_dd_pct=daily_dd,
            halted=daily_halted or self._rolling_halted,
        )
        self.equity_curve.append(eq_pt)

        # 6. Strictly causal signal generation at bar t close -> executes at bar t+1 open
        history_views = {sym: buf.to_view() for sym, buf in self._buffers.items()}
        signals = self.strategy.generate_signals(ts_dt, history_views)
        for sig in signals:
            if sig.symbol not in self._buffers:
                continue
            if entry_block_reasons and sig.direction != 0:
                continue
            buf = self._buffers[sig.symbol]
            n = buf._len
            atr_val = compute_atr(
                buf.high[:n],
                buf.low[:n],
                buf.close[:n],
                period=cfg.risk.atr_period,
            )
            vol_scale = compute_ewma_vol_scale(buf.close[:n], cfg.vol_overlay)
            self.pending_orders.append(
                PendingOrder(
                    signal_ts=ts_dt,
                    symbol=sig.symbol,
                    direction=sig.direction,
                    strength=sig.strength,
                    stop_distance=sig.stop_distance,
                    target_distance=sig.target_distance,
                    atr_at_signal=atr_val,
                    vol_scale=vol_scale,
                    tag=sig.tag,
                    attach_stop=bool(sig.attach_stop),
                )
            )

        self._bar_num += 1

        ledger_rec: dict[str, Any] | None = None
        if record_to_ledger and self.ledger is not None:
            now_utc = datetime.now(UTC)
            tf_spec = get_timeframe_spec(cfg.timeframe)
            next_bar_close = close_dt + timedelta(seconds=tf_spec.duration_seconds)
            ledger_rec = self.ledger.append_decision(
                {
                    "written_at_utc": now_utc.isoformat(),
                    "bar_open_time_utc": ts_dt.isoformat(),
                    "bar_close_time_utc": close_dt.isoformat(),
                    "decision_before_next_bar": now_utc < next_bar_close,
                    "bars": {
                        sym: {
                            "open": b.open,
                            "high": b.high,
                            "low": b.low,
                            "close": b.close,
                            "volume": b.volume,
                        }
                        for sym, b in sorted(bar_by_sym.items())
                    },
                    "balance_usd": round(self.balance_usd, 6),
                    "equity_usd": round(equity_close, 6),
                    "daily_dd_pct": round(daily_dd, 6),
                    "rolling_5d_dd_pct": round(dd_5d, 6),
                    "rolling_20d_dd_pct": round(dd_20d, 6),
                    "daily_halted": daily_halted,
                    "rolling_dd_halted": self._rolling_halted,
                    "decision_action": "NO_TRADE" if entry_block_reasons else "NORMAL",
                    "dq_blocked": any(r.startswith("DQ_") for r in entry_block_reasons),
                    "blocked_reason_codes": list(entry_block_reasons),
                    "open_positions_count": len(self.open_positions),
                    "open_risk_usd": round(eq_pt.open_risk_usd, 6),
                    "signals": [
                        {
                            "symbol": s.symbol,
                            "direction": s.direction,
                            "strength": s.strength,
                            "stop_distance": s.stop_distance,
                            "target_distance": s.target_distance,
                            "tag": s.tag,
                        }
                        for s in signals
                    ],
                    "opened_positions": [
                        {
                            "position_id": p.position_id,
                            "symbol": p.symbol,
                            "side": str(p.side),
                            "lots": p.lots,
                            "entry_price": round(p.entry_price, 6),
                            "stop_price": round(p.stop_price, 6)
                            if math.isfinite(p.stop_price)
                            else None,
                            "initial_risk_usd": round(p.initial_risk_usd, 6),
                            "tag": p.tag,
                        }
                        for p in opened_now
                    ],
                    "closed_trades": [
                        {
                            "position_id": t.position_id,
                            "symbol": t.symbol,
                            "side": str(t.side),
                            "lots": t.lots,
                            "entry_price": round(t.entry_price, 6),
                            "exit_price": round(t.exit_price, 6),
                            "net_pnl_usd": round(t.net_pnl_usd, 6),
                            "swap_usd": round(t.swap_usd, 6),
                            "spread_slippage_cost_usd": round(t.spread_slippage_cost_usd, 6),
                            "exit_reason": t.exit_reason,
                            "bars_held": t.bars_held,
                        }
                        for t in closed_now
                    ],
                    "skipped_orders": [
                        {
                            "symbol": sk.symbol,
                            "direction": sk.direction,
                            "reason": str(sk.reason),
                            "detail": sk.detail,
                        }
                        for sk in skipped_now
                    ],
                }
            )

        return BarDecisionEvent(
            ts=ts_dt,
            close_time=close_dt,
            equity_point=eq_pt,
            rolling_5d_dd_pct=dd_5d,
            rolling_20d_dd_pct=dd_20d,
            signals=tuple(signals),
            opened_positions=tuple(opened_now),
            closed_trades=tuple(closed_now),
            skipped_orders=tuple(skipped_now),
            pending_orders_after=tuple(self.pending_orders),
            ledger_record=ledger_rec,
        )

    def flatten_open_positions(self, *, reason: str = "kill_switch_flatten") -> list[Trade]:
        """Flatten all open paper positions at last known close prices and log to ledger."""
        if not self.open_positions:
            return []
        cfg = self.config
        now_ts = datetime.now(UTC)
        fx_close = dict(cfg.fx_rates_fallback_to_usd)
        fx_close.update(self._last_close)
        closed_now: list[Trade] = []
        for pos in list(self.open_positions):
            px = float(self._last_close.get(pos.symbol, pos.entry_price))
            sp = effective_spread_price(pos.symbol, None, self.profile, cfg.costs)
            slip = slippage_per_side_price(pos.symbol, sp, cfg.costs, is_weekend_gap=False)
            exit_px = apply_exit_fill_price(pos.side, px, sp, slip)
            held = max(
                1,
                self._bar_num - self._pos_entry_bar_count.get(pos.position_id, self._bar_num),
            )
            trade, realized_net = self._close_position(
                pos=pos,
                exit_ts=now_ts,
                exit_price=exit_px,
                spread_price=sp,
                slippage_price=slip,
                exit_reason="kill_switch",
                bars_held=held,
                fx_to_usd=fx_close,
            )
            self.trades.append(trade)
            closed_now.append(trade)
            self.balance_usd += realized_net
            self.open_positions.remove(pos)
        self.pending_orders.clear()
        if self.ledger is not None:
            self.ledger.append_event(
                "kill_switch_flatten",
                {
                    "reason": reason,
                    "balance_usd": round(self.balance_usd, 6),
                    "closed_trades": [
                        {
                            "position_id": t.position_id,
                            "symbol": t.symbol,
                            "side": str(t.side),
                            "lots": t.lots,
                            "entry_price": round(t.entry_price, 6),
                            "exit_price": round(t.exit_price, 6),
                            "net_pnl_usd": round(t.net_pnl_usd, 6),
                            "exit_reason": t.exit_reason,
                        }
                        for t in closed_now
                    ],
                },
            )
        return closed_now

    def to_backtest_result(self, run_id: str = "shadow") -> BacktestResult:
        """Convert accumulated shadow history into an apexbt BacktestResult for parity checks."""
        cfg = self.config
        symbols = sorted(self._buffers.keys())
        metrics = compute_metrics(
            equity_curve=self.equity_curve,
            trades=self.trades,
            skipped=self.skipped,
            initial_equity=cfg.risk.initial_equity_usd,
            bars_per_year=cfg.bars_per_year,
        )
        return BacktestResult(
            run_id=run_id,
            strategy_name=self.strategy.name,
            profile_id=self.profile.profile_id,
            timeframe=cfg.timeframe,
            symbols=symbols,
            params=self.strategy.params(),
            trades=list(self.trades),
            skipped=list(self.skipped),
            equity_curve=list(self.equity_curve),
            metrics=metrics,
            metadata={"mode": "live_shadow"},
        )

    def _mark_to_market(
        self,
        balance_usd: float,
        positions: list[Position],
        fx_to_usd: dict[str, float],
    ) -> float:
        eq = balance_usd
        for pos in positions:
            px = fx_to_usd.get(pos.symbol, pos.entry_price)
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
    ) -> tuple[Trade, float]:
        val_pp = self.profile.value_per_price_unit_per_lot_usd(pos.symbol, fx_to_usd)
        price_diff = (
            (exit_price - pos.entry_price)
            if pos.side == Side.LONG
            else (pos.entry_price - exit_price)
        )
        exit_cost_usd = (0.5 * spread_price + slippage_price) * val_pp * pos.lots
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

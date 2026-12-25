"""Equal-weight (Gate 3C M6) shadow portfolio book for the four pre-registered slots.

Slots (forecast id ``PORTFOLIO_EQW_M6``):
  BTC_T09_H4_STOP3   BTCUSD H4  exness-standard-cent
  XAU_T09_H4         XAUUSD H4  exness-standard-cent
  NZDJPY_SQZ_H4      NZDJPY H4  exness-standard (USDJPY conversion series)
  BTC_ROC_EXITS_H4   BTCUSD H4  exness-standard-cent

Each slot runs its own research strategy (independent shadow state) and its own broker
profile for sizing and costs, but all slots share ONE virtual equity and the owner limits
(1% max risk per trade, 4 concurrent positions, 2% aggregate open risk, 2.5% daily halt)
plus the rolling 5d 4% / 20d 6% breaker (halt new entries only). New entries are sized at
0.5% slot risk of the shared equity.

The per-position mechanics (fills, spread, slippage, swaps, stops, targets, sizing) call the
same apexbt functions as ``ShadowDecisionLoop``; a slot trading alone with 1% risk and the
breaker off reproduces its standalone loop exactly (tested).

Paper only: no orders are placed anywhere.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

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
from apexbt.risk import (
    DailyDrawdownTracker,
    RollingDrawdownBreaker,
    compute_atr,
    compute_ewma_vol_scale,
    evaluate_and_size_order,
    trading_day_key,
)
from apexbt.strategy import Strategy
from apexbt.types import EquityPoint, PendingOrder, Position, Side, Signal, Trade

from apexlive.engine import _LiveSymbolBuffer
from apexlive.feed import FeedBar, get_timeframe_spec
from apexlive.ledger import HashChainLedger


@dataclass
class PortfolioSlot:
    slot_id: str
    symbol: str
    profile: BrokerProfile
    config: BacktestConfig
    strategy: Strategy
    aux_symbols: tuple[str, ...] = ()
    pending: list[PendingOrder] = field(default_factory=list)


@dataclass
class _SlotPos:
    slot_id: str
    pos: Position


class EqualWeightPortfolioBook:
    """Shared-equity multi-slot shadow book (paper only)."""

    def __init__(
        self,
        *,
        slots: list[PortfolioSlot],
        timeframe: str = "H4",
        initial_equity_usd: float = 500.0,
        slot_risk_pct: float = 0.005,
        ledger: HashChainLedger | None = None,
    ) -> None:
        self.slots = {s.slot_id: s for s in slots}
        self.slot_order = [s.slot_id for s in slots]
        self.timeframe = timeframe
        self.initial_equity = float(initial_equity_usd)
        self.slot_risk_pct = float(slot_risk_pct)
        self.ledger = ledger
        base_risk = slots[0].config.risk
        self.max_positions = base_risk.max_concurrent_positions
        self.max_agg_risk_pct = base_risk.max_aggregate_open_risk_pct

        self.balance_usd = float(initial_equity_usd)
        self.positions: list[_SlotPos] = []
        self.trades: list[tuple[str, Trade]] = []
        self.skipped: list[dict[str, Any]] = []
        self.equity_curve: list[EquityPoint] = []
        self._next_pos_id = 1
        self._bar_num = 0
        self._entry_bar: dict[int, int] = {}
        self._dd = DailyDrawdownTracker(
            halt_pct=base_risk.daily_dd_halt_pct,
            reset_hour_utc=base_risk.daily_reset_hour_utc,
        )
        self._breaker = RollingDrawdownBreaker(
            windows=tuple(base_risk.rolling_dd_windows), enabled=True
        )
        self._rolling_halted = False
        self._rolling_window: Any = None
        self._buffers: dict[str, _LiveSymbolBuffer] = {}
        self._last_close: dict[str, float] = {}
        self._prev_ts: dict[str, datetime] = {}
        self._last_ts: dict[str, datetime] = {}
        self.last_rolling = (0.0, 0.0)

    # ------------------------------------------------------------------ helpers
    def last_processed_open_time(self) -> datetime | None:
        prim = [self._last_ts.get(s.symbol) for s in self.slots.values()]
        vals = [t for t in prim if t is not None]
        return max(vals) if vals else None

    def _slot_positions(self, slot_id: str, symbol: str) -> list[_SlotPos]:
        return [p for p in self.positions if p.slot_id == slot_id and p.pos.symbol == symbol]

    def _fx(self, cfg: BacktestConfig, at_open: dict[str, float] | None) -> dict[str, float]:
        fx = dict(cfg.fx_rates_fallback_to_usd)
        fx.update(self._last_close)
        if at_open:
            fx.update(at_open)
        return fx

    def _mtm(self, fx: dict[str, float]) -> float:
        eq = self.balance_usd
        for spos in self.positions:
            slot = self.slots[spos.slot_id]
            pos = spos.pos
            px = fx.get(pos.symbol, pos.entry_price)
            try:
                val_pp = slot.profile.value_per_price_unit_per_lot_usd(pos.symbol, fx)
            except BrokerSpecError:
                continue
            delta = (px - pos.entry_price) if pos.side == Side.LONG else (pos.entry_price - px)
            eq += delta * val_pp * pos.lots
        return eq

    def _close(
        self,
        spos: _SlotPos,
        *,
        exit_ts: datetime,
        exit_price: float,
        spread_price: float,
        slippage_price: float,
        exit_reason: str,
        fx: dict[str, float],
    ) -> tuple[Trade, float]:
        slot = self.slots[spos.slot_id]
        pos = spos.pos
        held = max(1, self._bar_num - self._entry_bar.get(pos.position_id, self._bar_num))
        val_pp = slot.profile.value_per_price_unit_per_lot_usd(pos.symbol, fx)
        diff = (
            (exit_price - pos.entry_price)
            if pos.side == Side.LONG
            else (pos.entry_price - exit_price)
        )
        exit_cost = (0.5 * spread_price + slippage_price) * val_pp * pos.lots
        net_before = diff * val_pp * pos.lots
        comm = round_trip_commission_usd(pos.symbol, pos.lots, slot.profile, slot.config.costs)
        realized = net_before - comm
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
            gross_pnl_usd=net_before + pos.entry_cost_usd + exit_cost,
            spread_slippage_cost_usd=pos.entry_cost_usd + exit_cost,
            commission_usd=comm,
            swap_usd=pos.accumulated_swap_usd,
            net_pnl_usd=realized + pos.accumulated_swap_usd,
            exit_reason=exit_reason,
            bars_held=held,
            tag=pos.tag,
        )
        return trade, realized

    def _append_bar(self, bar: FeedBar) -> None:
        sym = bar.symbol.upper()
        prev = self._last_ts.get(sym)
        if prev is not None and bar.open_time <= prev:
            return
        self._buffers.setdefault(sym, _LiveSymbolBuffer()).append(bar)
        self._last_ts[sym] = bar.open_time

    def ingest_context_bar(self, bar: FeedBar) -> None:
        """Store a conversion-only bar (e.g. USDJPY for NZDJPY) without any decision."""
        sym = bar.symbol.upper()
        prev = self._last_ts.get(sym)
        if prev is not None and bar.open_time <= prev:
            return
        self._append_bar(bar)
        self._last_close[sym] = float(bar.close)
        self._prev_ts[sym] = bar.open_time

    def warmup(self, bars: list[FeedBar]) -> None:
        """Warm slot strategy states on historical bars without trading or logging."""
        ts = bars[0].open_time
        for b in bars:
            self._append_bar(b)
        views = {s: b.to_view() for s, b in self._buffers.items()}
        present = {b.symbol.upper() for b in bars}
        for slot in self.slots.values():
            if slot.symbol in present:
                slot.strategy.generate_signals(ts, self._slot_view(slot, views))
        for b in bars:
            sym = b.symbol.upper()
            self._last_close[sym] = float(b.close)
            self._prev_ts[sym] = b.open_time

    def _slot_view(self, slot: PortfolioSlot, views: dict[str, Any]) -> dict[str, Any]:
        keep = {slot.symbol, *slot.aux_symbols}
        return {k: v for k, v in views.items() if k in keep}

    # ------------------------------------------------------------------ main step
    def on_bars(self, bars: list[FeedBar], *, record_to_ledger: bool = True) -> dict[str, Any]:
        """Process one H4 timestamp slice (bars of the traded symbols sharing open_time)."""
        if not bars:
            raise ValueError("bars must not be empty")
        ts_dt = bars[0].open_time.astimezone(UTC)
        close_dt = max(b.close_time.astimezone(UTC) for b in bars)
        bar_by_sym: dict[str, FeedBar] = {}
        for b in bars:
            if b.open_time.astimezone(UTC) != ts_dt:
                raise ValueError("slice bars must share open_time")
            sym = b.symbol.upper()
            prev = self._last_ts.get(sym)
            if prev is not None and ts_dt <= prev:
                raise ValueError(f"Non-monotonic bar for {sym} at {ts_dt.isoformat()}")
            self._buffers.setdefault(sym, _LiveSymbolBuffer()).append(b)
            bar_by_sym[sym] = b

        opened_now: list[tuple[str, Position]] = []
        closed_now: list[tuple[str, Trade]] = []
        skipped_now: list[dict[str, Any]] = []
        fx_open_prices = {s: float(b.open) for s, b in bar_by_sym.items()}

        # 1. Swaps
        swap_day = trading_day_key(
            ts_dt, self.slots[self.slot_order[0]].config.costs.swap_rollover_hour_utc
        )
        for spos in self.positions:
            slot = self.slots[spos.slot_id]
            cfg = slot.config
            pos = spos.pos
            swap_day = trading_day_key(ts_dt, cfg.costs.swap_rollover_hour_utc)
            if pos.last_swap_date is not None and pos.last_swap_date != swap_day:
                fx_open = self._fx(cfg, fx_open_prices)
                mid_px = fx_open.get(pos.symbol, pos.entry_price)
                try:
                    val_pp = slot.profile.value_per_price_unit_per_lot_usd(pos.symbol, fx_open)
                except BrokerSpecError:
                    val_pp = 0.0
                sw = daily_swap_usd(
                    symbol=pos.symbol,
                    side=pos.side,
                    lots=pos.lots,
                    mid_price=mid_px,
                    val_per_price_per_lot_usd=val_pp,
                    rollover_ts=ts_dt,
                    profile=slot.profile,
                    cost_cfg=cfg.costs,
                )
                pos.accumulated_swap_usd += sw
                self.balance_usd += sw
            pos.last_swap_date = swap_day

        # 2. Daily DD + rolling breaker at bar open
        ref_cfg = self.slots[self.slot_order[0]].config
        mtm_open = self._mtm(self._fx(ref_cfg, fx_open_prices))
        _, daily_halted = self._dd.update(ts_dt, mtm_open)
        self._rolling_halted, self._rolling_window = self._breaker.update(ts_dt, mtm_open)

        # 3. Execute pending orders per slot (fixed slot order)
        for slot_id in self.slot_order:
            slot = self.slots[slot_id]
            cfg = slot.config
            remaining: list[PendingOrder] = []
            for order in slot.pending:
                b_opt = bar_by_sym.get(order.symbol)
                if b_opt is None:
                    remaining.append(order)
                    continue
                bar_open = float(b_opt.open)
                bar_sp = (
                    b_opt.spread
                    if (b_opt.spread is not None and math.isfinite(b_opt.spread))
                    else None
                )
                wk_gap = is_weekend_gap_bar(self._prev_ts.get(order.symbol), ts_dt)
                spr = effective_spread_price(order.symbol, bar_sp, slot.profile, cfg.costs)
                slip = slippage_per_side_price(order.symbol, spr, cfg.costs, is_weekend_gap=wk_gap)
                fx_open = self._fx(cfg, fx_open_prices)

                for spos in list(self._slot_positions(slot_id, order.symbol)):
                    pos = spos.pos
                    want_close = (order.direction == 0 and cfg.close_on_flat_signal) or (
                        order.direction != 0
                        and cfg.close_on_opposite_signal
                        and (
                            (pos.side == Side.LONG and order.direction < 0)
                            or (pos.side == Side.SHORT and order.direction > 0)
                        )
                    )
                    if want_close:
                        exit_px = apply_exit_fill_price(pos.side, bar_open, spr, slip)
                        trade, realized = self._close(
                            spos,
                            exit_ts=ts_dt,
                            exit_price=exit_px,
                            spread_price=spr,
                            slippage_price=slip,
                            exit_reason="signal",
                            fx=fx_open,
                        )
                        self.trades.append((slot_id, trade))
                        closed_now.append((slot_id, trade))
                        self.balance_usd += realized
                        self.positions.remove(spos)

                if order.direction == 0:
                    continue
                if not cfg.allow_multiple_positions_per_symbol and self._slot_positions(
                    slot_id, order.symbol
                ):
                    continue

                live_equity = self._mtm(self._fx(cfg, fx_open_prices))
                _, daily_halted = self._dd.update(ts_dt, live_equity)

                slot_risk = replace(
                    cfg.risk,
                    risk_per_trade_pct=self.slot_risk_pct,
                    initial_equity_usd=self.initial_equity,
                )
                decision = evaluate_and_size_order(
                    symbol=order.symbol,
                    equity_usd=live_equity,
                    open_positions=[p.pos for p in self.positions],
                    daily_halted=daily_halted,
                    atr=order.atr_at_signal,
                    stop_distance=order.stop_distance,
                    target_distance=order.target_distance,
                    strength=order.strength,
                    vol_scale=order.vol_scale,
                    bar_spread=bar_sp,
                    fx_to_usd=fx_open,
                    profile=slot.profile,
                    risk_cfg=slot_risk,
                    cost_cfg=cfg.costs,
                    rolling_halt_window=(self._rolling_window if self._rolling_halted else None),
                )
                if not decision.approved:
                    sk = {
                        "slot": slot_id,
                        "symbol": order.symbol,
                        "direction": order.direction,
                        "reason": str(decision.skip_reason),
                        "detail": decision.detail,
                    }
                    self.skipped.append(sk)
                    skipped_now.append(sk)
                    continue

                side = Side.LONG if order.direction > 0 else Side.SHORT
                entry_px = apply_entry_fill_price(side, bar_open, spr, slip)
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
                val_pp = slot.profile.value_per_price_unit_per_lot_usd(order.symbol, fx_open)
                entry_cost = (0.5 * spr + slip) * val_pp * decision.lots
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
                    entry_cost_usd=entry_cost,
                    last_swap_date=swap_day,
                    tag=order.tag,
                )
                self.positions.append(_SlotPos(slot_id, pos))
                opened_now.append((slot_id, pos))
                self._entry_bar[self._next_pos_id] = self._bar_num
                self._next_pos_id += 1
            slot.pending = remaining

        # 4. Stops / targets
        for spos in list(self.positions):
            slot = self.slots[spos.slot_id]
            cfg = slot.config
            pos = spos.pos
            b_opt = bar_by_sym.get(pos.symbol)
            if b_opt is None:
                continue
            b_open, b_high, b_low = float(b_opt.open), float(b_opt.high), float(b_opt.low)
            bar_sp = (
                b_opt.spread if (b_opt.spread is not None and math.isfinite(b_opt.spread)) else None
            )
            wk_gap = is_weekend_gap_bar(self._prev_ts.get(pos.symbol), ts_dt)
            spr = effective_spread_price(pos.symbol, bar_sp, slot.profile, cfg.costs)
            slip = slippage_per_side_price(pos.symbol, spr, cfg.costs, is_weekend_gap=wk_gap)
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
                exit_px = apply_exit_fill_price(pos.side, hit_mid, spr, slip)
                trade, realized = self._close(
                    spos,
                    exit_ts=ts_dt,
                    exit_price=exit_px,
                    spread_price=spr,
                    slippage_price=slip,
                    exit_reason=hit_reason,
                    fx=self._fx(cfg, fx_open_prices),
                )
                self.trades.append((spos.slot_id, trade))
                closed_now.append((spos.slot_id, trade))
                self.balance_usd += realized
                self.positions.remove(spos)

        # 5. Mark to market at close
        for sym, b in bar_by_sym.items():
            self._last_close[sym] = float(b.close)
            self._prev_ts[sym] = ts_dt
            self._last_ts[sym] = ts_dt
        equity_close = self._mtm(self._fx(ref_cfg, None))
        daily_dd, daily_halted = self._dd.update(ts_dt, equity_close)
        self._rolling_halted, self._rolling_window = self._breaker.update(ts_dt, equity_close)
        dd5 = float(self._breaker.drawdowns.get(5, 0.0))
        dd20 = float(self._breaker.drawdowns.get(20, 0.0))
        self.last_rolling = (dd5, dd20)
        eq_pt = EquityPoint(
            ts=ts_dt,
            balance_usd=self.balance_usd,
            equity_usd=equity_close,
            open_positions=len(self.positions),
            open_risk_usd=sum(p.pos.initial_risk_usd for p in self.positions),
            daily_dd_pct=daily_dd,
            halted=daily_halted or self._rolling_halted,
        )
        self.equity_curve.append(eq_pt)

        # 6. Signals per slot at close
        views = {s: b.to_view() for s, b in self._buffers.items()}
        signals_now: list[tuple[str, Signal]] = []
        for slot_id in self.slot_order:
            slot = self.slots[slot_id]
            if slot.symbol not in bar_by_sym:
                continue
            sigs = slot.strategy.generate_signals(ts_dt, self._slot_view(slot, views))
            buf = self._buffers[slot.symbol]
            n = buf._len
            for sig in sigs:
                if sig.symbol != slot.symbol:
                    continue
                signals_now.append((slot_id, sig))
                atr_val = compute_atr(
                    buf.high[:n], buf.low[:n], buf.close[:n], period=slot.config.risk.atr_period
                )
                vol_scale = compute_ewma_vol_scale(buf.close[:n], slot.config.vol_overlay)
                slot.pending.append(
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

        record: dict[str, Any] | None = None
        if record_to_ledger and self.ledger is not None:
            now_utc = datetime.now(UTC)
            tf_spec = get_timeframe_spec(self.timeframe)
            next_close = close_dt + timedelta(seconds=tf_spec.duration_seconds)
            record = self.ledger.append_decision(
                {
                    "written_at_utc": now_utc.isoformat(),
                    "bar_open_time_utc": ts_dt.isoformat(),
                    "bar_close_time_utc": close_dt.isoformat(),
                    "decision_before_next_bar": now_utc < next_close,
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
                    "rolling_5d_dd_pct": round(dd5, 6),
                    "rolling_20d_dd_pct": round(dd20, 6),
                    "daily_halted": daily_halted,
                    "rolling_breaker_halted": self._rolling_halted,
                    "open_positions_count": len(self.positions),
                    "open_risk_usd": round(eq_pt.open_risk_usd, 6),
                    "open_positions_by_slot": {
                        sid: sum(1 for p in self.positions if p.slot_id == sid)
                        for sid in self.slot_order
                    },
                    "signals": [
                        {
                            "slot": sid,
                            "symbol": s.symbol,
                            "direction": s.direction,
                            "strength": s.strength,
                            "stop_distance": s.stop_distance,
                            "target_distance": s.target_distance,
                            "tag": s.tag,
                        }
                        for sid, s in signals_now
                    ],
                    "opened_positions": [
                        {
                            "slot": sid,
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
                        for sid, p in opened_now
                    ],
                    "closed_trades": [
                        {
                            "slot": sid,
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
                        for sid, t in closed_now
                    ],
                    "skipped_orders": skipped_now,
                }
            )
        return {
            "ts": ts_dt,
            "equity_usd": equity_close,
            "record": record,
            "opened": opened_now,
            "closed": closed_now,
        }

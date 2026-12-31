"""Adapter connecting `apex.trade_management` policies to the Gate 3 `apexbt` engine.

Ensures research evaluation runs the EXACT SAME `TradeManagementPolicy` and
`ModificationRiskGate` code as production/simulation, while remaining strictly
causal (decisions at bar t close apply at bar t+1 open) and default-OFF in
`BacktestEngine.run`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Protocol

from apex.domain import Bar, Side, Timeframe
from apex.domain.trade_management_modification import ModificationRiskEvaluator
from apex.trade_management.policy import TradeManagementPolicy
from apex.trade_management.protection import ModificationRiskGate
from apex.trade_management.state_machine import PositionStateMachine
from apex.trade_management.types import (
    BrokerPositionView,
    BrokerSpecView,
    EconomicCalendarProvider,
    ManagedPosition,
    ManagementAction,
    ManagementContext,
    ManagementProposal,
    MarketView,
    ProtectionStatus,
    QuoteView,
)

__all__ = ["ApexBtTradeManagementHook", "QueuedModification"]


class _BtPositionLike(Protocol):
    @property
    def position_id(self) -> int: ...
    @property
    def symbol(self) -> str: ...
    @property
    def side(self) -> object: ...
    @property
    def lots(self) -> float: ...
    @property
    def entry_ts(self) -> datetime: ...
    @property
    def entry_price(self) -> float: ...
    @property
    def stop_price(self) -> float: ...
    @property
    def target_price(self) -> float | None: ...
    @property
    def tag(self) -> str: ...


class _BtArrayLike(Protocol):
    @property
    def ts_ns(self) -> Sequence[int]: ...
    @property
    def open(self) -> Sequence[float]: ...
    @property
    def high(self) -> Sequence[float]: ...
    @property
    def low(self) -> Sequence[float]: ...
    @property
    def close(self) -> Sequence[float]: ...
    @property
    def volume(self) -> Sequence[float]: ...
    @property
    def spread(self) -> Sequence[float]: ...


class _BtProfileLike(Protocol):
    @property
    def symbols(self) -> Mapping[str, object]: ...


@dataclass(frozen=True, slots=True)
class QueuedModification:
    """Approved modification scheduled at bar t close to apply at bar t+1 open."""

    position_id: int
    proposal: ManagementProposal


class ApexBtTradeManagementHook:
    """Hook passed to `BacktestEngine.run(..., trade_management_hook=...)`."""

    def __init__(
        self,
        policy: TradeManagementPolicy,
        *,
        risk_gate: ModificationRiskEvaluator | None = None,
        event_calendar: EconomicCalendarProvider | None = None,
        max_history_bars: int = 100,
    ) -> None:
        self._policy = policy
        self._risk_gate: ModificationRiskEvaluator = (
            risk_gate if risk_gate is not None else ModificationRiskGate()
        )
        self._calendar = event_calendar
        self._max_history = max_history_bars
        self._sm = PositionStateMachine()
        self._managed: dict[int, ManagedPosition] = {}
        self._queued: list[QueuedModification] = []
        self._applied_proposals: list[ManagementProposal] = []

    @property
    def applied_proposals(self) -> tuple[ManagementProposal, ...]:
        """All proposals approved and applied during the backtest run."""
        return tuple(self._applied_proposals)

    def pop_queued_for_open(self) -> list[QueuedModification]:
        """Return and clear modifications scheduled for the current bar open."""
        items = list(self._queued)
        self._queued.clear()
        return items

    def record_applied(self, proposal: ManagementProposal) -> None:
        """Record a proposal that was applied at bar open."""
        self._applied_proposals.append(proposal)

    def on_bar_close(
        self,
        *,
        ts_dt: datetime,
        open_positions: Sequence[_BtPositionLike],
        arrays: Mapping[str, _BtArrayLike],
        last_seen_idx: dict[str, int],
        profile: _BtProfileLike,
        atr_period: int,
        daily_halted: bool,
    ) -> None:
        """Evaluate `policy` causally at bar t close and queue approved proposals."""
        active_ids = {int(p.position_id) for p in open_positions}
        for stale_id in list(self._managed):
            if stale_id not in active_ids:
                del self._managed[stale_id]

        for pos in open_positions:
            pid = int(pos.position_id)
            sym = str(pos.symbol)
            if sym not in arrays or sym not in last_seen_idx:
                continue
            arr = arrays[sym]
            end = last_seen_idx[sym] + 1
            start = max(0, end - self._max_history)

            closed_bars: list[Bar] = []
            for i in range(start, end):
                bar_ts = datetime.fromtimestamp(int(arr.ts_ns[i]) / 1e9, tz=UTC)
                sp_raw = float(arr.spread[i])
                closed_bars.append(
                    Bar(
                        symbol=sym,
                        timeframe=Timeframe.H4,
                        timestamp=bar_ts,
                        open=float(arr.open[i]),
                        high=float(arr.high[i]),
                        low=float(arr.low[i]),
                        close=float(arr.close[i]),
                        volume=max(0.0, float(arr.volume[i])),
                        spread=sp_raw if math.isfinite(sp_raw) else None,
                    )
                )

            if not closed_bars:
                continue

            # Causal ATR over closed bars <= t
            atr = self._compute_simple_atr(closed_bars, atr_period)
            last_bar = closed_bars[-1]
            half_sp = (last_bar.spread or 0.0) * 0.5
            quote = QuoteView(
                bid=last_bar.close - half_sp,
                ask=last_bar.close + half_sp,
                ts=ts_dt,
            )
            spec = self._spec_from_profile(profile, sym)
            side_str = str(getattr(pos.side, "value", pos.side))
            side = Side.LONG if side_str == "LONG" else Side.SHORT

            managed = self._managed.get(pid)
            if managed is None:
                if not math.isfinite(float(pos.stop_price)):
                    continue
                managed, _ = self._sm.create_initial(
                    position_id=str(pid),
                    strategy_id=str(getattr(pos, "tag", "") or "apexbt"),
                    symbol=sym,
                    side=side,
                    lots=float(pos.lots),
                    entry_price=float(pos.entry_price),
                    initial_stop=float(pos.stop_price),
                    initial_target=(
                        None if pos.target_price is None else float(pos.target_price)
                    ),
                    opened_at=pos.entry_ts,
                )
            # Sync broker truth snapshot (in backtest, current pos is confirmed truth)
            broker_view = BrokerPositionView(
                position_id=str(pid),
                symbol=sym,
                side=side,
                lots=float(pos.lots),
                entry_price=float(pos.entry_price),
                stop_price=(
                    float(pos.stop_price)
                    if math.isfinite(float(pos.stop_price))
                    else None
                ),
                target_price=(
                    None if pos.target_price is None else float(pos.target_price)
                ),
                ts=ts_dt,
            )
            managed, _ = self._sm.on_broker_snapshot(
                managed,
                broker_view,
                ProtectionStatus.PROTECTED,
                ts_dt,
                tick_size=spec.tick_size,
            )
            managed = self._sm.update_bar_extremes(managed, last_bar)
            self._managed[pid] = managed

            ctx = ManagementContext(
                position=managed,
                market=MarketView(
                    closed_bars=tuple(closed_bars),
                    atr=atr,
                    bar_index=end - 1,
                ),
                quote=quote,
                spec=spec,
                now=ts_dt,
                daily_loss_limit_reached=daily_halted,
                event_calendar=self._calendar,
            )
            proposals = self._policy.evaluate(ctx)
            for prop in proposals:
                dec = self._risk_gate.evaluate_modification(
                    prop,
                    managed,
                    quote,
                    spec,
                    ts_dt,
                    daily_loss_limit_reached=daily_halted,
                )
                if dec.is_approved and self._risk_gate.verify_signature(dec):
                    approved_prop = replace(
                        prop,
                        requested_stop=dec.approved_stop
                        if prop.action is ManagementAction.MOVE_STOP
                        else prop.requested_stop,
                        requested_target=dec.approved_target
                        if prop.action is ManagementAction.MOVE_TARGET
                        else prop.requested_target,
                        close_lots=dec.approved_close_lots
                        if prop.action
                        in (ManagementAction.PARTIAL_CLOSE, ManagementAction.CLOSE)
                        else prop.close_lots,
                    )
                    self._queued.append(
                        QueuedModification(position_id=pid, proposal=approved_prop)
                    )

    @staticmethod
    def _compute_simple_atr(bars: list[Bar], period: int) -> float:
        if len(bars) < 2:
            return bars[-1].high - bars[-1].low if bars else 0.0
        trs: list[float] = []
        for i in range(1, len(bars)):
            b = bars[i]
            pc = bars[i - 1].close
            trs.append(max(b.high - b.low, abs(b.high - pc), abs(b.low - pc)))
        window = trs[-max(1, period) :]
        return sum(window) / len(window)

    @staticmethod
    def _spec_from_profile(profile: _BtProfileLike, symbol: str) -> BrokerSpecView:
        sym_spec = profile.symbols.get(symbol)
        if sym_spec is None:
            return BrokerSpecView(tick_size=1e-5, digits=5)
        digits = int(getattr(sym_spec, "digits", 5) or 5)
        point = float(
            getattr(sym_spec, "tick_size", None)
            or getattr(sym_spec, "point_size", None)
            or getattr(sym_spec, "point", None)
            or (10.0 ** (-digits))
        )
        stops_pts = float(
            getattr(sym_spec, "stops_level", None)
            or getattr(sym_spec, "stops_level_points", 0)
            or 0
        )
        freeze_pts = float(
            getattr(sym_spec, "freeze_level", None)
            or getattr(sym_spec, "freeze_level_points", 0)
            or 0
        )
        min_lot = float(
            getattr(sym_spec, "volume_min", None)
            or getattr(sym_spec, "min_lot", 0.01)
            or 0.01
        )
        lot_step = float(
            getattr(sym_spec, "volume_step", None)
            or getattr(sym_spec, "lot_step", 0.01)
            or 0.01
        )
        return BrokerSpecView(
            tick_size=max(point, 1e-9),
            digits=max(0, digits),
            stops_level_price=max(0.0, stops_pts * point),
            freeze_level_price=max(0.0, freeze_pts * point),
            min_lot=max(min_lot, 1e-6),
            lot_step=max(lot_step, 1e-6),
        )

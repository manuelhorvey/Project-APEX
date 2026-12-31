"""LocalSimulatedBrokerAdapter implementing apex.execution.SimulatedBrokerAdapter.

Provides a deterministic, in-process simulated broker backed by an
`ExecutionSimulator` for Wave 2 OMS integration, WP-10 simulation studies,
and reconciliation testing. Never contacts any real or demo broker.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime

from apex.domain import (
    BrokerError,
    Fill,
    Order,
    OrderStatus,
    Position,
    Side,
)
from apex.observability import MetricsRegistry, get_logger
from apex.simulation.interfaces import ExecutionSimulator, SimulationResult
from apex.simulation.simulator import RealisticExecutionSimulator

__all__ = [
    "LocalSimulatedBrokerAdapter",
]

_LOGGER = get_logger("apex.simulation.broker_adapter")


class LocalSimulatedBrokerAdapter:
    """In-process simulated broker adapter implementing `SimulatedBrokerAdapter`."""

    def __init__(
        self,
        simulator: ExecutionSimulator | None = None,
        *,
        initial_equity_usd: float = 500.0,
        metrics: MetricsRegistry | None = None,
        defer_fills: bool = False,
    ) -> None:
        self._simulator: ExecutionSimulator = (
            simulator if simulator is not None else RealisticExecutionSimulator()
        )
        self._metrics = metrics if metrics is not None else MetricsRegistry()
        self._equity_usd = initial_equity_usd
        self._defer_fills: bool = defer_fills
        self._bars_by_symbol: dict[str, tuple[object, ...]] = {}
        self._market_bars: dict[str, list[object]] = {}
        self._orders: dict[str, Order] = {}
        self._pending_order_ids: list[str] = []
        self._pending_order_bar_ts: dict[str, datetime | None] = {}
        self._fills: dict[str, list[Fill]] = {}
        self._positions: dict[str, Position] = {}
        self._last_results: dict[str, SimulationResult] = {}
        self._fx_rates: dict[str, float] = {"USD": 1.0}
        self._contract_size_by_symbol: dict[str, float] = {}
        self._quote_ccy_by_symbol: dict[str, str] = {}
        self.fail_next_submit: bool = False
        self.fail_next_stop_modify: bool = False

    @property
    def equity_usd(self) -> float:
        """Current simulated account equity in USD."""
        return self._equity_usd

    def set_market_bars(self, symbol: str, bars: Sequence[object]) -> None:
        """Provide the sequence of upcoming `Bar` objects for `symbol`."""
        self._market_bars[symbol] = list(bars)

    def set_fx_rates(self, fx_rates: Mapping[str, float]) -> None:
        """Update quote-to-USD conversion rates used for PnL and fill costs."""
        self._fx_rates = {
            "USD": 1.0,
            **{k.upper(): float(v) for k, v in fx_rates.items()},
        }

    def set_symbol_economics(
        self,
        symbol: str,
        *,
        contract_size: float,
        quote_currency: str,
    ) -> None:
        """Register contract size and quote currency for realised-PnL booking."""
        key = symbol.upper()
        self._contract_size_by_symbol[key] = float(contract_size)
        self._quote_ccy_by_symbol[key] = quote_currency.upper()

    def last_simulation_result(self, order_id: str) -> SimulationResult | None:
        """Return the last `SimulationResult` produced for `order_id`."""
        return self._last_results.get(order_id)

    def submit_order(self, order: Order) -> Order:
        """Simulate submission of `order` against queued bars for `order.symbol`."""
        from apex.domain import Bar

        if self.fail_next_submit:
            self.fail_next_submit = False
            msg = f"Injected broker submit failure for {order.order_id!r}"
            raise BrokerError(msg)

        raw_bars = self._market_bars.get(order.symbol, [])
        typed_bars = [b for b in raw_bars if isinstance(b, Bar)]

        if self._defer_fills:
            submitted = replace(order, status=OrderStatus.SUBMITTED)
            bar_ts = typed_bars[-1].timestamp.astimezone(UTC) if typed_bars else None
            self._orders[order.order_id] = submitted
            if order.order_id not in self._pending_order_ids:
                self._pending_order_ids.append(order.order_id)
            self._pending_order_bar_ts[order.order_id] = bar_ts
            self._metrics.inc("sim_broker.orders.submitted")
            _LOGGER.debug(
                "Simulated order queued for next-bar execution",
                extra={
                    "order_id": order.order_id,
                    "symbol": order.symbol,
                    "submitted_bar_ts": bar_ts.isoformat() if bar_ts else None,
                },
            )
            return submitted

        result = self._simulator.simulate_order(order, typed_bars)
        self._last_results[order.order_id] = result
        self._orders[order.order_id] = result.order

        if result.fills:
            self._fills[order.order_id] = list(result.fills)
            for fill in result.fills:
                self._apply_fill_to_position(result.order, fill)
                self._equity_usd -= fill.commission_usd + fill.slippage_usd

        self._metrics.inc("sim_broker.orders.submitted")
        _LOGGER.debug(
            "Simulated order processed",
            extra={
                "order_id": order.order_id,
                "status": result.order.status.value,
                "fills": len(result.fills),
                "rejected_reason": result.rejected_reason,
            },
        )
        return result.order

    def rehydrate_pending_order(self, order: Order) -> None:
        """Restore a persisted order into the simulated broker queue."""
        self._orders[order.order_id] = order
        terminal = {OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED}
        if (
            self._defer_fills
            and order.status not in terminal
            and order.order_id not in self._pending_order_ids
        ):
            self._pending_order_ids.append(order.order_id)
            self._pending_order_bar_ts[order.order_id] = None

    def process_pending_orders(
        self, symbol: str, bars: Sequence[object]
    ) -> tuple[tuple[Order, tuple[Fill, ...]], ...]:
        """Simulate pending orders for `symbol` against newly arrived bars."""
        from apex.domain import Bar

        if not self._pending_order_ids:
            return ()
        typed_bars = [b for b in bars if isinstance(b, Bar)]
        if not typed_bars:
            return ()

        sym = symbol.upper()
        terminal = {OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED}
        processed: list[tuple[Order, tuple[Fill, ...]]] = []

        for order_id in list(self._pending_order_ids):
            order = self._orders.get(order_id)
            if order is None or order.status in terminal:
                self._pending_order_ids.remove(order_id)
                self._pending_order_bar_ts.pop(order_id, None)
                continue
            if order.symbol.upper() != sym:
                continue

            submitted_ts = self._pending_order_bar_ts.get(order_id)
            eligible_bars = [
                b
                for b in typed_bars
                if submitted_ts is None or b.timestamp.astimezone(UTC) > submitted_ts
            ]
            if not eligible_bars:
                continue

            result = self._simulator.simulate_order(order, eligible_bars)
            self._last_results[order.order_id] = result
            self._orders[order.order_id] = result.order

            if result.fills:
                self._fills[order.order_id] = list(result.fills)
                for fill in result.fills:
                    self._apply_fill_to_position(result.order, fill)
                    self._equity_usd -= fill.commission_usd + fill.slippage_usd

            if result.order.status in terminal:
                self._pending_order_ids.remove(order_id)
                self._pending_order_bar_ts.pop(order_id, None)

            processed.append((result.order, tuple(result.fills)))

        return tuple(processed)

    def modify_position_stop(self, symbol: str, stop_price: float) -> Position:
        """Modify the simulated broker stop for `symbol` or raise `BrokerError`."""
        if self.fail_next_stop_modify:
            self.fail_next_stop_modify = False
            msg = f"Injected broker stop-modify failure for {symbol!r}"
            raise BrokerError(msg)
        pos = self._positions.get(symbol)
        if pos is None:
            msg = f"Simulated broker has no open position for {symbol!r}"
            raise BrokerError(msg)
        if not math.isfinite(stop_price) or stop_price <= 0.0:
            msg = f"Invalid stop_price {stop_price} for {symbol!r}"
            raise BrokerError(msg)
        updated = replace(pos, stop_price=stop_price)
        self._positions[symbol] = updated
        return updated

    def cancel_order(self, order_id: str) -> Order:
        """Cancel a simulated order if it is not already terminal."""
        if order_id not in self._orders:
            msg = f"Simulated broker has no order {order_id!r}"
            raise BrokerError(msg)
        order = self._orders[order_id]
        if order.status in (
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
        ):
            msg = f"Cannot cancel order {order_id!r} in status {order.status.value}"
            raise BrokerError(msg)
        cancelled = replace(order, status=OrderStatus.CANCELLED)
        self._orders[order_id] = cancelled
        if order_id in self._pending_order_ids:
            self._pending_order_ids.remove(order_id)
        self._pending_order_bar_ts.pop(order_id, None)
        self._metrics.inc("sim_broker.orders.cancelled")
        return cancelled

    def fetch_fills(self, order_id: str) -> Sequence[Fill]:
        """Return all fills generated for `order_id`."""
        return tuple(self._fills.get(order_id, ()))

    def fetch_open_positions(self) -> Sequence[Position]:
        """Return currently open simulated positions."""
        return tuple(self._positions.values())

    def fetch_open_orders(self) -> Sequence[Order]:
        """Return currently non-terminal simulated orders."""
        terminal = {OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED}
        return tuple(o for o in self._orders.values() if o.status not in terminal)

    def realised_pnl_usd(
        self,
        position: Position,
        *,
        exit_price: float,
        lots: float,
    ) -> float:
        """Convert a closed-lot price move into USD realised PnL."""
        price_diff = (
            (exit_price - position.entry_price)
            if position.side is Side.LONG
            else (position.entry_price - exit_price)
        )
        symbol = position.symbol.upper()
        contract = self._contract_size_by_symbol.get(symbol, 1.0)
        quote = self._quote_ccy_by_symbol.get(symbol, "USD")
        quote_to_usd = _quote_to_usd(quote, self._fx_rates)
        return price_diff * lots * contract * quote_to_usd

    def _apply_fill_to_position(self, order: Order, fill: Fill) -> None:
        existing = self._positions.get(fill.symbol)
        stop_price = (
            order.stop_price if order.stop_price is not None else fill.fill_price
        )
        signal_id = fill.signal_id or order.signal_id
        intent_id = fill.intent_id or order.intent_id
        risk_decision_id = fill.risk_decision_id or order.risk_decision_id
        portfolio_weight = fill.portfolio_weight or order.portfolio_weight
        strategy_id = order.strategy_id
        if existing is None:
            self._positions[fill.symbol] = Position(
                position_id=f"sim-pos-{fill.symbol}",
                strategy_id=strategy_id,
                symbol=fill.symbol,
                side=fill.side,
                lots=round(fill.lots, 8),
                entry_price=fill.fill_price,
                opened_at=fill.filled_at,
                stop_price=stop_price,
                target_price=order.target_price,
                signal_id=signal_id,
                intent_id=intent_id,
                risk_decision_id=risk_decision_id,
                fill_id=fill.fill_id,
                portfolio_weight=portfolio_weight,
            )
            return

        if existing.side is fill.side:
            new_lots = round(existing.lots + fill.lots, 8)
            avg_price = (
                existing.entry_price * existing.lots + fill.fill_price * fill.lots
            ) / new_lots
            self._positions[fill.symbol] = replace(
                existing,
                lots=new_lots,
                entry_price=avg_price,
                stop_price=stop_price,
            )
            return

        closed_lots = min(existing.lots, fill.lots)
        pnl_usd = self.realised_pnl_usd(
            existing, exit_price=fill.fill_price, lots=closed_lots
        )
        self._equity_usd += pnl_usd

        diff = round(existing.lots - fill.lots, 8)
        if abs(diff) <= 1e-9:
            del self._positions[fill.symbol]
        elif diff > 0.0:
            self._positions[fill.symbol] = replace(existing, lots=diff)
        else:
            flipped_side = Side.LONG if fill.side is Side.LONG else Side.SHORT
            self._positions[fill.symbol] = Position(
                position_id=f"sim-pos-{fill.symbol}",
                strategy_id=strategy_id,
                symbol=fill.symbol,
                side=flipped_side,
                lots=round(-diff, 8),
                entry_price=fill.fill_price,
                opened_at=fill.filled_at,
                stop_price=stop_price,
                target_price=order.target_price,
                signal_id=signal_id,
                intent_id=intent_id,
                risk_decision_id=risk_decision_id,
                fill_id=fill.fill_id,
                portfolio_weight=portfolio_weight,
            )


def _quote_to_usd(quote_currency: str, fx_rates: Mapping[str, float]) -> float:
    quote = quote_currency.strip().upper()
    if not quote or quote == "USD":
        return 1.0
    if quote == "USC":
        return 0.01
    direct = fx_rates.get(quote)
    if direct is not None and math.isfinite(direct) and direct > 0.0:
        return float(direct)
    inverse = fx_rates.get(f"USD{quote}")
    if inverse is not None and math.isfinite(inverse) and inverse > 0.0:
        return 1.0 / float(inverse)
    direct_pair = fx_rates.get(f"{quote}USD")
    if direct_pair is not None and math.isfinite(direct_pair) and direct_pair > 0.0:
        return float(direct_pair)
    return 1.0

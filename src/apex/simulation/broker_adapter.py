"""LocalSimulatedBrokerAdapter implementing apex.execution.SimulatedBrokerAdapter.

Provides a deterministic, in-process simulated broker backed by an
`ExecutionSimulator` for Wave 2 OMS integration, WP-10 simulation studies,
and reconciliation testing. Never contacts any real or demo broker.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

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
    ) -> None:
        self._simulator: ExecutionSimulator = (
            simulator if simulator is not None else RealisticExecutionSimulator()
        )
        self._metrics = metrics if metrics is not None else MetricsRegistry()
        self._equity_usd = initial_equity_usd
        self._bars_by_symbol: dict[str, tuple[object, ...]] = {}
        self._market_bars: dict[str, list[object]] = {}
        self._orders: dict[str, Order] = {}
        self._fills: dict[str, list[Fill]] = {}
        self._positions: dict[str, Position] = {}
        self._last_results: dict[str, SimulationResult] = {}

    @property
    def equity_usd(self) -> float:
        """Current simulated account equity in USD."""
        return self._equity_usd

    def set_market_bars(self, symbol: str, bars: Sequence[object]) -> None:
        """Provide the sequence of upcoming `Bar` objects for `symbol`."""
        self._market_bars[symbol] = list(bars)

    def last_simulation_result(self, order_id: str) -> SimulationResult | None:
        """Return the last `SimulationResult` produced for `order_id`."""
        return self._last_results.get(order_id)

    def submit_order(self, order: Order) -> Order:
        """Simulate submission of `order` against queued bars for `order.symbol`."""
        from apex.domain import Bar

        raw_bars = self._market_bars.get(order.symbol, [])
        typed_bars = [b for b in raw_bars if isinstance(b, Bar)]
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

    def _apply_fill_to_position(self, order: Order, fill: Fill) -> None:
        existing = self._positions.get(fill.symbol)
        stop_price = (
            order.stop_price if order.stop_price is not None else fill.fill_price
        )
        if existing is None:
            self._positions[fill.symbol] = Position(
                position_id=f"sim-pos-{fill.symbol}",
                strategy_id="",
                symbol=fill.symbol,
                side=fill.side,
                lots=round(fill.lots, 8),
                entry_price=fill.fill_price,
                opened_at=fill.filled_at,
                stop_price=stop_price,
                target_price=order.target_price,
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

        diff = round(existing.lots - fill.lots, 8)
        if abs(diff) <= 1e-9:
            del self._positions[fill.symbol]
        elif diff > 0.0:
            self._positions[fill.symbol] = replace(existing, lots=diff)
        else:
            flipped_side = Side.LONG if fill.side is Side.LONG else Side.SHORT
            self._positions[fill.symbol] = Position(
                position_id=f"sim-pos-{fill.symbol}",
                strategy_id="",
                symbol=fill.symbol,
                side=flipped_side,
                lots=round(-diff, 8),
                entry_price=fill.fill_price,
                opened_at=fill.filled_at,
                stop_price=stop_price,
                target_price=order.target_price,
            )

"""Core data structures for Project APEX Gate 3 backtesting harness."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class Side(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"


class SkipReason(StrEnum):
    NOT_OFFERED = "NOT_OFFERED"
    MISSING_SIZING_SPEC = "MISSING_SIZING_SPEC"
    MISSING_FX_RATE = "MISSING_FX_RATE"
    INVALID_STOP = "INVALID_STOP"
    STOPS_LEVEL_VIOLATION = "STOPS_LEVEL_VIOLATION"
    MIN_RR_VIOLATION = "MIN_RR_VIOLATION"
    BELOW_MIN_LOT = "BELOW_MIN_LOT"
    MIN_LOT_EXCEEDS_BUDGET = "MIN_LOT_EXCEEDS_BUDGET"
    MAX_POSITIONS_REACHED = "MAX_POSITIONS_REACHED"
    AGGREGATE_RISK_CAP = "AGGREGATE_RISK_CAP"
    DAILY_DD_HALT = "DAILY_DD_HALT"
    ROLLING_5D_DD_HALT = "ROLLING_5D_DD_HALT"
    ROLLING_20D_DD_HALT = "ROLLING_20D_DD_HALT"
    ROLLING_DD_HALT = "ROLLING_DD_HALT"  # custom rolling window other than 5 or 20 days
    INSUFFICIENT_EQUITY = "INSUFFICIENT_EQUITY"
    VOL_OVERLAY_ZERO = "VOL_OVERLAY_ZERO"


@dataclass(frozen=True, slots=True)
class Bar:
    """Single OHLC bar with UTC timestamp."""

    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    spread: float | None = None


@dataclass(frozen=True, slots=True)
class Signal:
    """Causal signal emitted by a strategy on bar close t for execution on bar t+1 open.

    Attributes:
        symbol: Canonical APEX symbol (e.g. 'EURUSD', 'XAUUSD').
        direction: +1 for long, -1 for short, 0 for flat/exit.
        strength: Optional conviction / scaling weight in [0.0, 1.0].
        stop_distance: Optional stop distance in price units (positive). If None, risk engine
            uses default ATR multiplier from config.
        target_distance: Optional take-profit distance in price units (positive). If provided,
            risk engine enforces min_reward_to_risk (default 1:2.5).
        tag: Optional label for diagnostics.
        attach_stop: If False, the order is still sized from stop_distance (or the default ATR
            stop) under the risk rules, but no stop-loss is attached to the resulting position,
            so it can only be closed by a signal or a target. Used by the unstopped
            buy-and-hold benchmark.
    """

    symbol: str
    direction: int
    strength: float = 1.0
    stop_distance: float | None = None
    target_distance: float | None = None
    tag: str = ""
    attach_stop: bool = True


@dataclass(frozen=True, slots=True)
class PendingOrder:
    """Order scheduled at bar t close to execute at bar t+1 open."""

    signal_ts: datetime
    symbol: str
    direction: int
    strength: float
    stop_distance: float | None
    target_distance: float | None
    atr_at_signal: float
    vol_scale: float = 1.0
    tag: str = ""
    attach_stop: bool = True


@dataclass(slots=True)
class Position:
    """Open position tracked by the engine."""

    position_id: int
    symbol: str
    side: Side
    lots: float
    entry_ts: datetime
    entry_price: float
    stop_price: float
    target_price: float | None
    initial_risk_usd: float
    entry_cost_usd: float
    accumulated_swap_usd: float = 0.0
    last_swap_date: str | None = None
    tag: str = ""


@dataclass(frozen=True, slots=True)
class Trade:
    """Closed trade record (all monetary figures in USD)."""

    position_id: int
    symbol: str
    side: Side
    lots: float
    entry_ts: datetime
    exit_ts: datetime
    entry_price: float
    exit_price: float
    stop_price: float
    target_price: float | None
    initial_risk_usd: float
    gross_pnl_usd: float
    spread_slippage_cost_usd: float
    commission_usd: float
    swap_usd: float
    net_pnl_usd: float
    exit_reason: str
    bars_held: int
    tag: str = ""


@dataclass(frozen=True, slots=True)
class SkippedOrder:
    """Record of an order rejected by broker or risk constraints."""

    ts: datetime
    symbol: str
    direction: int
    reason: SkipReason
    detail: str


@dataclass(frozen=True, slots=True)
class EquityPoint:
    """Mark-to-market portfolio snapshot at bar close."""

    ts: datetime
    balance_usd: float
    equity_usd: float
    open_positions: int
    open_risk_usd: float
    daily_dd_pct: float
    halted: bool


@dataclass(slots=True)
class BacktestResult:
    """Complete output of a single backtest run."""

    run_id: str
    strategy_name: str
    profile_id: str
    timeframe: str
    symbols: list[str]
    params: dict[str, Any]
    trades: list[Trade]
    skipped: list[SkippedOrder]
    equity_curve: list[EquityPoint]
    metrics: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)

"""Immutable domain and contract types for Project APEX trade management.

Layer 4 module (`apex.trade_management`). Imports only Layer 0-3 packages
(`apex.domain`, `apex.regimes`) and Python standard library.

TODO(apex-domain): promote ManagementAction, PositionMgmtState, ProtectionStatus,
ManagementProposal, ModificationDecision, and ManagedPosition to `apex.domain`
once `feat/apex-integration` merges into `develop`.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Protocol

from apex.domain import Bar, RiskVerdict, Side
from apex.regimes import RegimeState

__all__ = [
    "BrokerPositionView",
    "BrokerSpecView",
    "EconomicCalendarProvider",
    "EmergencyAction",
    "EventRiskWindow",
    "ManagedPosition",
    "ManagementAction",
    "ManagementContext",
    "ManagementProposal",
    "MarketView",
    "ModificationDecision",
    "NullCalendarProvider",
    "PositionMgmtState",
    "ProtectionStatus",
    "QuoteView",
    "StaticCalendarProvider",
    "TradeManagementAuditEvent",
    "make_proposal_id",
]


class ManagementAction(StrEnum):
    """Action proposed by a trade-management rule or policy."""

    NO_CHANGE = "NO_CHANGE"
    MOVE_STOP = "MOVE_STOP"
    MOVE_TARGET = "MOVE_TARGET"
    PARTIAL_CLOSE = "PARTIAL_CLOSE"
    CLOSE = "CLOSE"


class PositionMgmtState(StrEnum):
    """Explicit lifecycle state of a managed position."""

    PENDING_PROTECTION = "PENDING_PROTECTION"
    OPEN_INITIAL = "OPEN_INITIAL"
    BREAKEVEN = "BREAKEVEN"
    TRAILING = "TRAILING"
    PARTIAL_TAKEN = "PARTIAL_TAKEN"
    MODIFY_PENDING = "MODIFY_PENDING"
    UNPROTECTED = "UNPROTECTED"
    UNVERIFIED = "UNVERIFIED"
    EMERGENCY = "EMERGENCY"
    CLOSING = "CLOSING"
    CLOSED = "CLOSED"


class ProtectionStatus(StrEnum):
    """Protection verification result derived exclusively from broker snapshots."""

    PROTECTED = "PROTECTED"
    PROTECTED_MISMATCH = "PROTECTED_MISMATCH"
    UNPROTECTED = "UNPROTECTED"
    UNVERIFIED = "UNVERIFIED"
    MISSING = "MISSING"
    UNEXPECTED = "UNEXPECTED"


class EmergencyAction(StrEnum):
    """Emergency action ordered when protection cannot be verified."""

    NONE = "NONE"
    REPLACE_STOP = "REPLACE_STOP"
    FLATTEN_AND_HALT = "FLATTEN_AND_HALT"
    HALT_NEW_ENTRIES = "HALT_NEW_ENTRIES"


@dataclass(frozen=True, slots=True)
class BrokerSpecView:
    """Broker instrument constraints required for deterministic price/lot clamping."""

    tick_size: float
    digits: int
    stops_level_price: float = 0.0
    freeze_level_price: float = 0.0
    min_lot: float = 0.01
    lot_step: float = 0.01

    def __post_init__(self) -> None:
        if self.tick_size <= 0 or not math.isfinite(self.tick_size):
            msg = "tick_size must be finite and strictly positive"
            raise ValueError(msg)
        if self.digits < 0:
            msg = "digits must be non-negative"
            raise ValueError(msg)
        if self.stops_level_price < 0 or self.freeze_level_price < 0:
            msg = "stops_level_price and freeze_level_price must be non-negative"
            raise ValueError(msg)
        if self.min_lot <= 0 or self.lot_step <= 0:
            msg = "min_lot and lot_step must be strictly positive"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class QuoteView:
    """Point-in-time bid/ask quote used for broker distance and fill checks."""

    bid: float
    ask: float
    ts: datetime

    def __post_init__(self) -> None:
        if self.ts.tzinfo is None:
            msg = "QuoteView.ts must be timezone-aware (UTC)"
            raise ValueError(msg)
        if not (math.isfinite(self.bid) and math.isfinite(self.ask)):
            msg = "QuoteView bid and ask must be finite"
            raise ValueError(msg)
        if self.ask < self.bid:
            msg = "QuoteView ask must be >= bid"
            raise ValueError(msg)

    @property
    def spread(self) -> float:
        """Current bid-ask spread in price units."""
        return self.ask - self.bid

    @property
    def mid(self) -> float:
        """Mid price."""
        return 0.5 * (self.bid + self.ask)

    def closing_side(self, side: Side) -> float:
        """Return closing quote side (longs close on bid, shorts on ask)."""
        return self.bid if side is Side.LONG else self.ask

    def opening_side(self, side: Side) -> float:
        """Return the quote side that opens a position (longs on ask, shorts on bid)."""
        return self.ask if side is Side.LONG else self.bid


@dataclass(frozen=True, slots=True)
class BrokerPositionView:
    """Broker-reported snapshot of a single open position."""

    position_id: str
    symbol: str
    side: Side
    lots: float
    entry_price: float
    stop_price: float | None
    target_price: float | None
    ts: datetime


@dataclass(frozen=True, slots=True)
class ManagedPosition:
    """Authoritative local trade-management state for one open position."""

    position_id: str
    strategy_id: str
    symbol: str
    side: Side
    initial_lots: float
    confirmed_lots: float
    entry_price: float
    initial_stop: float
    initial_target: float | None
    confirmed_stop: float | None
    confirmed_target: float | None
    best_extreme: float
    best_close: float
    mfe_r: float
    mae_r: float
    bars_held: int
    partials_done: int
    accrued_cost_price: float
    state: PositionMgmtState
    protection: ProtectionStatus
    opened_at: datetime
    last_modified_at: datetime | None = None
    pending_proposal_id: str | None = None
    exit_reason: str | None = None
    replace_attempts: int = 0
    unprotected_since: datetime | None = None

    def __post_init__(self) -> None:
        if not self.position_id:
            msg = "position_id must be non-empty"
            raise ValueError(msg)
        if self.initial_lots <= 0:
            msg = "initial_lots must be strictly positive"
            raise ValueError(msg)
        if self.confirmed_lots < 0 or self.confirmed_lots > self.initial_lots + 1e-12:
            msg = "confirmed_lots must be in [0, initial_lots]"
            raise ValueError(msg)
        if self.side is Side.LONG and self.initial_stop >= self.entry_price:
            msg = "LONG initial_stop must be strictly below entry_price"
            raise ValueError(msg)
        if self.side is Side.SHORT and self.initial_stop <= self.entry_price:
            msg = "SHORT initial_stop must be strictly above entry_price"
            raise ValueError(msg)

    @property
    def initial_risk_per_unit(self) -> float:
        """Initial 1R distance in price units."""
        return abs(self.entry_price - self.initial_stop)

    def current_r(self, reference_price: float) -> float:
        """Unrealized profit/loss in R-multiples at `reference_price`."""
        risk = self.initial_risk_per_unit
        if risk <= 0:
            return 0.0
        signed = (
            reference_price - self.entry_price
            if self.side is Side.LONG
            else self.entry_price - reference_price
        )
        return signed / risk


@dataclass(frozen=True, slots=True)
class EventRiskWindow:
    """Scheduled high-impact macro/news event window for a symbol or currency."""

    event_id: str
    symbol_or_currency: str
    title: str
    starts_at: datetime
    ends_at: datetime
    impact: str = "HIGH"


class EconomicCalendarProvider(Protocol):
    """Causal interface for querying scheduled event-risk windows.

    No external calendar feed is required yet; implementations must be strictly
    causal (returning only events known at or before `now`).
    """

    def active_windows(
        self, symbol: str, now: datetime
    ) -> tuple[EventRiskWindow, ...]:
        """Return event windows active at `now` for `symbol`."""
        ...


class NullCalendarProvider:
    """Default calendar provider returning no scheduled events."""

    def active_windows(
        self, symbol: str, now: datetime
    ) -> tuple[EventRiskWindow, ...]:
        """Always return an empty tuple."""
        _ = (symbol, now)
        return ()


class StaticCalendarProvider:
    """Deterministic in-memory calendar provider for tests and replay."""

    def __init__(self, windows: tuple[EventRiskWindow, ...] = ()) -> None:
        self._windows = windows

    def active_windows(
        self, symbol: str, now: datetime
    ) -> tuple[EventRiskWindow, ...]:
        """Return configured windows matching `symbol` (or its currency) at `now`."""
        sym_upper = symbol.upper()
        matched: list[EventRiskWindow] = []
        for win in self._windows:
            key = win.symbol_or_currency.upper()
            if (key == "*" or key in sym_upper) and win.starts_at <= now <= win.ends_at:
                matched.append(win)
        return tuple(matched)


@dataclass(frozen=True, slots=True)
class MarketView:
    """Causal market snapshot at bar close t (strictly closed bars <= t)."""

    closed_bars: tuple[Bar, ...]
    atr: float
    volatility_ratio: float = 1.0
    spread_ratio: float = 1.0
    bar_index: int = 0
    is_stale: bool = False
    feed_age_seconds: float = 0.0

    def __post_init__(self) -> None:
        if self.atr < 0 or not math.isfinite(self.atr):
            msg = "MarketView.atr must be finite and non-negative"
            raise ValueError(msg)
        if self.volatility_ratio <= 0 or not math.isfinite(self.volatility_ratio):
            msg = "MarketView.volatility_ratio must be finite and strictly positive"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class ManagementContext:
    """Complete causal input snapshot passed to every trade-management rule."""

    position: ManagedPosition
    market: MarketView
    quote: QuoteView
    spec: BrokerSpecView
    now: datetime
    regime: RegimeState | None = None
    daily_loss_limit_reached: bool = False
    event_calendar: EconomicCalendarProvider | None = None
    portfolio_risk_pct: float = 0.0


def make_proposal_id(
    *,
    position_id: str,
    decided_at: datetime,
    rule_id: str,
    action: ManagementAction,
    requested_stop: float | None,
    requested_target: float | None,
    close_lots: float | None,
) -> str:
    """Return a deterministic SHA-256 idempotency key for a management proposal."""
    payload = {
        "position_id": position_id,
        "decided_at": decided_at.isoformat(),
        "rule_id": rule_id,
        "action": action.value,
        "requested_stop": (
            None if requested_stop is None else round(requested_stop, 10)
        ),
        "requested_target": (
            None if requested_target is None else round(requested_target, 10)
        ),
        "close_lots": None if close_lots is None else round(close_lots, 10),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "tmp-" + hashlib.sha256(raw).hexdigest()[:24]


@dataclass(frozen=True, slots=True)
class ManagementProposal:
    """Immutable, idempotent proposal emitted by `apex.trade_management`."""

    proposal_id: str
    position_id: str
    strategy_id: str
    symbol: str
    action: ManagementAction
    requested_stop: float | None
    requested_target: float | None
    close_lots: float | None
    reason_code: str
    rule_id: str
    policy_id: str
    policy_version: str
    decided_at: datetime
    based_on_confirmed_stop: float | None
    correlation_id: str = ""
    priority: int = 100
    metadata: Mapping[str, object] = field(
        default_factory=lambda: MappingProxyType({})
    )


@dataclass(frozen=True, slots=True)
class ModificationDecision:
    """Binding verdict produced by the risk authority for a management proposal."""

    decision_id: str
    proposal_id: str
    verdict: RiskVerdict
    decided_at: datetime
    approved_stop: float | None = None
    approved_target: float | None = None
    approved_close_lots: float | None = None
    reasons: tuple[str, ...] = ()
    authority_signature: str = ""

    @property
    def is_approved(self) -> bool:
        """Return True only when the verdict is APPROVED."""
        return self.verdict is RiskVerdict.APPROVED


@dataclass(frozen=True, slots=True)
class TradeManagementAuditEvent:
    """Structured audit/ledger record for any trade-management transition or action."""

    event_type: str
    timestamp: datetime
    position_id: str
    symbol: str
    strategy_id: str
    from_state: str
    to_state: str
    protection_status: str
    reason_code: str
    payload: Mapping[str, object] = field(
        default_factory=lambda: MappingProxyType({})
    )
    correlation_id: str = ""

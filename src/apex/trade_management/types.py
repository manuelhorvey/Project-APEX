"""Trade-management types (ADR-0007).

Shared contract types are defined in :mod:`apex.domain.trade_management` and
re-exported here unchanged. ``ManagementContext`` is defined here because it
references ``RegimeState``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from apex.domain.trade_management import (
    BrokerPositionView,
    BrokerSpecView,
    EconomicCalendarProvider,
    EmergencyAction,
    EventRiskWindow,
    ManagedPosition,
    ManagementAction,
    ManagementProposal,
    MarketView,
    ModificationDecision,
    NullCalendarProvider,
    PositionMgmtState,
    ProtectionStatus,
    QuoteView,
    StaticCalendarProvider,
    TradeManagementAuditEvent,
    make_proposal_id,
)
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

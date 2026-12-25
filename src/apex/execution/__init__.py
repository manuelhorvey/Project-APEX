"""Order Management System, execution interlock, and broker adapters (Layer 6)."""

from __future__ import annotations

from apex.execution.interfaces import (
    BrokerAdapter,
    ExecutionInterlock,
    ExecutionMode,
    LiveBrokerAdapter,
    OrderManagementSystem,
    SimulatedBrokerAdapter,
)
from apex.execution.live_adapter import Mt5LiveBrokerAdapter, ReadOnlyMt5Bridge
from apex.execution.oms import (
    DefaultOrderManagementSystem,
    FlattenReport,
    OmsLifecycleState,
    TrackedOrder,
    flatten_persisted_oms_positions,
    generate_client_order_id,
)
from apex.execution.store import (
    InMemoryOmsStateStore,
    JsonOmsStateStore,
    OmsSnapshot,
    OmsStateStore,
    build_audit_event,
    verify_audit_chain,
)
from apex.execution.verification import (
    RiskDecisionVerifier,
    compute_risk_decision_signature,
    sign_risk_decision,
)

__all__ = [
    "BrokerAdapter",
    "DefaultOrderManagementSystem",
    "ExecutionInterlock",
    "ExecutionMode",
    "FlattenReport",
    "InMemoryOmsStateStore",
    "JsonOmsStateStore",
    "LiveBrokerAdapter",
    "Mt5LiveBrokerAdapter",
    "OmsLifecycleState",
    "OmsSnapshot",
    "OmsStateStore",
    "OrderManagementSystem",
    "ReadOnlyMt5Bridge",
    "RiskDecisionVerifier",
    "SimulatedBrokerAdapter",
    "TrackedOrder",
    "build_audit_event",
    "compute_risk_decision_signature",
    "flatten_persisted_oms_positions",
    "generate_client_order_id",
    "sign_risk_decision",
    "verify_audit_chain",
]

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
from apex.execution.mt5_demo_adapter import (
    Mt5DemoAdapterConfig,
    Mt5DemoBrokerAdapter,
    Mt5RetcodeCategory,
    RetcodeClassification,
    classify_retcode,
    make_mt5_comment,
)
from apex.execution.mt5_write_bridge import (
    ACCOUNT_TRADE_MODE_CONTEST,
    ACCOUNT_TRADE_MODE_DEMO,
    ACCOUNT_TRADE_MODE_REAL,
    DEFAULT_WRITE_BRIDGE_HOST,
    DEFAULT_WRITE_BRIDGE_PORT,
    READ_ONLY_BRIDGE_PORT,
    InProcessMt5WriteBridgeClient,
    Mt5Backend,
    Mt5DemoWriteBridgeClient,
    Mt5DemoWriteBridgeServer,
    Mt5DemoWriteBridgeService,
    Mt5WriteBridgeClient,
    Mt5WriteBridgeConfig,
    Mt5WriteBridgeGuardError,
)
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
    "ACCOUNT_TRADE_MODE_CONTEST",
    "ACCOUNT_TRADE_MODE_DEMO",
    "ACCOUNT_TRADE_MODE_REAL",
    "DEFAULT_WRITE_BRIDGE_HOST",
    "DEFAULT_WRITE_BRIDGE_PORT",
    "READ_ONLY_BRIDGE_PORT",
    "BrokerAdapter",
    "DefaultOrderManagementSystem",
    "ExecutionInterlock",
    "ExecutionMode",
    "FlattenReport",
    "InMemoryOmsStateStore",
    "InProcessMt5WriteBridgeClient",
    "JsonOmsStateStore",
    "LiveBrokerAdapter",
    "Mt5Backend",
    "Mt5DemoAdapterConfig",
    "Mt5DemoBrokerAdapter",
    "Mt5DemoWriteBridgeClient",
    "Mt5DemoWriteBridgeServer",
    "Mt5DemoWriteBridgeService",
    "Mt5LiveBrokerAdapter",
    "Mt5RetcodeCategory",
    "Mt5WriteBridgeClient",
    "Mt5WriteBridgeConfig",
    "Mt5WriteBridgeGuardError",
    "OmsLifecycleState",
    "OmsSnapshot",
    "OmsStateStore",
    "OrderManagementSystem",
    "ReadOnlyMt5Bridge",
    "RetcodeClassification",
    "RiskDecisionVerifier",
    "SimulatedBrokerAdapter",
    "TrackedOrder",
    "build_audit_event",
    "classify_retcode",
    "compute_risk_decision_signature",
    "flatten_persisted_oms_positions",
    "generate_client_order_id",
    "make_mt5_comment",
    "sign_risk_decision",
    "verify_audit_chain",
]

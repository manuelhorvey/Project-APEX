"""Contract tests verifying every src/apex subpackage exports and dataclasses."""

from __future__ import annotations

import importlib
from datetime import UTC, datetime

import pytest

from apex.brokers import BrokerProfile, SymbolSpec
from apex.data import DataQualityReport
from apex.domain import (
    AssetClass,
    Instrument,
    Order,
    OrderStatus,
    OrderType,
    Side,
    Timeframe,
)
from apex.governance import ApprovalRecord, AuditEntry, LifecycleStatus, ModelRecord
from apex.monitoring import ForecastBand, HealthCheckResult, HealthStatus
from apex.portfolio import PortfolioAllocation, PortfolioState
from apex.reconciliation import (
    DiscrepancySeverity,
    ReconciliationDiscrepancy,
    ReconciliationReport,
)
from apex.regimes import RegimeLabel, RegimeState
from apex.risk import KillSwitchState, RiskState
from apex.selection import SelectionWeights
from apex.simulation import SimulationConfig, SimulationResult
from apex.strategies import StrategyContext, StrategyMetadata

NOW = datetime(2026, 12, 25, 17, 0, tzinfo=UTC)

SUBPACKAGES = [
    "apex.domain",
    "apex.config",
    "apex.observability",
    "apex.data",
    "apex.brokers",
    "apex.governance",
    "apex.strategies",
    "apex.regimes",
    "apex.selection",
    "apex.portfolio",
    "apex.risk",
    "apex.execution",
    "apex.simulation",
    "apex.reconciliation",
    "apex.monitoring",
    "apex.cli",
]


@pytest.mark.unit
@pytest.mark.parametrize("module_name", SUBPACKAGES)
def test_subpackage_exports_all_symbols(module_name: str) -> None:
    module = importlib.import_module(module_name)
    exported = getattr(module, "__all__", None)
    assert isinstance(exported, list)
    assert len(exported) > 0
    for name in exported:
        assert hasattr(module, name), f"{module_name}.__all__ missing symbol {name}"


@pytest.mark.unit
def test_interface_dataclasses_instantiate_cleanly() -> None:
    dq = DataQualityReport("XAUUSD", Timeframe.H4, NOW, True, 0.5)
    inst = Instrument("XAUUSD", AssetClass.METAL, "XAU", "USD", 0.01, 100.0, 0.01, 0.01)
    spec = SymbolSpec("XAUUSD", "XAUUSDm", inst, 2.0)
    profile = BrokerProfile(
        "exness-cent", "Exness", "cent", "USD", 100, {"XAUUSD": spec}
    )
    model = ModelRecord("T09", "1.0", LifecycleStatus.EXPLORATORY)
    approval = ApprovalRecord(
        "app-1",
        "T09",
        LifecycleStatus.EXPLORATORY,
        LifecycleStatus.SHADOW,
        "manuelhorvey",
        NOW,
        "PR#8",
    )
    audit = AuditEntry("aud-1", NOW, "manuelhorvey", "PROMOTE", "T09")
    meta = StrategyMetadata(
        "T09",
        "Donchian",
        "1.0",
        ("BTCUSD",),
        Timeframe.H4,
        LifecycleStatus.SHADOW,
        "abc",
    )
    ctx = StrategyContext("BTCUSD", Timeframe.H4, ())
    regime = RegimeState("BTCUSD", Timeframe.H4, NOW, RegimeLabel.TRENDING_LOW_VOL, 0.8)
    weights = SelectionWeights("equal_weight", NOW, {"T09": 1.0}, has_authority=True)
    pstate = PortfolioState(NOW, 500.0, 500.0)
    alloc = PortfolioAllocation(NOW, ())
    ks = KillSwitchState(False, "", NOW)
    rstate = RiskState(NOW, 500.0, 500.0, 500.0, 500.0, 0.0, ks)
    order = Order(
        "ord-1",
        "int-1",
        "dec-1",
        "BTCUSD",
        Side.LONG,
        OrderType.MARKET,
        0.01,
        OrderStatus.PENDING,
        NOW,
    )
    sim_cfg = SimulationConfig()
    sim_res = SimulationResult(order, (), 12.0)
    disc = ReconciliationDiscrepancy("EQ", DiscrepancySeverity.INFO, "BTCUSD", "ok")
    recon = ReconciliationReport(NOW, True, (disc,), 500.0, 500.0)
    band = ForecastBand("T09", 30, "sharpe", -0.5, 2.5)
    health = HealthCheckResult("mt5_bridge", HealthStatus.HEALTHY, NOW, "ok")

    assert dq.is_healthy is True
    assert profile.leverage == 100
    assert model.status is LifecycleStatus.EXPLORATORY
    assert approval.approved_by == "manuelhorvey"
    assert audit.action == "PROMOTE"
    assert meta.strategy_id == "T09"
    assert ctx.symbol == "BTCUSD"
    assert regime.label is RegimeLabel.TRENDING_LOW_VOL
    assert weights.has_authority is True
    assert pstate.equity_usd == 500.0
    assert alloc.intents == ()
    assert rstate.kill_switch.global_halted is False
    assert sim_cfg.seed == 42
    assert sim_res.rejected_reason is None
    assert recon.is_clean is True
    assert band.horizon_days == 30
    assert health.status is HealthStatus.HEALTHY

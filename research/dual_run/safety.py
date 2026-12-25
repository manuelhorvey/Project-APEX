"""Fail-closed execution safety checks for the dual-run harness.

The harness never instantiates ``Mt5LiveBrokerAdapter`` for order placement
and never calls broker order APIs. ``ApexPipeline`` is constructed only with
default ``ExecutionSafetyConfig`` (``live_broker_enabled=False``), which keeps
``ExecutionInterlock`` in ``SIMULATED`` mode. Live and demo order routing stay
hard-locked.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from apex.config import Environment, ExecutionSafetyConfig
from apex.domain import ExecutionInterlockError, Timeframe
from apex.execution import ExecutionInterlock, ExecutionMode
from apex.runtime import (
    ApexPipeline,
    BookRuntimeConfig,
    MonitoringRuntimeConfig,
    RuntimeConfig,
)


def assert_simulated_only() -> None:
    """Assert default interlock settings permit simulated execution only."""
    safety = ExecutionSafetyConfig()
    interlock = ExecutionInterlock(safety)
    if interlock.mode is not ExecutionMode.SIMULATED:
        msg = (
            "ExecutionInterlock mode must be SIMULATED for dual-run; "
            f"got {interlock.mode!r}"
        )
        raise RuntimeError(msg)
    if safety.live_broker_enabled:
        msg = "ExecutionSafetyConfig.live_broker_enabled must remain False"
        raise RuntimeError(msg)


def assert_pipeline_refuses_live() -> None:
    """Assert ``ApexPipeline`` refuses a live-broker runtime configuration."""
    with tempfile.TemporaryDirectory(prefix="dual_run_live_refuse_") as tmp:
        config = RuntimeConfig(
            environment=Environment.SHADOW,
            initial_equity_usd=500.0,
            broker_profile="exness-standard-cent",
            trade_management_enabled=False,
            execution_safety=ExecutionSafetyConfig(live_broker_enabled=True),
            monitoring=MonitoringRuntimeConfig(state_dir=str(Path(tmp))),
            books=(
                BookRuntimeConfig(
                    book_id="SAFETY_PROBE",
                    strategy_id="T09_BTC_D1_CENT",
                    symbol="BTCUSD",
                    timeframe=Timeframe.D1,
                    broker_profile="exness-standard-cent",
                ),
            ),
        )
        try:
            ApexPipeline(config)
        except ExecutionInterlockError:
            return
        msg = (
            "ApexPipeline accepted live_broker_enabled=True; "
            "LIVE_BROKER must remain refused"
        )
        raise RuntimeError(msg)

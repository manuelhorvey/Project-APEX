"""Verify simulated stop/target exits never mutate demo-mode position state."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from test_demo_trading_runner import (
    _demo_config,
    _FakeMt5Module,
    _make_bars,
    _make_bridge,
    _OneShotStrategy,
    _pro_profile,
)

from apex.domain import Bar
from apex.runtime.pipeline import ApexPipeline
from apex.strategies import InMemoryStrategyRegistry


def _make_demo_pipeline(tmp_path: Path, fake: _FakeMt5Module) -> ApexPipeline:
    cfg = _demo_config(tmp_path)
    reg = InMemoryStrategyRegistry()
    reg.register(_OneShotStrategy("T09_BTC_H4_CENT", direction=1))
    return ApexPipeline(
        cfg,
        broker_profile=_pro_profile(),
        strategy_registry=reg,
        signing_key=b"demo-runner-test-signing-key-32b",
        demo_bridge=_make_bridge(fake),
        demo_env_getter=lambda k: "1" if k == "APEX_DEMO_ORDERS_ENABLED" else None,
    )


def _read_status(tmp_path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        (tmp_path / "state" / "status.json").read_text(encoding="utf-8")
    )
    return data


@pytest.mark.parametrize("breach", ["stop", "target"])
def test_demo_mode_ignores_simulated_bar_stop_and_target_exits(
    tmp_path: Path, breach: str
) -> None:
    """In demo mode, broker-side stops own exits; _update_open_positions is a no-op."""
    fake = _FakeMt5Module(equity=504.55)
    pipe = _make_demo_pipeline(tmp_path, fake)

    bars = _make_bars("BTCUSD")
    r1 = pipe.step(
        {"BTCUSD": bars}, as_of=bars[-1].timestamp, skip_staleness_check=True
    )
    assert len(r1.fills) == 1
    assert len(pipe._oms.list_positions()) == 1
    assert len(fake.positions) == 1
    pos = pipe._oms.list_positions()[0]
    assert pos.stop_price is not None

    # Build next bar whose wick breaches stop or target while broker keeps position open
    prev = bars[-1]
    if breach == "stop":
        low = pos.stop_price - 50.0
        high = prev.high
    else:
        low = prev.low
        high = (pos.target_price or (pos.entry_price + 5000.0)) + 50.0
    breach_bar = Bar(
        symbol="BTCUSD",
        timeframe=prev.timeframe,
        timestamp=prev.timestamp + timedelta(hours=4),
        open=prev.close,
        high=max(prev.close, high),
        low=min(prev.close, low),
        close=prev.close,
        volume=prev.volume,
    )
    bars2 = [*bars[1:], breach_bar]
    deals_before = len(fake.deals)
    history_before = len(fake.history_orders)

    r2 = pipe.step(
        {"BTCUSD": bars2}, as_of=bars2[-1].timestamp, skip_staleness_check=True
    )
    status = _read_status(tmp_path)

    # Position must remain open in OMS and broker; no exit order, no recon halt
    assert len(pipe._oms.list_positions()) == 1
    assert pipe._oms.list_positions()[0].position_id == pos.position_id
    assert len(fake.positions) == 1
    assert len(fake.deals) == deals_before
    assert len(fake.history_orders) == history_before
    assert pipe.equity_usd == pytest.approx(504.55)
    assert r2.reconciliation_ok is True
    assert r2.halted is False
    assert status["reconciliation_ok"] is True
    assert status["halted"] is False
    assert status["open_positions_count"] == 1

    # Direct invocation of _update_open_positions must also be a no-op in demo mode
    pipe._update_open_positions({"BTCUSD": bars2}, {})
    assert len(pipe._oms.list_positions()) == 1
    assert pipe.equity_usd == pytest.approx(504.55)

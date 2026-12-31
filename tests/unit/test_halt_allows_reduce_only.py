"""A halt blocks new risk, never an explicit reduce-only close of an open position."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.brokers.profiles import JsonBrokerProfileLoader
from apex.config import RiskLimitsConfig
from apex.domain import OrderIntent, OrderType, Position, Side
from apex.execution.verification import RiskDecisionVerifier
from apex.portfolio import PortfolioState
from apex.risk import FileKillSwitch, IndependentRiskAuthority

TS = datetime(2026, 12, 31, 9, 22, tzinfo=UTC)


def _setup(tmp_path: Path) -> tuple[IndependentRiskAuthority, FileKillSwitch]:
    ks = FileKillSwitch(tmp_path / "ks.json")
    auth = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=JsonBrokerProfileLoader().load("exness-pro"),
        kill_switch=ks,
    )
    return auth, ks


def _intent(*, reduce_only: bool, side: Side = Side.SHORT, **kw: object) -> OrderIntent:
    base = OrderIntent(
        intent_id="close-1" if reduce_only else "entry-1",
        strategy_id="demo-micro-test",
        symbol="BTCUSD",
        side=side,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=50727.95,
        stop_price=50760.0 if side is Side.SHORT else 50687.95,
        target_price=50627.95 if side is Side.SHORT else 50827.95,
        risk_usd=0.4,
        created_at=TS,
        reduce_only=reduce_only,
    )
    return replace(base, **kw)  # type: ignore[arg-type]


def _long() -> Position:
    return Position(
        position_id="3600061697",
        strategy_id="apex:apex-03b3c450868911d5",
        symbol="BTCUSD",
        side=Side.LONG,
        lots=0.01,
        entry_price=50752.61,
        opened_at=TS,
        stop_price=50717.61,
    )


def _state(equity: float = 504.31, *positions: Position) -> PortfolioState:
    return PortfolioState(
        timestamp=TS,
        equity_usd=equity,
        peak_equity_usd=max(equity, 504.31),
        open_positions=tuple(positions) if positions else (_long(),),
    )


def test_global_kill_switch_does_not_veto_reduce_only_close(tmp_path: Path) -> None:
    auth, ks = _setup(tmp_path)
    ks.halt_all("emergency flatten", actor="test")
    close = _intent(reduce_only=True, reduce_position_id="3600061697")
    d = auth.evaluate(close, _state())
    assert d.is_approved
    assert d.approved_lots == 0.01
    assert d.authority_signature
    RiskDecisionVerifier(auth.signing_key).verify(close, d, now=TS)

    entry = auth.evaluate(_intent(reduce_only=False, side=Side.LONG), _state())
    assert not entry.is_approved
    assert entry.reasons == ("KILL_SWITCH_GLOBAL",)


def test_halted_close_without_matching_position_is_rejected(tmp_path: Path) -> None:
    auth, ks = _setup(tmp_path)
    ks.halt_all("halt", actor="test")
    flat = replace(_state(), open_positions=())
    d = auth.evaluate(_intent(reduce_only=True), flat)
    assert not d.is_approved
    assert d.reasons == ("REDUCE_ONLY_NO_MATCHING_POSITION",)


def test_halted_close_cannot_exceed_open_position(tmp_path: Path) -> None:
    auth, ks = _setup(tmp_path)
    ks.halt_all("halt", actor="test")
    d = auth.evaluate(_intent(reduce_only=True, lots=0.02), _state())
    assert not d.is_approved
    assert d.approved_lots == 0.0
    assert d.reasons == ("REDUCE_ONLY_EXCEEDS_POSITION",)


def test_halted_unflagged_opposite_order_is_still_vetoed(tmp_path: Path) -> None:
    auth, ks = _setup(tmp_path)
    ks.halt_all("halt", actor="test")
    d = auth.evaluate(_intent(reduce_only=False, side=Side.SHORT), _state())
    assert not d.is_approved
    assert d.reasons == ("KILL_SWITCH_GLOBAL",)


def test_suspended_strategy_does_not_block_its_close(tmp_path: Path) -> None:
    auth, ks = _setup(tmp_path)
    ks.suspend_strategy("demo-micro-test", "suspended book", actor="test")
    d = auth.evaluate(_intent(reduce_only=True), _state())
    assert d.is_approved
    e = auth.evaluate(_intent(reduce_only=False, side=Side.LONG), _state())
    assert not e.is_approved
    assert e.reasons == ("STRATEGY_SUSPENDED",)


def test_daily_drawdown_halt_does_not_block_close(tmp_path: Path) -> None:
    auth, _ = _setup(tmp_path)
    auth.evaluate(_intent(reduce_only=False, side=Side.LONG), _state(504.31))
    low = replace(_state(485.0), timestamp=TS + timedelta(minutes=1))
    entry = auth.evaluate(
        replace(_intent(reduce_only=False, side=Side.LONG), created_at=low.timestamp),
        low,
    )
    assert not entry.is_approved
    assert entry.reasons == ("DAILY_DD_HALT",)
    close = auth.evaluate(
        replace(_intent(reduce_only=True), created_at=low.timestamp), low
    )
    assert close.is_approved


@pytest.mark.parametrize("equity", [470.0])
def test_rolling_drawdown_halt_does_not_block_close(
    tmp_path: Path, equity: float
) -> None:
    auth, _ = _setup(tmp_path)
    auth.evaluate(_intent(reduce_only=False, side=Side.LONG), _state(504.31))
    low = replace(_state(equity), timestamp=TS + timedelta(days=2))
    entry = auth.evaluate(
        replace(_intent(reduce_only=False, side=Side.LONG), created_at=low.timestamp),
        low,
    )
    assert not entry.is_approved
    assert any(r.startswith("ROLLING") for r in entry.reasons), entry.reasons
    close = auth.evaluate(
        replace(_intent(reduce_only=True), created_at=low.timestamp), low
    )
    assert close.is_approved

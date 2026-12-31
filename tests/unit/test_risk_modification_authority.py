"""Modification decisions routed through IndependentRiskAuthority (ADR-0007)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.brokers import BrokerProfile, SymbolSpec
from apex.config import RiskLimitsConfig
from apex.domain import AssetClass, Instrument, Side
from apex.domain.trade_management import (
    BrokerSpecView,
    ManagedPosition,
    ManagementAction,
    ManagementProposal,
    QuoteView,
)
from apex.risk import FileKillSwitch, IndependentRiskAuthority
from apex.simulation.trade_management import TradeManagedSimulatedBroker
from apex.trade_management import (
    BrokerPositionView,
    ModificationRiskGate,
    PositionStateMachine,
    ProtectionStatus,
)


def _make_profile() -> BrokerProfile:
    eur = Instrument("EURUSD", AssetClass.FX, "EUR", "USD", 0.0001, 1000.0, 0.01, 0.01)
    gbp = Instrument("GBPUSD", AssetClass.FX, "GBP", "USD", 0.0001, 1000.0, 0.01, 0.01)
    jpy = Instrument("USDJPY", AssetClass.FX, "USD", "JPY", 0.01, 1000.0, 0.01, 0.01)
    nzdjpy = Instrument("NZDJPY", AssetClass.FX, "NZD", "JPY", 0.01, 1000.0, 0.01, 0.01)
    xau = Instrument("XAUUSD", AssetClass.METAL, "XAU", "USD", 0.01, 1.0, 0.01, 0.01)
    btc = Instrument("BTCUSD", AssetClass.CRYPTO, "BTC", "USD", 1.0, 0.01, 0.01, 0.01)
    return BrokerProfile(
        profile_id="exness-cent-test",
        broker_name="Exness",
        account_type="cent",
        account_currency="USD",
        leverage=100,
        symbols={
            "EURUSD": SymbolSpec("EURUSD", "EURUSDc", eur, 1.0, 0.0, 20),
            "GBPUSD": SymbolSpec("GBPUSD", "GBPUSDc", gbp, 1.2, 0.0, 20),
            "USDJPY": SymbolSpec("USDJPY", "USDJPYc", jpy, 1.2, 0.0, 30),
            "NZDJPY": SymbolSpec("NZDJPY", "NZDJPYc", nzdjpy, 2.0, 0.0, 30),
            "XAUUSD": SymbolSpec("XAUUSD", "XAUUSDc", xau, 2.5, 0.0, 50),
            "BTCUSD": SymbolSpec("BTCUSD", "BTCUSDc", btc, 25.0, 0.0, 0),
        },
    )


T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
KEY = b"k" * 32
SPEC = BrokerSpecView(tick_size=0.01, digits=2)


def _position() -> ManagedPosition:
    sm = PositionStateMachine()
    pos, _ = sm.create_initial(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=115.0,
        opened_at=T0,
    )
    snap = BrokerPositionView("p1", "XAUUSD", Side.LONG, 0.10, 100.0, 95.0, 115.0, T0)
    pos, _ = sm.on_broker_snapshot(
        pos, snap, ProtectionStatus.PROTECTED, T0, tick_size=0.01
    )
    return pos


def _proposal(
    pid: str,
    action: ManagementAction,
    *,
    stop: float | None = None,
    target: float | None = None,
    lots: float | None = None,
    decided_at: datetime = T0,
) -> ManagementProposal:
    return ManagementProposal(
        proposal_id=pid,
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        action=action,
        requested_stop=stop,
        requested_target=target,
        close_lots=lots,
        reason_code="TEST",
        rule_id="test",
        policy_id="test",
        policy_version="1",
        decided_at=decided_at,
        based_on_confirmed_stop=95.0,
    )


def _authority(tmp_path: Path) -> IndependentRiskAuthority:
    return IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_make_profile(),
        kill_switch=FileKillSwitch(tmp_path / "ks.json"),
        signing_key=KEY,
    )


CASES = [
    _proposal("a", ManagementAction.MOVE_STOP, stop=102.0),
    _proposal("b", ManagementAction.MOVE_STOP, stop=94.0),
    _proposal("c", ManagementAction.MOVE_STOP),
    _proposal("d", ManagementAction.MOVE_TARGET, target=120.0),
    _proposal("e", ManagementAction.MOVE_TARGET, target=107.0),
    _proposal("f", ManagementAction.PARTIAL_CLOSE, lots=0.05),
    _proposal("g", ManagementAction.PARTIAL_CLOSE, lots=0.5),
    _proposal("h", ManagementAction.CLOSE),
    _proposal("i", ManagementAction.NO_CHANGE),
    _proposal(
        "j",
        ManagementAction.MOVE_STOP,
        stop=101.0,
        decided_at=T0 - timedelta(hours=3),
    ),
]


@pytest.mark.unit
@pytest.mark.parametrize("halted", [False, True])
def test_authority_matches_gate_decisions_and_signatures(
    tmp_path: Path, halted: bool
) -> None:
    authority = _authority(tmp_path)
    gate = ModificationRiskGate(signing_key=KEY)
    pos = _position()
    quote = QuoteView(bid=108.0, ask=108.05, ts=T0)
    now = T0 + timedelta(seconds=30)
    for proposal in CASES:
        a = authority.evaluate_modification(
            proposal,
            pos,
            quote,
            SPEC,
            now,
            halted=halted,
        )
        g = gate.evaluate_modification(
            proposal,
            pos,
            quote,
            SPEC,
            now,
            halted=halted,
        )
        assert a == g
        assert authority.verify_modification_signature(a)
        assert authority.verify_signature(a)
        assert not authority.verify_signature(
            replace(a, decision_id=a.decision_id + "x")
        )
        # duplicate returns the cached decision
        assert (
            authority.evaluate_modification(
                proposal,
                pos,
                quote,
                SPEC,
                now,
                halted=halted,
            )
            is a
        )


@pytest.mark.unit
def test_authority_rejects_foreign_key_signature(tmp_path: Path) -> None:
    authority = _authority(tmp_path)
    other = ModificationRiskGate(signing_key=b"z" * 32)
    pos = _position()
    quote = QuoteView(bid=108.0, ask=108.05, ts=T0)
    dec = other.evaluate_modification(CASES[0], pos, quote, SPEC, T0)
    assert not authority.verify_modification_signature(dec)


@pytest.mark.unit
def test_simulated_broker_accepts_authority(tmp_path: Path) -> None:
    from apex.trade_management import NoOpTradeManagementPolicy

    broker = TradeManagedSimulatedBroker(
        policy=NoOpTradeManagementPolicy(), risk_gate=_authority(tmp_path)
    )
    assert isinstance(broker._risk_gate, IndependentRiskAuthority)

"""Reduce-only closes match broker positions by ticket and symbol."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from apex.brokers import BrokerProfile
from apex.brokers.profiles import JsonBrokerProfileLoader
from apex.config import RiskLimitsConfig
from apex.domain import OrderIntent, OrderType, Position, Side
from apex.execution.verification import RiskDecisionVerifier
from apex.portfolio import PortfolioState
from apex.risk import FileKillSwitch, IndependentRiskAuthority
from apex.risk.ipc import intent_from_dict, intent_to_dict

TS = datetime(2026, 12, 31, 9, 22, tzinfo=UTC)


def _profile() -> BrokerProfile:
    return JsonBrokerProfileLoader().load("exness-pro")


def _authority(tmp_path: Path) -> IndependentRiskAuthority:
    return IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_profile(),
        kill_switch=FileKillSwitch(tmp_path / "ks.json"),
    )


def _close(**kw: object) -> OrderIntent:
    base = OrderIntent(
        intent_id="emg-close-1",
        strategy_id="demo-micro-test",
        symbol="BTCUSD",
        side=Side.SHORT,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=50727.95,
        stop_price=50712.61,
        target_price=None,
        risk_usd=0.0,
        created_at=TS,
        reduce_only=True,
    )
    return replace(base, **kw)  # type: ignore[arg-type]


def _broker_long(ticket: str = "3600061697", lots: float = 0.01) -> Position:
    # As reported by Mt5DemoBrokerAdapter before comment mapping: strategy_id is
    # the MT5 idempotency comment.
    return Position(
        position_id=ticket,
        strategy_id="apex:apex-03b3c450868911d5",
        symbol="BTCUSD",
        side=Side.LONG,
        lots=lots,
        entry_price=50752.61,
        opened_at=TS,
        stop_price=50717.61,
    )


def _state(*positions: Position) -> PortfolioState:
    return PortfolioState(
        timestamp=TS,
        equity_usd=504.31,
        peak_equity_usd=504.31,
        open_positions=tuple(positions),
    )


def test_close_matches_broker_position_despite_comment_strategy(tmp_path: Path) -> None:
    auth = _authority(tmp_path)
    d = auth.evaluate(_close(), _state(_broker_long()))
    assert d.is_approved
    assert d.approved_lots == 0.01
    RiskDecisionVerifier(auth.signing_key).verify(_close(), d, now=TS)


def test_ticket_matched_close_is_approved_and_signed(tmp_path: Path) -> None:
    auth = _authority(tmp_path)
    intent = _close(reduce_position_id="3600061697")
    d = auth.evaluate(intent, _state(_broker_long()))
    assert d.is_approved
    RiskDecisionVerifier(auth.signing_key).verify(intent, d, now=TS)
    tampered = replace(intent, reduce_position_id="999")
    assert tampered.reduce_position_id == "999"
    try:
        RiskDecisionVerifier(auth.signing_key).verify(tampered, d, now=TS)
    except Exception as exc:
        assert "signature" in str(exc).lower() or "verif" in str(exc).lower()
    else:
        raise AssertionError("ticket tampering must break the signature")


def test_ticket_mismatch_is_rejected_with_close_reason(tmp_path: Path) -> None:
    auth = _authority(tmp_path)
    d = auth.evaluate(_close(reduce_position_id="123"), _state(_broker_long()))
    assert not d.is_approved
    assert d.reasons == ("REDUCE_ONLY_NO_MATCHING_POSITION",)


def test_unmatched_close_is_not_reported_as_invalid_stop(tmp_path: Path) -> None:
    auth = _authority(tmp_path)
    d = auth.evaluate(_close(), _state())
    assert not d.is_approved
    assert "INVALID_STOP" not in d.reasons
    assert d.reasons == ("REDUCE_ONLY_NO_MATCHING_POSITION",)


def test_close_larger_than_position_is_rejected(tmp_path: Path) -> None:
    auth = _authority(tmp_path)
    d = auth.evaluate(_close(lots=0.02), _state(_broker_long()))
    assert not d.is_approved
    assert d.reasons == ("REDUCE_ONLY_EXCEEDS_POSITION",)


def test_ambiguous_close_requires_ticket(tmp_path: Path) -> None:
    auth = _authority(tmp_path)
    state = _state(_broker_long("1"), _broker_long("2"))
    d = auth.evaluate(_close(), state)
    assert not d.is_approved
    assert d.reasons == ("REDUCE_ONLY_AMBIGUOUS_POSITION",)
    ok = auth.evaluate(_close(reduce_position_id="2"), state)
    assert ok.is_approved


def test_ipc_roundtrip_preserves_reduce_position_id() -> None:
    intent = _close(reduce_position_id="3600061697")
    assert intent_from_dict(intent_to_dict(intent)).reduce_position_id == "3600061697"
    legacy = intent_to_dict(_close())
    legacy.pop("reduce_position_id")
    assert intent_from_dict(legacy).reduce_position_id == ""

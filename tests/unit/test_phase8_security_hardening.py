"""Regression tests for Phase 8 High findings P8-H1 and P8-H2."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from apex.brokers import BrokerProfile, SymbolSpec
from apex.config import RiskLimitsConfig
from apex.domain import (
    AssetClass,
    ExecutionInterlockError,
    Fill,
    Instrument,
    Order,
    OrderIntent,
    OrderStatus,
    OrderType,
    Position,
    RiskDecision,
    RiskVerdict,
    RiskVetoError,
    Side,
    Timeframe,
)
from apex.execution import (
    DefaultOrderManagementSystem,
    RiskDecisionVerifier,
)
from apex.portfolio import PortfolioState
from apex.risk import (
    FileKillSwitch,
    IndependentRiskAuthority,
    generate_signing_key,
    sign_decision,
    verify_decision_signature,
)

NOW = datetime(2026, 12, 25, 17, 0, tzinfo=UTC)
AUTHORITY_ID = "apex-risk-authority-v1"


def _profile() -> BrokerProfile:
    eur = Instrument("EURUSD", AssetClass.FX, "EUR", "USD", 0.0001, 1000.0, 0.01, 0.01)
    gbp = Instrument("GBPUSD", AssetClass.FX, "GBP", "USD", 0.0001, 1000.0, 0.01, 0.01)
    return BrokerProfile(
        profile_id="p8-sec",
        broker_name="Exness",
        account_type="cent",
        account_currency="USD",
        leverage=100,
        symbols={
            "EURUSD": SymbolSpec("EURUSD", "EURUSDc", eur, 1.0, 0.0, 20),
            "GBPUSD": SymbolSpec("GBPUSD", "GBPUSDc", gbp, 1.2, 0.0, 20),
        },
    )


def _intent(
    *,
    intent_id: str = "p8-int-1",
    symbol: str = "EURUSD",
    side: Side = Side.LONG,
    lots: float = 1.0,
) -> OrderIntent:
    stop = 1.0980 if side is Side.LONG else 1.1020
    target = 1.1050 if side is Side.LONG else 1.0950
    return OrderIntent(
        intent_id=intent_id,
        strategy_id="T09",
        symbol=symbol,
        side=side,
        order_type=OrderType.MARKET,
        lots=lots,
        entry_price=1.1000,
        stop_price=stop,
        target_price=target,
        risk_usd=2.0,
        created_at=NOW,
        correlation_id="p8-corr",
    )


def _authority(
    tmp_path: Path,
    *,
    signing_key: bytes | None = None,
    name: str = "a",
) -> IndependentRiskAuthority:
    return IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_profile(),
        kill_switch=FileKillSwitch(tmp_path / f"ks-{name}.json", clock=lambda: NOW),
        clock=lambda: NOW,
        authority_id=AUTHORITY_ID,
        signing_key=signing_key,
    )


class _AcceptingBroker:
    def submit_order(self, order: Order) -> Order:
        return replace(order, status=OrderStatus.SUBMITTED, broker_order_id="brk-1")

    def cancel_order(self, order_id: str) -> Order:
        raise AssertionError(f"cancel_order should not run: {order_id}")

    def fetch_fills(self, order_id: str) -> tuple[Fill, ...]:
        return ()

    def fetch_open_positions(self) -> tuple[Position, ...]:
        return ()


@pytest.mark.unit
def test_default_risk_authorities_do_not_share_derivable_sha256_key(
    tmp_path: Path,
) -> None:
    public_key = hashlib.sha256(AUTHORITY_ID.encode("utf-8")).digest()
    auth_a = _authority(tmp_path, name="a")
    auth_b = _authority(tmp_path, name="b")

    assert auth_a.signing_key != public_key
    assert auth_b.signing_key != public_key
    assert auth_a.signing_key != auth_b.signing_key
    assert len(auth_a.signing_key) == 32
    assert generate_signing_key() != generate_signing_key()

    intent = _intent()
    decision = auth_a.evaluate(intent, PortfolioState(NOW, 500.0, 500.0))
    assert decision.is_approved is True
    assert verify_decision_signature(
        decision,
        intent=intent,
        authority_id=AUTHORITY_ID,
        signing_key=auth_a.signing_key,
    )
    assert (
        verify_decision_signature(
            decision,
            intent=intent,
            authority_id=AUTHORITY_ID,
            signing_key=auth_b.signing_key,
        )
        is False
    )
    assert (
        verify_decision_signature(
            decision,
            intent=intent,
            authority_id=AUTHORITY_ID,
            signing_key=public_key,
        )
        is False
    )


@pytest.mark.failure
def test_forged_signature_using_sha256_authority_id_is_rejected(
    tmp_path: Path,
) -> None:
    public_key = hashlib.sha256(AUTHORITY_ID.encode("utf-8")).digest()
    auth = _authority(tmp_path)
    intent = _intent()
    forged = RiskDecision(
        decision_id="forged-1",
        intent_id=intent.intent_id,
        verdict=RiskVerdict.APPROVED,
        decided_at=NOW,
        reasons=("APPROVED",),
        approved_lots=intent.lots,
        authority_signature=sign_decision(
            decision_id="forged-1",
            intent_id=intent.intent_id,
            verdict=RiskVerdict.APPROVED,
            decided_at=NOW,
            approved_lots=intent.lots,
            reasons=("APPROVED",),
            authority_id=AUTHORITY_ID,
            signing_key=public_key,
            intent=intent,
        ),
    )
    assert (
        verify_decision_signature(
            forged,
            intent=intent,
            authority_id=AUTHORITY_ID,
            signing_key=auth.signing_key,
        )
        is False
    )

    verifier = RiskDecisionVerifier(
        auth.signing_key, authority_id=AUTHORITY_ID, max_decision_age_seconds=None
    )
    with pytest.raises(RiskVetoError, match="HMAC-SHA256"):
        verifier.verify(intent, forged, now=NOW)

    oms = DefaultOrderManagementSystem(
        _AcceptingBroker(),
        verifier,
        clock=lambda: NOW,
    )
    with pytest.raises(RiskVetoError, match="HMAC-SHA256"):
        oms.submit_intent(intent, forged)


@pytest.mark.failure
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("symbol", "GBPUSD"),
        ("side", Side.SHORT),
        ("lots", 2.0),
    ],
)
def test_oms_rejects_post_approval_intent_tampering(
    tmp_path: Path,
    field: str,
    value: object,
) -> None:
    signing_key = b"p8-h2-shared-signing-key-32byte!"
    auth = _authority(tmp_path, signing_key=signing_key)
    intent = _intent()
    decision = auth.evaluate(intent, PortfolioState(NOW, 10_000.0, 10_000.0))
    assert decision.is_approved is True
    assert verify_decision_signature(
        decision,
        intent=intent,
        authority_id=AUTHORITY_ID,
        signing_key=signing_key,
    )

    if field == "symbol":
        tampered = replace(intent, symbol=str(value))
    elif field == "side":
        tampered = replace(
            intent,
            side=Side.SHORT,
            stop_price=1.1020,
            target_price=1.0950,
        )
    else:
        if not isinstance(value, float):
            raise AssertionError(f"lots tamper value must be float, got {value!r}")
        tampered = replace(intent, lots=value)

    verifier = RiskDecisionVerifier(
        signing_key, authority_id=AUTHORITY_ID, max_decision_age_seconds=None
    )
    with pytest.raises(RiskVetoError, match="tampered approval"):
        verifier.verify(tampered, decision, now=NOW)

    oms = DefaultOrderManagementSystem(
        _AcceptingBroker(),
        verifier,
        clock=lambda: NOW,
    )
    with pytest.raises(RiskVetoError, match="tampered approval"):
        oms.submit_intent(tampered, decision)
    assert oms.list_orders() == ()
    assert oms.audit_events()[-1].event_type == "ORDER_RISK_VETOED"


@pytest.mark.failure
def test_empty_signing_keys_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="non-empty"):
        _authority(tmp_path, signing_key=b"")
    with pytest.raises(ValueError, match="non-empty"):
        sign_decision(
            decision_id="d1",
            intent_id="i1",
            verdict=RiskVerdict.APPROVED,
            decided_at=NOW,
            approved_lots=1.0,
            reasons=("APPROVED",),
            authority_id=AUTHORITY_ID,
            signing_key=b"",
            intent=_intent(),
        )


@pytest.mark.unit
def test_verify_decision_signature_rejects_intent_id_mismatch(tmp_path: Path) -> None:
    signing_key = b"p8-h2-shared-signing-key-32byte!"
    auth = _authority(tmp_path, signing_key=signing_key)
    intent = _intent()
    decision = auth.evaluate(intent, PortfolioState(NOW, 10_000.0, 10_000.0))
    other = replace(intent, intent_id="other-intent")
    assert (
        verify_decision_signature(
            decision,
            intent=other,
            authority_id=AUTHORITY_ID,
            signing_key=signing_key,
        )
        is False
    )


@pytest.mark.failure
def test_pipeline_rejects_empty_signing_key(tmp_path: Path) -> None:
    from apex.config import Environment
    from apex.runtime import (
        ApexPipeline,
        BookRuntimeConfig,
        MonitoringRuntimeConfig,
        RuntimeConfig,
    )

    cfg = RuntimeConfig(
        environment=Environment.SHADOW,
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=(
            BookRuntimeConfig(
                book_id="BOOK_EURUSD_H4",
                strategy_id="STRAT_EURUSD_H4",
                symbol="EURUSD",
                timeframe=Timeframe.H4,
            ),
        ),
    )
    with pytest.raises(ExecutionInterlockError, match="non-empty"):
        ApexPipeline(cfg, signing_key=b"")


@pytest.mark.unit
def test_oms_accepts_authority_decision_when_intent_fields_match(
    tmp_path: Path,
) -> None:
    signing_key = b"p8-h2-shared-signing-key-32byte!"
    auth = _authority(tmp_path, signing_key=signing_key)
    intent = _intent()
    decision = auth.evaluate(intent, PortfolioState(NOW, 10_000.0, 10_000.0))
    verifier = RiskDecisionVerifier(
        signing_key, authority_id=AUTHORITY_ID, max_decision_age_seconds=None
    )
    oms = DefaultOrderManagementSystem(
        _AcceptingBroker(),
        verifier,
        clock=lambda: NOW,
    )
    order = oms.submit_intent(intent, decision)
    assert order.symbol == intent.symbol
    assert order.side is intent.side
    assert order.lots == pytest.approx(decision.approved_lots)

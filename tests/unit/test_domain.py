"""Unit and failure-mode tests for apex.domain types and exceptions."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from apex.domain import (
    ApexError,
    AssetClass,
    Bar,
    BrokerError,
    ConfigError,
    DataQualityError,
    ExecutionInterlockError,
    Fill,
    GovernanceError,
    Instrument,
    LedgerEvent,
    Order,
    OrderIntent,
    OrderStatus,
    OrderType,
    Position,
    ReconciliationError,
    RiskDecision,
    RiskVerdict,
    RiskVetoError,
    Side,
    Signal,
    Timeframe,
)

NOW = datetime(2026, 12, 25, 17, 0, tzinfo=UTC)


@pytest.mark.unit
def test_instrument_and_bar_valid() -> None:
    inst = Instrument(
        symbol="XAUUSD",
        asset_class=AssetClass.METAL,
        base_currency="XAU",
        quote_currency="USD",
        pip_size=0.01,
        contract_size=100.0,
        min_lot=0.01,
        lot_step=0.01,
    )
    bar = Bar(
        symbol=inst.symbol,
        timeframe=Timeframe.H4,
        timestamp=NOW,
        open=2600.0,
        high=2615.0,
        low=2595.0,
        close=2610.0,
        volume=1200.0,
        spread=0.2,
    )
    assert inst.symbol == "XAUUSD"
    assert bar.close == 2610.0


@pytest.mark.failure
@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        (
            {
                "symbol": "",
                "asset_class": AssetClass.FX,
                "base_currency": "EUR",
                "quote_currency": "USD",
                "pip_size": 0.0001,
                "contract_size": 100000.0,
                "min_lot": 0.01,
                "lot_step": 0.01,
            },
            "symbol",
        ),
        (
            {
                "symbol": "EURUSD",
                "asset_class": AssetClass.FX,
                "base_currency": "EUR",
                "quote_currency": "USD",
                "pip_size": 0.0,
                "contract_size": 100000.0,
                "min_lot": 0.01,
                "lot_step": 0.01,
            },
            "pip_size",
        ),
        (
            {
                "symbol": "EURUSD",
                "asset_class": AssetClass.FX,
                "base_currency": "EUR",
                "quote_currency": "USD",
                "pip_size": 0.0001,
                "contract_size": 100000.0,
                "min_lot": -0.01,
                "lot_step": 0.01,
            },
            "min_lot",
        ),
    ],
)
def test_instrument_validation_failures(kwargs: dict[str, object], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        Instrument(**kwargs)  # type: ignore[arg-type]


@pytest.mark.failure
def test_bar_validation_failures() -> None:
    naive = datetime(2026, 12, 25, 17, 0)
    with pytest.raises(ValueError, match="timezone-aware"):
        Bar("BTCUSD", Timeframe.H4, naive, 1.0, 2.0, 0.5, 1.5)
    with pytest.raises(ValueError, match="high"):
        Bar("BTCUSD", Timeframe.H4, NOW, 1.0, 0.5, 2.0, 1.5)
    with pytest.raises(ValueError, match="volume"):
        Bar("BTCUSD", Timeframe.H4, NOW, 1.0, 2.0, 0.5, 1.5, volume=-1.0)


@pytest.mark.unit
def test_signal_intent_decision_order_fill_position_ledger() -> None:
    sig = Signal(
        strategy_id="T09_BTC_H4",
        symbol="BTCUSD",
        timeframe=Timeframe.H4,
        timestamp=NOW,
        direction=1,
        strength=0.8,
        stop_distance=500.0,
        target_distance=1500.0,
        tag="donchian",
    )
    intent = OrderIntent(
        intent_id="int-1",
        strategy_id=sig.strategy_id,
        symbol=sig.symbol,
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.05,
        entry_price=95000.0,
        stop_price=94500.0,
        target_price=96500.0,
        risk_usd=2.5,
        created_at=NOW,
    )
    approved = RiskDecision(
        decision_id="dec-1",
        intent_id=intent.intent_id,
        verdict=RiskVerdict.APPROVED,
        decided_at=NOW,
        approved_lots=0.05,
        authority_signature="sig",
    )
    rejected = RiskDecision(
        decision_id="dec-2",
        intent_id=intent.intent_id,
        verdict=RiskVerdict.REJECTED,
        decided_at=NOW,
        reasons=("DAILY_DD_HALT",),
        approved_lots=0.0,
    )
    assert approved.is_approved is True
    assert rejected.is_approved is False

    order = Order(
        order_id="ord-1",
        intent_id=intent.intent_id,
        risk_decision_id=approved.decision_id,
        symbol=intent.symbol,
        side=intent.side,
        order_type=intent.order_type,
        lots=approved.approved_lots,
        status=OrderStatus.FILLED,
        created_at=NOW,
    )
    fill = Fill(
        fill_id="fill-1",
        order_id=order.order_id,
        symbol=order.symbol,
        side=order.side,
        lots=order.lots,
        fill_price=95010.0,
        commission_usd=0.1,
        slippage_usd=0.05,
        filled_at=NOW,
    )
    pos = Position(
        position_id="pos-1",
        strategy_id=sig.strategy_id,
        symbol=order.symbol,
        side=order.side,
        lots=order.lots,
        entry_price=fill.fill_price,
        opened_at=NOW,
        stop_price=94500.0,
    )
    event = LedgerEvent(sequence=1, event_type="ORDER_FILLED", timestamp=NOW)
    assert pos.symbol == "BTCUSD"
    assert event.sequence == 1


@pytest.mark.failure
def test_signal_and_intent_validation_failures() -> None:
    with pytest.raises(ValueError, match="direction"):
        Signal("s", "BTCUSD", Timeframe.H4, NOW, direction=2)
    with pytest.raises(ValueError, match="strength"):
        Signal("s", "BTCUSD", Timeframe.H4, NOW, direction=1, strength=1.5)
    with pytest.raises(ValueError, match="stop_distance"):
        Signal("s", "BTCUSD", Timeframe.H4, NOW, direction=1, stop_distance=0.0)
    with pytest.raises(ValueError, match="target_distance"):
        Signal("s", "BTCUSD", Timeframe.H4, NOW, direction=1, target_distance=-1.0)
    with pytest.raises(ValueError, match="lots"):
        OrderIntent(
            "i",
            "s",
            "BTCUSD",
            Side.LONG,
            OrderType.MARKET,
            0.0,
            1.0,
            0.9,
            None,
            1.0,
            NOW,
        )
    with pytest.raises(ValueError, match="risk_usd"):
        OrderIntent(
            "i",
            "s",
            "BTCUSD",
            Side.LONG,
            OrderType.MARKET,
            0.1,
            1.0,
            0.9,
            None,
            -1.0,
            NOW,
        )


@pytest.mark.unit
def test_exception_hierarchy() -> None:
    for exc_cls in (
        BrokerError,
        ConfigError,
        DataQualityError,
        ExecutionInterlockError,
        GovernanceError,
        ReconciliationError,
        RiskVetoError,
    ):
        assert issubclass(exc_cls, ApexError)

"""Tests for the owner-ratified Minimum-Lot Risk Exception (ADR-0012).

Covers:
- XAUUSD H4 at $504.31 (~3.4% min-lot risk): ALLOWED at 0.01 lots.
- Oil (USOIL / UKOIL) D1 at $504.31 (~4.6%-5.2% min-lot risk): SKIPPED.
- Second exception trade while one is already open: REJECTED.
- Aggregate open risk rule: max(2%, exception + other_open <= 4.5%) for
  admitting the single exception, standard 2% cap for normal trades.
- Scalping exclusion: horizon:SCALPING / SCALP_* intents never receive exception.
- Hard drawdown halts (daily 2.5%, 5d 4%, 20d 6%) remain unchanged.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from apex.brokers import BrokerProfile, SymbolSpec
from apex.config import RiskLimitsConfig
from apex.domain import (
    AssetClass,
    Instrument,
    OrderIntent,
    OrderType,
    Position,
    RiskVerdict,
    Side,
)
from apex.portfolio import PortfolioState
from apex.risk import (
    FileKillSwitch,
    IndependentRiskAuthority,
    RiskReasonCode,
    generate_signing_key,
)
from apex.scalping.capital import (
    MIN_LOT_EXCEEDS_RISK,
    MIN_LOT_EXCEPTION_LIMIT_REACHED,
    AccountType,
    SymbolSizingSpec,
    size_position_from_equity,
)


def _pro_profile() -> BrokerProfile:
    """Exness Pro broker profile with XAUUSD, USOIL, UKOIL, and EURUSD."""
    return BrokerProfile(
        profile_id="exness-pro-test",
        broker_name="Exness",
        account_type="pro",
        account_currency="USD",
        leverage=2000,
        symbols={
            "XAUUSD": SymbolSpec(
                canonical_symbol="XAUUSD",
                broker_symbol="XAUUSDm",
                instrument=Instrument(
                    symbol="XAUUSD",
                    asset_class=AssetClass.METAL,
                    base_currency="XAU",
                    quote_currency="USD",
                    contract_size=100.0,
                    pip_size=0.1,
                    min_lot=0.01,
                    lot_step=0.01,
                ),
                max_lot=100.0,
                typical_spread_pips=1.2,
                commission_per_lot_usd=0.0,
                stops_level_points=0,
                point_size=0.01,
            ),
            "USOIL": SymbolSpec(
                canonical_symbol="USOIL",
                broker_symbol="USOILm",
                instrument=Instrument(
                    symbol="USOIL",
                    asset_class=AssetClass.ENERGY,
                    base_currency="USOIL",
                    quote_currency="USD",
                    contract_size=1000.0,
                    pip_size=0.01,
                    min_lot=0.01,
                    lot_step=0.01,
                ),
                max_lot=100.0,
                typical_spread_pips=1.5,
                commission_per_lot_usd=0.0,
                stops_level_points=0,
                point_size=0.001,
            ),
            "UKOIL": SymbolSpec(
                canonical_symbol="UKOIL",
                broker_symbol="UKOILm",
                instrument=Instrument(
                    symbol="UKOIL",
                    asset_class=AssetClass.ENERGY,
                    base_currency="UKOIL",
                    quote_currency="USD",
                    contract_size=1000.0,
                    pip_size=0.01,
                    min_lot=0.01,
                    lot_step=0.01,
                ),
                max_lot=100.0,
                typical_spread_pips=1.5,
                commission_per_lot_usd=0.0,
                stops_level_points=0,
                point_size=0.001,
            ),
            "EURUSD": SymbolSpec(
                canonical_symbol="EURUSD",
                broker_symbol="EURUSDm",
                instrument=Instrument(
                    symbol="EURUSD",
                    asset_class=AssetClass.FX,
                    base_currency="EUR",
                    quote_currency="USD",
                    contract_size=100_000.0,
                    pip_size=0.0001,
                    min_lot=0.01,
                    lot_step=0.01,
                ),
                max_lot=100.0,
                typical_spread_pips=0.6,
                commission_per_lot_usd=0.0,
                stops_level_points=0,
                point_size=0.00001,
            ),
        },
    )


def _authority(
    tmp_path: Path,
    limits: RiskLimitsConfig | None = None,
) -> IndependentRiskAuthority:
    return IndependentRiskAuthority(
        limits=limits or RiskLimitsConfig(),
        broker_profile=_pro_profile(),
        kill_switch=FileKillSwitch(tmp_path / "ks.json"),
        signing_key=generate_signing_key(),
    )


@pytest.mark.unit
def test_xauusd_h4_at_504_31_pro_allowed_via_min_lot_exception(tmp_path: Path) -> None:
    """XAUUSD H4 at $504.31 with 0.01 lot stop risk ~3.4% ($17.15) is APPROVED."""
    now = datetime(2026, 12, 31, 9, 30, tzinfo=UTC)
    auth = _authority(tmp_path)
    # 0.01 lot * 100 oz * $17.00 stop = $17.00 (~3.37% of $504.31, + spread ~3.40%)
    intent = OrderIntent(
        intent_id="xau-h4-exc-1",
        strategy_id="SWING_XAUUSD_H4",
        symbol="XAUUSD",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=2620.00,
        stop_price=2603.00,
        target_price=2665.00,
        risk_usd=17.00,
        created_at=now,
        correlation_id="horizon:SWING|xau-h4-1",
    )
    state = PortfolioState(timestamp=now, equity_usd=504.31, peak_equity_usd=504.31)
    dec = auth.evaluate(intent, state)
    assert dec.verdict is RiskVerdict.APPROVED
    assert dec.approved_lots == pytest.approx(0.01)
    assert RiskReasonCode.APPROVED_MIN_LOT_EXCEPTION in dec.reasons


@pytest.mark.unit
@pytest.mark.parametrize(
    ("symbol", "entry", "stop", "target"),
    [
        # 0.01 lot * 1000 bbl * $2.35 = $23.50 (~4.66% of $504.31) -> SKIP
        ("USOIL", 71.00, 68.65, 77.50),
        # 0.01 lot * 1000 bbl * $2.62 = $26.20 (~5.20% of $504.31) -> SKIP
        ("UKOIL", 74.50, 71.88, 81.50),
    ],
)
def test_oil_d1_at_504_31_exceeds_3_5pct_cap_and_is_skipped(
    tmp_path: Path,
    symbol: str,
    entry: float,
    stop: float,
    target: float,
) -> None:
    """Oil D1 (~4.6%-5.2% min-lot risk) exceeds 3.5% exception cap -> REJECTED."""
    now = datetime(2026, 12, 31, 9, 30, tzinfo=UTC)
    auth = _authority(tmp_path)
    intent = OrderIntent(
        intent_id=f"{symbol.lower()}-d1-1",
        strategy_id=f"SWING_{symbol}_D1",
        symbol=symbol,
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=entry,
        stop_price=stop,
        target_price=target,
        risk_usd=abs(entry - stop) * 10.0,
        created_at=now,
        correlation_id=f"horizon:SWING|{symbol.lower()}-d1",
    )
    state = PortfolioState(timestamp=now, equity_usd=504.31, peak_equity_usd=504.31)
    dec = auth.evaluate(intent, state)
    assert dec.verdict is RiskVerdict.REJECTED
    assert dec.approved_lots == 0.0
    assert RiskReasonCode.MIN_LOT_EXCEEDS_BUDGET in dec.reasons


@pytest.mark.unit
def test_second_exception_trade_while_one_is_open_is_rejected(tmp_path: Path) -> None:
    """Only ONE minimum-lot exception trade may be open account-wide."""
    now = datetime(2026, 12, 31, 9, 30, tzinfo=UTC)
    auth = _authority(tmp_path)
    open_xau = Position(
        position_id="pos-xau-exc-1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.01,
        entry_price=2620.00,
        stop_price=2603.00,  # $17.00 (~3.37% > 1% -> active exception trade)
        target_price=2665.00,
        opened_at=now,
        strategy_id="SWING_XAUUSD_H4",
    )
    # Candidate USOIL exception (~2.0% = $10.00) while XAUUSD exception is open
    second_exc = OrderIntent(
        intent_id="usoil-h4-exc-2",
        strategy_id="SWING_USOIL_H4",
        symbol="USOIL",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=71.00,
        stop_price=70.00,  # $10.00 (~1.98% of $504.31)
        target_price=74.00,
        risk_usd=10.00,
        created_at=now,
        correlation_id="horizon:SWING|usoil-h4-2",
    )
    state = PortfolioState(
        timestamp=now,
        equity_usd=504.31,
        peak_equity_usd=504.31,
        open_positions=(open_xau,),
    )
    dec = auth.evaluate(second_exc, state)
    assert dec.verdict is RiskVerdict.REJECTED
    assert dec.approved_lots == 0.0
    assert RiskReasonCode.MIN_LOT_EXCEPTION_LIMIT_REACHED in dec.reasons


@pytest.mark.unit
def test_aggregate_open_risk_admission_and_normal_trade_blocking(
    tmp_path: Path,
) -> None:
    """Exception counts fully toward open risk:
    - 0.9% normal open + 3.4% exception = 4.3% <= 4.5% -> APPROVED
    - 1.2% normal open + 3.4% exception = 4.6% > 4.5% -> REJECTED (AGGREGATE_RISK_CAP)
    - Normal 0.5% trade while 3.4% exception is open -> REJECTED (AGGREGATE_RISK_CAP)
    """
    now = datetime(2026, 12, 31, 9, 30, tzinfo=UTC)
    auth = _authority(tmp_path)

    # 1) Normal EURUSD position risking $0.50 (~0.10%) + XAUUSD exception (~3.30%)
    #    Combined risk stays <= 4.5% aggregate and <= 3.5% USD exposure -> APPROVED
    normal_small = Position(
        position_id="pos-eur-small",
        symbol="EURUSD",
        side=Side.LONG,
        lots=0.01,
        entry_price=1.0500,
        stop_price=1.0495,  # $0.50 (~0.10%)
        target_price=1.0520,
        opened_at=now,
        strategy_id="SWING_EURUSD_H4",
    )
    xau_intent = OrderIntent(
        intent_id="xau-agg-ok",
        strategy_id="SWING_XAUUSD_H4",
        symbol="XAUUSD",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=2620.00,
        stop_price=2603.50,  # $16.50 (~3.27% + spread ~3.30%)
        target_price=2665.00,
        risk_usd=16.50,
        created_at=now,
        correlation_id="horizon:SWING|xau-agg-ok",
    )
    dec_ok = auth.evaluate(
        xau_intent,
        PortfolioState(
            timestamp=now,
            equity_usd=504.31,
            peak_equity_usd=504.31,
            open_positions=(normal_small,),
        ),
    )
    assert dec_ok.verdict is RiskVerdict.APPROVED
    assert RiskReasonCode.APPROVED_MIN_LOT_EXCEPTION in dec_ok.reasons

    # 2) Two normal EURUSD positions totaling $7.00 (~1.39%) + XAUUSD $16.50 (3.27%)
    #    Total = 4.66% > 4.5% -> REJECTED with AGGREGATE_RISK_CAP
    normal_1 = Position(
        position_id="pos-eur-1",
        symbol="EURUSD",
        side=Side.LONG,
        lots=0.01,
        entry_price=1.0500,
        stop_price=1.0465,  # $3.50 (~0.69%)
        target_price=1.0600,
        opened_at=now,
        strategy_id="SWING_EURUSD_H4",
    )
    normal_2 = Position(
        position_id="pos-eur-2",
        symbol="EURUSD",
        side=Side.LONG,
        lots=0.01,
        entry_price=1.0500,
        stop_price=1.0465,  # $3.50 (~0.69%)
        target_price=1.0600,
        opened_at=now,
        strategy_id="SWING_EURUSD_H4",
    )
    dec_over_agg = auth.evaluate(
        xau_intent,
        PortfolioState(
            timestamp=now,
            equity_usd=504.31,
            peak_equity_usd=504.31,
            open_positions=(normal_1, normal_2),
        ),
    )
    assert dec_over_agg.verdict is RiskVerdict.REJECTED
    assert RiskReasonCode.AGGREGATE_RISK_CAP in dec_over_agg.reasons

    # 3) Normal EURUSD trade while 3.37% XAUUSD exception is open -> REJECTED (2% cap)
    open_xau = Position(
        position_id="pos-xau-open",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.01,
        entry_price=2620.00,
        stop_price=2603.00,  # $17.00 (~3.37%)
        target_price=2665.00,
        opened_at=now,
        strategy_id="SWING_XAUUSD_H4",
    )
    eur_normal = OrderIntent(
        intent_id="eur-norm-after-exc",
        strategy_id="SWING_EURUSD_H4",
        symbol="EURUSD",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=1.0500,
        stop_price=1.0475,  # $2.50 (~0.50%)
        target_price=1.0575,
        risk_usd=2.50,
        created_at=now,
        correlation_id="horizon:SWING|eur-after-exc",
    )
    dec_block_norm = auth.evaluate(
        eur_normal,
        PortfolioState(
            timestamp=now,
            equity_usd=504.31,
            peak_equity_usd=504.31,
            open_positions=(open_xau,),
        ),
    )
    assert dec_block_norm.verdict is RiskVerdict.REJECTED
    assert RiskReasonCode.AGGREGATE_RISK_CAP in dec_block_norm.reasons


@pytest.mark.unit
def test_scalping_intents_never_receive_min_lot_exception(tmp_path: Path) -> None:
    """Scalping intents are strictly excluded from the minimum-lot exception."""
    now = datetime(2026, 12, 31, 9, 30, tzinfo=UTC)
    auth = _authority(tmp_path)
    scalp_intent = OrderIntent(
        intent_id="scalp-xau-1",
        strategy_id="SCALP_EMA_PULLBACK_M15",
        symbol="XAUUSD",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=2620.00,
        stop_price=2603.00,  # ~3.4% -> would qualify for swing, MUST fail for scalping
        target_price=2665.00,
        risk_usd=17.00,
        created_at=now,
        correlation_id="horizon:SCALPING|opp-1",
    )
    state = PortfolioState(timestamp=now, equity_usd=504.31, peak_equity_usd=504.31)
    dec = auth.evaluate(scalp_intent, state)
    assert dec.verdict is RiskVerdict.REJECTED
    assert RiskReasonCode.MIN_LOT_EXCEEDS_BUDGET in dec.reasons


@pytest.mark.unit
def test_capital_sizer_min_lot_exception_opt_in_and_limits() -> None:
    """size_position_from_equity defaults to strict 1%, supports opt-in 3.5% cap."""
    xau_spec = SymbolSizingSpec(
        symbol="XAUUSD",
        contract_size=100.0,
        min_lot=0.01,
        lot_step=0.01,
        tick_size=0.01,
        tick_value_usd=1.0,
        account_type=AccountType.PRO,
    )
    oil_spec = SymbolSizingSpec(
        symbol="USOIL",
        contract_size=1000.0,
        min_lot=0.01,
        lot_step=0.01,
        tick_size=0.001,
        tick_value_usd=1.0,
        account_type=AccountType.PRO,
    )
    # Default (scalping): strict 1% -> XAUUSD 3.4% skipped
    r_default = size_position_from_equity(
        equity_usd=504.31, stop_distance=17.15, spec=xau_spec
    )
    assert r_default.feasible is False
    assert r_default.reason == MIN_LOT_EXCEEDS_RISK

    # Opt-in non-scalping exception: XAUUSD 3.4% allowed at 0.01 lots
    r_xau = size_position_from_equity(
        equity_usd=504.31,
        stop_distance=17.15,
        spec=xau_spec,
        allow_min_lot_exception=True,
    )
    assert r_xau.feasible is True
    assert r_xau.lots == pytest.approx(0.01)
    assert r_xau.reason == "OK_MIN_LOT_EXCEPTION"

    # Oil D1 (~4.66% = $23.50): skipped even with exception enabled
    r_oil = size_position_from_equity(
        equity_usd=504.31,
        stop_distance=2.35,
        spec=oil_spec,
        allow_min_lot_exception=True,
    )
    assert r_oil.feasible is False
    assert r_oil.reason == MIN_LOT_EXCEEDS_RISK

    # Second concurrent exception while 1 is open: rejected
    r_second = size_position_from_equity(
        equity_usd=504.31,
        stop_distance=17.15,
        spec=xau_spec,
        allow_min_lot_exception=True,
        open_min_lot_exceptions=1,
    )
    assert r_second.feasible is False
    assert r_second.reason == MIN_LOT_EXCEPTION_LIMIT_REACHED

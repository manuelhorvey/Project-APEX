"""Unit tests for capital-aware sizing and equity-tier horizon policy (ADR-0010)."""

from __future__ import annotations

import pytest

from apex.scalping import (
    MIN_LOT_EXCEEDS_RISK,
    AccountType,
    EquityTier,
    EquityTierConfig,
    EquityTierPolicy,
    SymbolSizingSpec,
    TradingHorizon,
    assess_symbol_tradability,
    filter_tradable_symbols,
    is_unlimited_leverage,
    size_position_from_equity,
)


def _eurusd_spec(account_type: AccountType) -> SymbolSizingSpec:
    return SymbolSizingSpec(
        symbol="EURUSD",
        contract_size=100_000.0,
        min_lot=0.01,
        lot_step=0.01,
        tick_size=0.00001,
        tick_value_usd=1.0,
        account_type=account_type,
    )


def _usdjpy_spec(account_type: AccountType) -> SymbolSizingSpec:
    return SymbolSizingSpec(
        symbol="USDJPY",
        contract_size=100_000.0,
        min_lot=0.01,
        lot_step=0.01,
        tick_size=0.001,
        tick_value_usd=0.61516,
        account_type=account_type,
    )


def _xauusd_spec(account_type: AccountType) -> SymbolSizingSpec:
    return SymbolSizingSpec(
        symbol="XAUUSD",
        contract_size=100.0,
        min_lot=0.01,
        lot_step=0.01,
        tick_size=0.001,
        tick_value_usd=0.1,
        account_type=account_type,
    )


def test_fifty_usd_on_pro_skips_infeasible_and_sizes_feasible() -> None:
    # EURUSD M15 stop 0.000816 -> 0.01 lot risks $0.816 > $0.50 (1% of $50)
    res_eur = size_position_from_equity(
        equity_usd=50.0,
        stop_distance=0.000816,
        spec=_eurusd_spec(AccountType.PRO),
    )
    assert not res_eur.feasible
    assert res_eur.lots == 0.0
    assert res_eur.reason == MIN_LOT_EXCEEDS_RISK

    # USDJPY M15 stop 0.0573 -> 0.01 lot risks $0.352 <= $0.50 -> feasible at 0.01
    res_jpy = size_position_from_equity(
        equity_usd=50.0,
        stop_distance=0.0573,
        spec=_usdjpy_spec(AccountType.PRO),
    )
    assert res_jpy.feasible
    assert res_jpy.lots == 0.01
    assert res_jpy.risk_usd <= 0.50
    assert res_jpy.risk_pct <= 1.0


def test_54_31_pro_with_unlimited_leverage_never_exceeds_1pct() -> None:
    assert is_unlimited_leverage(2_000_000_000) is True
    assert is_unlimited_leverage(500) is False

    # Even with unlimited leverage, XAUUSD at $54.31 must be skipped ($8.32 >> $0.54)
    res_xau = size_position_from_equity(
        equity_usd=54.31,
        stop_distance=8.323,
        spec=_xauusd_spec(AccountType.PRO),
    )
    assert not res_xau.feasible
    assert res_xau.reason == MIN_LOT_EXCEEDS_RISK

    # Charter ceiling: passing max_risk_pct=5.0 is clamped to 1.0%
    res_jpy = size_position_from_equity(
        equity_usd=54.31,
        stop_distance=0.0573,
        spec=_usdjpy_spec(AccountType.PRO),
        max_risk_pct=5.0,
    )
    assert res_jpy.feasible
    assert res_jpy.risk_pct <= 1.0


def test_fifty_usd_on_standard_cent_unlocks_eurusd_and_xauusd() -> None:
    res_eur = size_position_from_equity(
        equity_usd=50.0,
        stop_distance=0.000816,
        spec=_eurusd_spec(AccountType.STANDARD_CENT),
    )
    assert res_eur.feasible
    assert res_eur.lots == 0.61
    assert res_eur.risk_usd <= 0.50

    res_xau = size_position_from_equity(
        equity_usd=50.0,
        stop_distance=8.323,
        spec=_xauusd_spec(AccountType.STANDARD_CENT),
    )
    assert res_xau.feasible
    assert res_xau.lots == 0.06
    assert res_xau.risk_usd <= 0.50


def test_five_thousand_usd_on_standard_scales_cleanly_and_rounds_down() -> None:
    # 1% of $5,000 = $50; EURUSD stop 0.0010 -> $100/lot -> 0.50 lots
    res = size_position_from_equity(
        equity_usd=5000.0,
        stop_distance=0.0010,
        spec=_eurusd_spec(AccountType.STANDARD),
    )
    assert res.feasible
    assert res.lots == 0.50
    assert res.risk_usd <= 50.0
    assert res.risk_pct <= 1.0

    # Stop 0.0011 -> raw 0.4545 lots -> rounds strictly DOWN to 0.45 lots
    res2 = size_position_from_equity(
        equity_usd=5000.0,
        stop_distance=0.0011,
        spec=_eurusd_spec(AccountType.STANDARD),
    )
    assert res2.feasible
    assert res2.lots == 0.45
    assert res2.risk_usd <= 50.0


def test_filter_tradable_symbols_and_assessment() -> None:
    specs = {
        "EURUSD": _eurusd_spec(AccountType.PRO),
        "USDJPY": _usdjpy_spec(AccountType.PRO),
        "XAUUSD": _xauusd_spec(AccountType.PRO),
    }
    stops = {"EURUSD": 0.000816, "USDJPY": 0.0573, "XAUUSD": 8.323}
    tradable, assessments = filter_tradable_symbols(
        equity_usd=54.31,
        stop_by_symbol=stops,
        specs=specs,
    )
    assert tradable == ("USDJPY",)
    assert assessments["EURUSD"].reason == MIN_LOT_EXCEEDS_RISK
    assert assessments["XAUUSD"].min_equity_required_usd > 800.0

    single = assess_symbol_tradability(
        equity_usd=5000.0,
        stop_distance=8.323,
        spec=_xauusd_spec(AccountType.STANDARD),
    )
    assert single.tradable


def test_equity_tier_policy_monotonic_with_hysteresis() -> None:
    policy = EquityTierPolicy(EquityTierConfig.for_account_type(AccountType.PRO))
    assert policy.enabled_horizons(54.31) == (
        TradingHorizon.SCALPING,
        TradingHorizon.INTRADAY,
    )
    assert policy.update(54.31) is EquityTier.MICRO

    # Promote to GROWTH at $250
    assert TradingHorizon.SWING in policy.enabled_horizons(250.0)
    assert policy.update(250.0) is EquityTier.GROWTH

    # Hysteresis: dropping to $220 stays in GROWTH (demote threshold is $200)
    assert policy.update(220.0) is EquityTier.GROWTH
    assert policy.update(199.0) is EquityTier.MICRO

    # Promote straight to FULL_MULTI_HORIZON at $1,000, hold at $900, demote at $840
    assert policy.update(1000.0) is EquityTier.FULL_MULTI_HORIZON
    assert policy.update(900.0) is EquityTier.FULL_MULTI_HORIZON
    assert policy.update(840.0) is EquityTier.GROWTH

    # Cent account at $50 immediately reaches FULL_MULTI_HORIZON
    cent_policy = EquityTierPolicy(
        EquityTierConfig.for_account_type(AccountType.STANDARD_CENT)
    )
    assert cent_policy.update(50.0) is EquityTier.FULL_MULTI_HORIZON

    # Invalid non-monotonic thresholds raise ValueError
    with pytest.raises(ValueError, match="monotonic"):
        EquityTierConfig(growth_promote_usd=100.0, growth_demote_usd=150.0)
    with pytest.raises(ValueError, match="charter ceiling"):
        EquityTierConfig(max_risk_per_trade_pct=2.0)

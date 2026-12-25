"""Tests for broker-profile layer: loading, mapping, USD/USC conversion, fail-closed sizing."""

from __future__ import annotations

import pytest

from apexbt.broker import BrokerProfile, BrokerSpecError, SymbolSpec, load_profile
from apexbt.config import ResearchOverrides
from apexbt.data import default_profiles_dir

PROFILES_DIR = default_profiles_dir()


def test_load_exness_standard_fail_closed_on_missing_volume_step() -> None:
    profile = load_profile(PROFILES_DIR / "exness-standard.json")
    assert profile.profile_id == "exness-standard"
    assert profile.account_currency == "USD"
    assert not profile.is_cent_account
    assert profile.to_broker_symbol("EURUSD") == "EURUSDm"
    assert profile.to_canonical_symbol("EURUSDm") == "EURUSD"

    # Public-web Exness profile has SYMBOL_VOLUME_STEP=null -> must fail closed!
    with pytest.raises(BrokerSpecError, match="SYMBOL_VOLUME_STEP"):
        profile.require_sizing_spec("EURUSD")


def test_load_exness_cent_with_explicit_override_and_usc_conversion() -> None:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    cent = load_profile(PROFILES_DIR / "exness-standard-cent.json", overrides=ov)
    std = load_profile(PROFILES_DIR / "exness-standard.json", overrides=ov)

    assert cent.is_cent_account
    assert cent.account_currency == "USC"
    assert cent.account_currency_unit_factor == 100.0
    assert cent.usd_to_account_ccy(5.0) == pytest.approx(500.0)
    assert cent.account_ccy_to_usd(500.0) == pytest.approx(5.0)
    assert cent.to_broker_symbol("XAUUSD") == "XAUUSDc"
    assert cent.to_canonical_symbol("XAUUSDc") == "XAUUSD"

    # NATGAS is not offered on Exness Standard Cent -> must fail closed
    with pytest.raises(BrokerSpecError, match="offered=False"):
        cent.require_sizing_spec("NATGAS")

    # Cent contract size is 1/100 of standard -> value per price unit per lot is 1/100
    fx = {"USDJPY": 150.0, "EURUSD": 1.10}
    std_eur = std.value_per_price_unit_per_lot_usd("EURUSD", fx)
    cent_eur = cent.value_per_price_unit_per_lot_usd("EURUSD", fx)
    assert std_eur == pytest.approx(100_000.0)
    assert cent_eur == pytest.approx(1_000.0)

    # XAUUSD: 100 oz standard vs 1 oz cent
    assert std.value_per_price_unit_per_lot_usd("XAUUSD", fx) == pytest.approx(100.0)
    assert cent.value_per_price_unit_per_lot_usd("XAUUSD", fx) == pytest.approx(1.0)

    # USDJPY profit currency is JPY -> converted via 1/USDJPY
    assert std.value_per_price_unit_per_lot_usd("USDJPY", fx) == pytest.approx(100_000.0 / 150.0)
    assert cent.value_per_price_unit_per_lot_usd("USDJPY", fx) == pytest.approx(1_000.0 / 150.0)

    # Applied overrides are explicitly recorded
    assert "SYMBOL_VOLUME_STEP=0.01" in cent.symbols["EURUSD"].applied_overrides


def test_tick_value_conversion_for_cent_account() -> None:
    """When live MT5 tick_size and tick_value are populated in USC, convert properly to USD."""
    spec = SymbolSpec(
        canonical="EURUSD",
        broker_symbol="EURUSDc",
        offered=True,
        contract_size=1000.0,
        volume_min=0.01,
        volume_step=0.01,
        volume_max=200.0,
        tick_size=0.00001,
        tick_value=1.0,  # 1 USC = $0.01 USD per 0.00001 move per 1 cent lot
        digits=5,
        spread_typical=None,
        swap_long=None,
        swap_short=None,
        swap_rollover_3days="Wednesday",
        stops_level=10,
        currency_base="EUR",
        currency_profit="USD",
        commission_per_lot_per_side_acct=0.0,
    )
    prof = BrokerProfile(
        profile_id="cent-live",
        broker="Exness",
        account_type="Standard Cent",
        account_currency="USC",
        account_currency_unit_factor=100.0,
        commission_per_lot_per_side_acct=0.0,
        symbol_suffix="c",
        symbols={"EURUSD": spec},
    )
    # 1.0 USC / 0.00001 = 100,000 USC per 1.0 price move = $1,000 USD per 1.0 price move
    assert prof.value_per_price_unit_per_lot_usd("EURUSD", {}) == pytest.approx(1000.0)


def test_round_volume_strictly_down() -> None:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    std = load_profile(PROFILES_DIR / "exness-standard.json", overrides=ov)
    assert std.round_volume_down("EURUSD", 0.0199) == pytest.approx(0.01)
    assert std.round_volume_down("EURUSD", 0.0099) == pytest.approx(0.0)
    assert std.round_volume_down("EURUSD", 0.05) == pytest.approx(0.05)

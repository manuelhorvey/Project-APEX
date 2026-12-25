"""Unit and failure-mode tests for apex.brokers (profiles, symbols, sizing)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from apex.brokers import (
    JsonBrokerProfileLoader,
    ProfileSymbolMapper,
    ResearchOverrides,
    account_ccy_to_usd,
    commission_round_trip_usd,
    default_pip_size,
    infer_asset_class,
    infer_currencies,
    resolve_ccy_to_usd,
    round_volume_down,
    usd_to_account_ccy,
    validate_lot_size,
    value_per_price_unit_per_lot_usd,
)
from apex.domain import AssetClass, BrokerError

REPO_PROFILES_DIR = (
    Path(__file__).resolve().parents[2] / "research" / "brokers" / "profiles"
)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("profile_id", "expected_broker", "expected_ccy", "is_cent"),
    [
        ("exness-standard", "Exness", "USD", False),
        ("exness-standard-cent", "Exness", "USC", True),
        ("exness-pro", "Exness", "USD", False),
        ("icmarkets-standard", "IC Markets", "USD", False),
    ],
)
def test_load_all_four_real_broker_profiles(
    profile_id: str,
    expected_broker: str,
    expected_ccy: str,
    is_cent: bool,
) -> None:
    loader = JsonBrokerProfileLoader(
        REPO_PROFILES_DIR,
        overrides=ResearchOverrides(volume_step_fallback=0.01),
    )
    detailed = loader.load_detailed(profile_id)
    profile = loader.load(profile_id)

    assert profile.profile_id == profile_id
    assert profile.broker_name == expected_broker
    assert profile.account_currency == expected_ccy
    assert detailed.is_cent_account is is_cent
    assert "EURUSD" in profile.symbols
    assert "XAUUSD" in profile.symbols
    assert "BTCUSD" in profile.symbols


@pytest.mark.unit
def test_symbol_mapper_canonical_aliases_and_suffixes() -> None:
    loader = JsonBrokerProfileLoader(REPO_PROFILES_DIR)

    # Exness Pro explicit canonical_to_broker (no suffix)
    pro = loader.load_detailed("exness-pro")
    assert pro.symbol_mapper.to_broker("WTI") == "USOIL"
    assert pro.symbol_mapper.to_broker("BRENT") == "UKOIL"
    assert pro.symbol_mapper.to_broker("NATGAS") == "XNGUSD"
    assert pro.symbol_mapper.to_canonical("USOIL") == "WTI"
    assert pro.symbol_mapper.to_canonical("UKOIL") == "BRENT"
    assert pro.symbol_mapper.to_canonical("XNGUSD") == "NATGAS"

    # Exness Standard Cent suffix 'c'
    cent = loader.load_detailed("exness-standard-cent")
    assert cent.symbol_mapper.to_broker("EURUSD") == "EURUSDc"
    assert cent.symbol_mapper.to_broker("WTI") == "USOILc"
    assert cent.symbol_mapper.to_canonical("EURUSDc") == "EURUSD"
    assert cent.symbol_mapper.to_canonical("USOILc") == "WTI"

    # Exness Standard suffix 'm'
    std = loader.load_detailed("exness-standard")
    assert std.symbol_mapper.to_broker("XAUUSD") == "XAUUSDm"
    assert std.symbol_mapper.to_canonical("XAUUSDm") == "XAUUSD"

    # Generic fallback mapper with suffix
    generic = ProfileSymbolMapper(symbol_suffix="m")
    assert generic.to_broker("WTI") == "USOILm"
    assert generic.to_canonical("USOILm") == "WTI"

    # Classification helpers
    assert infer_asset_class("XAUUSD") is AssetClass.METAL
    assert infer_asset_class("WTI") is AssetClass.ENERGY
    assert infer_asset_class("BTCUSD") is AssetClass.CRYPTO
    assert infer_asset_class("US500") is AssetClass.INDEX
    assert infer_asset_class("NZDJPY") is AssetClass.FX
    assert infer_currencies("NZDJPY") == ("NZD", "JPY")
    assert default_pip_size("NZDJPY") == 0.01
    assert default_pip_size("EURUSD", digits=5) == 0.0001


@pytest.mark.unit
def test_sizing_currency_rounding_and_commission() -> None:
    loader = JsonBrokerProfileLoader(
        REPO_PROFILES_DIR,
        overrides=ResearchOverrides(volume_step_fallback=0.01),
    )
    pro = loader.load_detailed("exness-pro")
    cent = loader.load_detailed("exness-standard-cent")

    fx = {"EURUSD": 1.10, "USDJPY": 150.0}
    assert resolve_ccy_to_usd("USD", fx) == 1.0
    assert resolve_ccy_to_usd("USC", fx) == 0.01
    assert resolve_ccy_to_usd("EUR", fx) == pytest.approx(1.10)
    assert resolve_ccy_to_usd("JPY", fx) == pytest.approx(1.0 / 150.0)

    assert usd_to_account_ccy(5.0, 100.0) == 500.0
    assert account_ccy_to_usd(500.0, 100.0) == 5.0

    # Exness Pro EURUSD: tick_value=1.0, tick_size=1e-5 => 100,000 USD/lot.
    val_pro = value_per_price_unit_per_lot_usd(pro, "EURUSD", fx)
    assert val_pro == pytest.approx(100_000.0)

    # Exness Standard Cent EURUSDc: contract_size=1000 => 1,000 USD/cent-lot.
    val_cent = value_per_price_unit_per_lot_usd(cent, "EURUSD", fx)
    assert val_cent == pytest.approx(1_000.0)

    # Strict downward rounding + cap at volume_max.
    assert round_volume_down(pro, 0.039, "EURUSD") == pytest.approx(0.03)
    assert round_volume_down(pro, 0.03, "EURUSD") == pytest.approx(0.03)
    assert round_volume_down(pro, -1.0, "EURUSD") == 0.0
    assert round_volume_down(pro, 9999.0, "EURUSD") == pytest.approx(200.0)

    eur_spec = pro.require_sizing_spec("EURUSD")
    assert validate_lot_size(eur_spec, 0.05) is True
    assert validate_lot_size(eur_spec, 0.005) is False
    assert validate_lot_size(eur_spec, 0.015) is False
    assert commission_round_trip_usd(pro, "EURUSD", 1.0) == 0.0


@pytest.mark.failure
def test_broker_profile_and_sizing_fail_closed(tmp_path: Path) -> None:
    loader = JsonBrokerProfileLoader(tmp_path)
    with pytest.raises(BrokerError, match="not found"):
        loader.load("does-not-exist")

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(BrokerError, match="Failed to read"):
        loader.load("bad")

    bad_schema = tmp_path / "bad-schema.json"
    bad_schema.write_text(json.dumps({"profile_id": "x"}), encoding="utf-8")
    with pytest.raises(BrokerError, match="schema validation failed"):
        loader.load("bad-schema")

    # Without volume_step_fallback, Exness Standard Cent fails closed on missing step.
    strict_loader = JsonBrokerProfileLoader(REPO_PROFILES_DIR)
    cent = strict_loader.load_detailed("exness-standard-cent")
    with pytest.raises(BrokerError, match="SYMBOL_VOLUME_STEP"):
        cent.require_sizing_spec("EURUSD")

    # Unknown currency fails closed.
    with pytest.raises(BrokerError, match="Missing FX conversion rate"):
        resolve_ccy_to_usd("CHF", {"USDJPY": 150.0})

    # Unknown symbol in explicit mapper fails closed.
    with pytest.raises(BrokerError, match="Unknown canonical symbol"):
        cent.symbol_mapper.to_broker("UNKNOWNPAIR")
    with pytest.raises(BrokerError, match="Unknown broker symbol"):
        cent.symbol_mapper.to_canonical("UNKNOWNPAIRc")

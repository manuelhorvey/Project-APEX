"""Tests for spreads, stress multipliers, commissions, slippage, swaps, triple day, gaps."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from apexbt.broker import load_profile
from apexbt.config import CostConfig, ResearchOverrides, SwapRateConfig
from apexbt.costs import (
    apply_entry_fill_price,
    apply_exit_fill_price,
    daily_swap_usd,
    effective_spread_price,
    is_weekend_gap_bar,
    round_trip_commission_usd,
)
from apexbt.data import default_profiles_dir
from apexbt.types import Side

PROFILES_DIR = default_profiles_dir()


def test_spread_priority_and_stress_multipliers() -> None:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    std = load_profile(PROFILES_DIR / "exness-standard.json", overrides=ov)

    cfg_1x = CostConfig(spread_stress_mult=1.0)
    cfg_2x = CostConfig(spread_stress_mult=2.0)

    # Bar spread column takes priority over table
    assert effective_spread_price("EURUSD", 0.00020, std, cfg_1x) == pytest.approx(0.00020)
    assert effective_spread_price("EURUSD", 0.00020, std, cfg_2x) == pytest.approx(0.00040)

    # Missing bar spread falls back to CostConfig default table
    assert effective_spread_price("EURUSD", None, std, cfg_1x) == pytest.approx(0.00010)
    assert effective_spread_price("EURUSD", None, std, cfg_2x) == pytest.approx(0.00020)

    # Entry/exit adverse fill prices
    entry_long = apply_entry_fill_price(Side.LONG, 1.1000, 0.0002, 0.00005)
    exit_long = apply_exit_fill_price(Side.LONG, 1.1000, 0.0002, 0.00005)
    assert entry_long == pytest.approx(1.10015)
    assert exit_long == pytest.approx(1.09985)


def test_commission_override_and_swap_triple_wednesday() -> None:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    std = load_profile(PROFILES_DIR / "exness-standard.json", overrides=ov)

    cfg = CostConfig(
        commission_per_lot_per_side_override=3.50,
        swaps={
            "EURUSD": SwapRateConfig(
                mode="fixed_points",
                long_points_per_day=-0.00005,
                short_points_per_day=0.00002,
            ),
            "USDJPY": SwapRateConfig(
                mode="rate_diff",
                base_rate_annual=0.045,
                quote_rate_annual=0.005,
                broker_markup_annual=0.015,
            ),
        },
    )
    # $3.50/lot/side * 2 * 0.01 lot = $0.07 round-trip
    assert round_trip_commission_usd("EURUSD", 0.01, std, cfg) == pytest.approx(0.07)

    tue = datetime(2025, 3, 11, 22, 0, tzinfo=UTC)  # Tuesday (weekday=1)
    wed = datetime(2025, 3, 12, 22, 0, tzinfo=UTC)  # Wednesday (weekday=2, triple swap!)

    val_eur = 100_000.0
    sw_tue = daily_swap_usd("EURUSD", Side.LONG, 0.01, 1.10, val_eur, tue, std, cfg)
    sw_wed = daily_swap_usd("EURUSD", Side.LONG, 0.01, 1.10, val_eur, wed, std, cfg)
    assert sw_tue == pytest.approx(-0.05)
    assert sw_wed == pytest.approx(-0.15)  # 3x on Wednesday

    # Rate-diff carry mode: long USDJPY earns (4.5% - 0.5% - 1.5%) = +2.5% annual on notional
    val_jpy = 100_000.0 / 150.0
    sw_carry_tue = daily_swap_usd("USDJPY", Side.LONG, 0.01, 150.0, val_jpy, tue, std, cfg)
    expected_daily = 1000.0 * (0.025 / 365.0)
    assert sw_carry_tue == pytest.approx(expected_daily)
    sw_carry_wed = daily_swap_usd("USDJPY", Side.LONG, 0.01, 150.0, val_jpy, wed, std, cfg)
    assert sw_carry_wed == pytest.approx(3.0 * expected_daily)


def test_weekend_gap_detection() -> None:
    fri = datetime(2025, 3, 14, 21, 0, tzinfo=UTC)
    mon = datetime(2025, 3, 17, 0, 0, tzinfo=UTC)
    tue = datetime(2025, 3, 18, 0, 0, tzinfo=UTC)
    assert is_weekend_gap_bar(fri, mon)
    assert not is_weekend_gap_bar(mon, tue)

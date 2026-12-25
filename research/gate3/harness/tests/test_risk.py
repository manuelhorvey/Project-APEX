"""Tests for owner risk limits, ATR sizing, skips, aggregate cap, DD halt, and vol overlay."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pytest

from apexbt.broker import BrokerProfile, SymbolSpec, load_profile
from apexbt.config import CostConfig, ResearchOverrides, RiskConfig, VolOverlayConfig
from apexbt.data import default_profiles_dir
from apexbt.risk import (
    DailyDrawdownTracker,
    compute_ewma_vol_scale,
    evaluate_and_size_order,
)
from apexbt.types import Position, Side, SkipReason

PROFILES_DIR = default_profiles_dir()


def _dummy_pos(pos_id: int, risk_usd: float) -> Position:
    return Position(
        position_id=pos_id,
        symbol="EURUSD",
        side=Side.LONG,
        lots=0.01,
        entry_ts=datetime(2025, 1, 2, tzinfo=UTC),
        entry_price=1.10,
        stop_price=1.095,
        target_price=None,
        initial_risk_usd=risk_usd,
        entry_cost_usd=0.05,
    )


def test_sizing_rounding_down_and_min_lot_skip() -> None:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    std = load_profile(PROFILES_DIR / "exness-standard.json", overrides=ov)
    cent = load_profile(PROFILES_DIR / "exness-standard-cent.json", overrides=ov)
    risk_cfg = RiskConfig(initial_equity_usd=500.0, include_costs_in_risk_budget=False)
    cost_cfg = CostConfig()

    # On $500, 1% = $5 budget. EURUSD with 0.0040 (40 pip) stop:
    # Standard: 1 lot = $100,000 * 0.004 = $400 risk -> raw = 5/400 = 0.0125 -> rounded DOWN = 0.01
    d_std = evaluate_and_size_order(
        symbol="EURUSD",
        equity_usd=500.0,
        open_positions=[],
        daily_halted=False,
        atr=0.0040,
        stop_distance=0.0040,
        target_distance=None,
        strength=1.0,
        vol_scale=1.0,
        bar_spread=0.0,
        fx_to_usd={"EURUSD": 1.10},
        profile=std,
        risk_cfg=risk_cfg,
        cost_cfg=cost_cfg,
    )
    assert d_std.approved
    assert d_std.lots == pytest.approx(0.01)
    assert d_std.risk_usd == pytest.approx(4.0)

    # Standard EURUSD with 0.0080 (80 pip) stop -> min lot 0.01 risks $8 > $5 -> SKIPPED
    d_skip = evaluate_and_size_order(
        symbol="EURUSD",
        equity_usd=500.0,
        open_positions=[],
        daily_halted=False,
        atr=0.0080,
        stop_distance=0.0080,
        target_distance=None,
        strength=1.0,
        vol_scale=1.0,
        bar_spread=0.0,
        fx_to_usd={"EURUSD": 1.10},
        profile=std,
        risk_cfg=risk_cfg,
        cost_cfg=cost_cfg,
    )
    assert not d_skip.approved
    assert d_skip.skip_reason == SkipReason.MIN_LOT_EXCEEDS_BUDGET

    # Same 80-pip stop on Cent: 1 cent lot risks $8 -> raw = 5/8 = 0.625 -> rounded DOWN = 0.62
    d_cent = evaluate_and_size_order(
        symbol="EURUSD",
        equity_usd=500.0,
        open_positions=[],
        daily_halted=False,
        atr=0.0080,
        stop_distance=0.0080,
        target_distance=None,
        strength=1.0,
        vol_scale=1.0,
        bar_spread=0.0,
        fx_to_usd={"EURUSD": 1.10},
        profile=cent,
        risk_cfg=risk_cfg,
        cost_cfg=cost_cfg,
    )
    assert d_cent.approved
    assert d_cent.lots == pytest.approx(0.62)
    assert d_cent.risk_usd <= 5.0


def test_min_rr_max_positions_and_aggregate_risk_cap() -> None:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    cent = load_profile(PROFILES_DIR / "exness-standard-cent.json", overrides=ov)
    risk_cfg = RiskConfig(initial_equity_usd=500.0, include_costs_in_risk_budget=False)
    cost_cfg = CostConfig()

    # Target < 2.5x stop -> MIN_RR_VIOLATION
    d_rr = evaluate_and_size_order(
        symbol="EURUSD",
        equity_usd=500.0,
        open_positions=[],
        daily_halted=False,
        atr=0.0050,
        stop_distance=0.0050,
        target_distance=0.0100,  # 2.0 R:R < 2.5
        strength=1.0,
        vol_scale=1.0,
        bar_spread=0.0,
        fx_to_usd={},
        profile=cent,
        risk_cfg=risk_cfg,
        cost_cfg=cost_cfg,
    )
    assert not d_rr.approved
    assert d_rr.skip_reason == SkipReason.MIN_RR_VIOLATION

    # 4 concurrent positions -> MAX_POSITIONS_REACHED
    d_max = evaluate_and_size_order(
        symbol="EURUSD",
        equity_usd=500.0,
        open_positions=[_dummy_pos(i, 1.0) for i in range(4)],
        daily_halted=False,
        atr=0.0050,
        stop_distance=0.0050,
        target_distance=None,
        strength=1.0,
        vol_scale=1.0,
        bar_spread=0.0,
        fx_to_usd={},
        profile=cent,
        risk_cfg=risk_cfg,
        cost_cfg=cost_cfg,
    )
    assert not d_max.approved
    assert d_max.skip_reason == SkipReason.MAX_POSITIONS_REACHED

    # 2% aggregate open risk cap ($10 on $500): with $10 already open -> AGGREGATE_RISK_CAP
    d_agg = evaluate_and_size_order(
        symbol="EURUSD",
        equity_usd=500.0,
        open_positions=[_dummy_pos(1, 5.0), _dummy_pos(2, 5.0)],
        daily_halted=False,
        atr=0.0050,
        stop_distance=0.0050,
        target_distance=None,
        strength=1.0,
        vol_scale=1.0,
        bar_spread=0.0,
        fx_to_usd={},
        profile=cent,
        risk_cfg=risk_cfg,
        cost_cfg=cost_cfg,
    )
    assert not d_agg.approved
    assert d_agg.skip_reason == SkipReason.AGGREGATE_RISK_CAP

    # With $8 open risk, remaining budget is $2 -> sized down to fit $2 instead of $5
    d_partial = evaluate_and_size_order(
        symbol="EURUSD",
        equity_usd=500.0,
        open_positions=[_dummy_pos(1, 4.0), _dummy_pos(2, 4.0)],
        daily_halted=False,
        atr=0.0050,
        stop_distance=0.0050,
        target_distance=None,
        strength=1.0,
        vol_scale=1.0,
        bar_spread=0.0,
        fx_to_usd={},
        profile=cent,
        risk_cfg=risk_cfg,
        cost_cfg=cost_cfg,
    )
    assert d_partial.approved
    assert d_partial.risk_usd <= 2.0 + 1e-9


def test_daily_dd_halt_and_reset() -> None:
    tracker = DailyDrawdownTracker(halt_pct=0.025, reset_hour_utc=22)
    t1 = datetime(2025, 3, 10, 10, 0, tzinfo=UTC)
    dd, halted = tracker.update(t1, 500.0)
    assert dd == pytest.approx(0.0)
    assert not halted

    # 2.6% drop ($13 loss) -> halted
    t2 = datetime(2025, 3, 10, 15, 0, tzinfo=UTC)
    dd, halted = tracker.update(t2, 487.0)
    assert dd == pytest.approx(13.0 / 500.0)
    assert halted

    # Even if equity recovers same day, stays halted until rollover
    t3 = datetime(2025, 3, 10, 21, 0, tzinfo=UTC)
    _, halted = tracker.update(t3, 495.0)
    assert halted

    # After 22:00 UTC rollover -> resets for new trading day
    t4 = datetime(2025, 3, 10, 22, 5, tzinfo=UTC)
    dd, halted = tracker.update(t4, 495.0)
    assert dd == pytest.approx(0.0)
    assert not halted


def test_stops_level_enforcement() -> None:
    spec = SymbolSpec(
        canonical="EURUSD",
        broker_symbol="EURUSDm",
        offered=True,
        contract_size=100_000.0,
        volume_min=0.01,
        volume_step=0.01,
        volume_max=100.0,
        tick_size=None,
        tick_value=None,
        digits=5,
        spread_typical=None,
        swap_long=None,
        swap_short=None,
        swap_rollover_3days="Wednesday",
        stops_level=50,  # 50 points = 0.00050
        currency_base="EUR",
        currency_profit="USD",
        commission_per_lot_per_side_acct=0.0,
    )
    prof = BrokerProfile(
        profile_id="test",
        broker="Test",
        account_type="Std",
        account_currency="USD",
        account_currency_unit_factor=1.0,
        commission_per_lot_per_side_acct=0.0,
        symbol_suffix="",
        symbols={"EURUSD": spec},
    )
    d = evaluate_and_size_order(
        symbol="EURUSD",
        equity_usd=500.0,
        open_positions=[],
        daily_halted=False,
        atr=0.0003,
        stop_distance=0.0003,  # < 0.0005 stops_level
        target_distance=None,
        strength=1.0,
        vol_scale=1.0,
        bar_spread=0.0,
        fx_to_usd={},
        profile=prof,
        risk_cfg=RiskConfig(),
        cost_cfg=CostConfig(),
    )
    assert not d.approved
    assert d.skip_reason == SkipReason.STOPS_LEVEL_VIOLATION


def test_ewma_vol_overlay_scales_down_in_high_vol() -> None:
    rng = np.random.default_rng(7)
    high_vol_closes = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.03, size=60)))
    low_vol_closes = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.002, size=60)))

    cfg_off = VolOverlayConfig(enabled=False)
    assert compute_ewma_vol_scale(high_vol_closes, cfg_off) == 1.0

    cfg_on = VolOverlayConfig(enabled=True, target_annual_vol=0.10, max_scale=1.0)
    s_high = compute_ewma_vol_scale(high_vol_closes, cfg_on)
    s_low = compute_ewma_vol_scale(low_vol_closes, cfg_on)
    assert 0.0 < s_high < 0.5
    assert s_low == pytest.approx(1.0)

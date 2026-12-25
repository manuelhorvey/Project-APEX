"""Integration parity tests for ``apex.portfolio`` against ``apexlive`` conventions."""

from __future__ import annotations

import math
from datetime import UTC, datetime

import pytest

from apex.domain import AssetClass, Instrument, Side, Signal, Timeframe
from apex.portfolio import (
    EqualWeightPortfolioConstructor,
    PortfolioState,
    default_shadow_portfolio_slots,
)
from apex.selection import EqualWeightSelector

NOW = datetime(2025, 1, 10, 8, 0, tzinfo=UTC)

# Exact Exness Cent/Standard contract specs from research/brokers/profiles/
BTC_CENT = Instrument("BTCUSD", AssetClass.CRYPTO, "BTC", "USD", 0.01, 0.01, 0.01, 0.01)
XAU_CENT = Instrument("XAUUSD", AssetClass.METAL, "XAU", "USD", 0.01, 1.0, 0.01, 0.01)
NZDJPY_STD = Instrument(
    "NZDJPY", AssetClass.FX, "NZD", "JPY", 0.01, 100000.0, 0.01, 0.01
)


@pytest.mark.integration
def test_equal_weight_4slot_sizing_parity_with_apexlive() -> None:
    """Verify 4-slot 0.5% sizing matches ``EqualWeightPortfolioBook``."""
    usdjpy = 158.0
    slots = default_shadow_portfolio_slots(
        btc_instrument=BTC_CENT,
        xau_instrument=XAU_CENT,
        nzdjpy_instrument=NZDJPY_STD,
        usdjpy_rate=usdjpy,
    )
    ctor = EqualWeightPortfolioConstructor(
        slots,
        max_concurrent_positions=4,
        default_entry_prices={
            "BTCUSD": 94500.0,
            "XAUUSD": 2670.0,
            "NZDJPY": 88.50,
        },
    )
    weights = EqualWeightSelector().compute_weights(
        [s.strategy_id for s in slots], timestamp=NOW
    )
    state = PortfolioState(timestamp=NOW, equity_usd=500.0, peak_equity_usd=500.0)

    # All 4 slots fire simultaneously
    signals = [
        Signal(
            "BTC_T09_H4_STOP3",
            "BTCUSD",
            Timeframe.H4,
            NOW,
            1,
            strength=0.75,
            stop_distance=2100.0,
        ),
        Signal(
            "P1_XAUUSD_T09_H4_CENT",
            "XAUUSD",
            Timeframe.H4,
            NOW,
            1,
            strength=1.0,
            stop_distance=22.0,
        ),
        Signal(
            "P1_NZDJPY_SQZ_H4_STD",
            "NZDJPY",
            Timeframe.H4,
            NOW,
            -1,
            strength=1.0,
            stop_distance=0.35,
            target_distance=0.875,
        ),
        Signal(
            "P2_BTCUSD_ROC_H4_CENT",
            "BTCUSD",
            Timeframe.H4,
            NOW,
            1,
            strength=1.0,
            stop_distance=1400.0,
        ),
    ]
    alloc = ctor.build_intents(signals, weights, state)
    assert len(alloc.intents) == 4
    by_id = {i.strategy_id: i for i in alloc.intents}

    # 1. BTC_T09_H4_STOP3: budget=$1.875, loss/lot=$21 -> 0.08 lots
    assert by_id["BTC_T09_H4_STOP3"].lots == 0.08
    assert math.isclose(by_id["BTC_T09_H4_STOP3"].risk_usd, 1.68, abs_tol=1e-9)

    # 2. XAU_T09_H4: budget = $2.50; loss/lot = 22 * 1.0 = $22 -> 0.11 lots
    assert by_id["P1_XAUUSD_T09_H4_CENT"].lots == 0.11

    # 3. NZDJPY_SQZ_H4: budget=$2.50, loss/lot=$221.52 -> 0.01 lots
    assert by_id["P1_NZDJPY_SQZ_H4_STD"].lots == 0.01
    assert by_id["P1_NZDJPY_SQZ_H4_STD"].side is Side.SHORT

    # 4. BTC_ROC_EXITS_H4: budget = $2.50; loss/lot = 1400 * 0.01 = $14 -> 0.17 lots
    assert by_id["P2_BTCUSD_ROC_H4_CENT"].lots == 0.17

    # Aggregate proposed risk <= 2% ($10 on $500 equity)
    total_risk = sum(i.risk_usd for i in alloc.intents)
    assert total_risk <= 10.0

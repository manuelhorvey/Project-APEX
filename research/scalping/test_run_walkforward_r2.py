# ruff: noqa: S101
"""Unit tests for Round 2 multi-account Exness cost model and causal helpers."""

from __future__ import annotations

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("pandas")

from research.scalping.run_walkforward import M15_UNIVERSE  # noqa: E402
from research.scalping.run_walkforward_r2 import (  # noqa: E402
    ACCOUNT_TYPES,
    CUMULATIVE_TRIALS_R2,
    EXNESS_COST_TABLE,
    R2_NEW_STUDY_TRIALS,
    transform_spread_series,
)


def test_exness_cost_table_completeness() -> None:
    symbols = {spec.symbol for spec in M15_UNIVERSE}
    for acct in ACCOUNT_TYPES:
        assert set(EXNESS_COST_TABLE[acct].keys()) == symbols
        for sym in symbols:
            c = EXNESS_COST_TABLE[acct][sym]
            assert c.typical_spread_points >= 0.0
            assert c.commission_rt_usd >= 0.0
            if acct in ("standard", "pro"):
                assert c.commission_rt_usd == 0.0
            else:
                assert c.commission_rt_usd > 0.0


def test_official_exness_commissions() -> None:
    assert EXNESS_COST_TABLE["raw_spread"]["XAUUSD"].commission_rt_usd == pytest.approx(
        7.00
    )
    assert EXNESS_COST_TABLE["zero"]["XAUUSD"].commission_rt_usd == pytest.approx(11.00)
    assert EXNESS_COST_TABLE["raw_spread"]["BTCUSD"].commission_rt_usd == pytest.approx(
        4.00
    )
    assert EXNESS_COST_TABLE["zero"]["BTCUSD"].commission_rt_usd == pytest.approx(8.75)
    assert EXNESS_COST_TABLE["raw_spread"]["EURUSD"].commission_rt_usd == pytest.approx(
        7.00
    )


def test_spread_transform_ordering() -> None:
    eur = next(s for s in M15_UNIVERSE if s.symbol == "EURUSD")
    pro_sp = np.array([6.0, 7.0, 20.0]) * eur.point_size
    std_sp = transform_spread_series(pro_sp, eur, "standard")
    raw_sp = transform_spread_series(pro_sp, eur, "raw_spread")
    zero_sp = transform_spread_series(pro_sp, eur, "zero")

    assert np.all(std_sp >= pro_sp)
    assert np.all(raw_sp <= pro_sp)
    assert zero_sp[0] == pytest.approx(0.0)
    assert zero_sp[2] > 0.0


def test_honest_trial_ledger() -> None:
    assert R2_NEW_STUDY_TRIALS == 210
    assert CUMULATIVE_TRIALS_R2 == 42_975

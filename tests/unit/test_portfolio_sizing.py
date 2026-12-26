"""Unit tests for shadow portfolio risk-budgeting allocation."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta

import pytest

from apex.domain import Bar, RiskVetoError, Timeframe
from apex.risk import (
    AllocationMode,
    LookbackMode,
    PortfolioSizingParams,
    allocate_portfolio,
    apply_weight_bounds,
    causal_daily_returns,
    effective_risk_frac,
    equal_risk_contribution_weights,
    inverse_volatility_weights,
    regularized_sample_covariance,
    risk_contributions,
    validate_allocation_weights,
)


def _bars_from_daily_closes(
    symbol: str,
    closes: list[float],
    *,
    start: datetime | None = None,
) -> list[Bar]:
    t0 = start or datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    bars: list[Bar] = []
    prev = closes[0]
    for idx, close in enumerate(closes):
        ts = t0 + timedelta(days=idx)
        bars.append(
            Bar(
                symbol=symbol,
                timeframe=Timeframe.D1,
                timestamp=ts,
                open=prev,
                high=max(prev, close) + 0.1,
                low=min(prev, close) - 0.1,
                close=close,
                volume=1.0,
            )
        )
        prev = close
    return bars


def _dated_returns(values: list[float]) -> tuple[tuple[date, float], ...]:
    start = datetime(2026, 6, 2, tzinfo=UTC).date()
    return tuple((start + timedelta(days=i), value) for i, value in enumerate(values))


@pytest.mark.unit
def test_equal_weight_default_is_uniform_and_sums_to_one() -> None:
    result = allocate_portfolio(
        book_ids=("A", "B", "C", "D"),
        returns_by_book={},
        params=PortfolioSizingParams(mode=AllocationMode.EQUAL_WEIGHT),
    )
    assert result.mode is AllocationMode.EQUAL_WEIGHT
    assert result.used_fallback_equal_weight is False
    for book_id in ("A", "B", "C", "D"):
        assert result.weights[book_id] == pytest.approx(0.25)
        assert result.effective_risk_frac[book_id] == pytest.approx(0.005)
    validate_allocation_weights(
        result.weights,
        active_books=result.active_books,
        suspended_books=result.suspended_books,
    )


@pytest.mark.unit
def test_inverse_vol_weights_prefer_lower_volatility_and_respect_bounds() -> None:
    low = [0.001, -0.001, 0.0012, -0.0008, 0.0009, -0.0011, 0.001, -0.001]
    high = [0.02, -0.018, 0.022, -0.019, 0.021, -0.02, 0.018, -0.017]
    result = allocate_portfolio(
        book_ids=("LOW", "HIGH"),
        returns_by_book={"LOW": _dated_returns(low), "HIGH": _dated_returns(high)},
        params=PortfolioSizingParams(
            mode=AllocationMode.INVERSE_VOLATILITY,
            base_risk_frac=0.01,
            min_weight=0.1,
            max_weight=0.9,
            lookback_mode=LookbackMode.STATIC,
            min_observations=5,
        ),
    )
    assert result.weights["LOW"] > result.weights["HIGH"]
    assert result.weights["LOW"] + result.weights["HIGH"] == pytest.approx(1.0)
    assert 0.1 <= result.weights["HIGH"] <= 0.9
    assert result.effective_risk_frac["LOW"] <= 0.01
    assert result.effective_risk_frac["HIGH"] <= 0.01
    raw = inverse_volatility_weights({"LOW": 0.01, "HIGH": 0.02}, ("LOW", "HIGH"))
    assert raw["LOW"] == pytest.approx(2.0 / 3.0)
    assert raw["HIGH"] == pytest.approx(1.0 / 3.0)


@pytest.mark.unit
def test_suspended_books_receive_zero_weight() -> None:
    series = _dated_returns([0.01, -0.01, 0.012, -0.008, 0.009, -0.011])
    result = allocate_portfolio(
        book_ids=("T09_BTC_H1_CENT", "XAU", "FX"),
        returns_by_book={
            "T09_BTC_H1_CENT": series,
            "XAU": series,
            "FX": series,
        },
        params=PortfolioSizingParams(
            mode=AllocationMode.INVERSE_VOLATILITY,
            suspended_books=("T09_BTC_H1_CENT",),
            lookback_mode=LookbackMode.STATIC,
        ),
    )
    assert result.weights["T09_BTC_H1_CENT"] == 0.0
    assert result.effective_risk_frac["T09_BTC_H1_CENT"] == 0.0
    assert result.weights["XAU"] + result.weights["FX"] == pytest.approx(1.0)
    validate_allocation_weights(
        result.weights,
        active_books=result.active_books,
        suspended_books=result.suspended_books,
    )


@pytest.mark.unit
def test_erc_risk_contributions_are_equal_within_tolerance() -> None:
    cov = [
        [0.04, 0.006, 0.0],
        [0.006, 0.09, 0.012],
        [0.0, 0.012, 0.16],
    ]
    weights = equal_risk_contribution_weights(
        cov, l2_tolerance=1e-12, max_iterations=500
    )
    contrib = risk_contributions(weights, cov)
    target = 1.0 / 3.0
    for value in contrib:
        assert abs(value - target) < 1e-6
    assert sum(weights) == pytest.approx(1.0)

    # Repeated solves are bitwise-identical (deterministic CCD).
    again = equal_risk_contribution_weights(cov, l2_tolerance=1e-12, max_iterations=500)
    assert again == weights


@pytest.mark.unit
def test_erc_allocator_matches_inverse_vol_when_uncorrelated() -> None:
    low = [0.01 * ((-1) ** i) for i in range(12)]
    high = [0.02 * ((-1) ** i) for i in range(12)]
    result = allocate_portfolio(
        book_ids=("LOW", "HIGH"),
        returns_by_book={"LOW": _dated_returns(low), "HIGH": _dated_returns(high)},
        params=PortfolioSizingParams(
            mode=AllocationMode.RISK_PARITY_ERC,
            lookback_mode=LookbackMode.STATIC,
            cov_ridge=1e-12,
            min_observations=5,
        ),
    )
    assert result.weights["LOW"] > result.weights["HIGH"]
    matrix = [[low[i], high[i]] for i in range(12)]
    cov = regularized_sample_covariance(matrix, ridge=1e-12)
    ordered = (result.weights["LOW"], result.weights["HIGH"])
    contrib = risk_contributions(ordered, cov)
    assert abs(contrib[0] - contrib[1]) < 1e-5


@pytest.mark.unit
def test_causal_daily_returns_exclude_current_bar() -> None:
    closes = [100.0 + i for i in range(8)]
    bars = _bars_from_daily_closes("BTCUSD", closes)
    current = bars[-1]
    causal = causal_daily_returns(bars, current_bar_timestamp=current.timestamp)
    future_shocked = [
        *bars[:-1],
        Bar(
            symbol="BTCUSD",
            timeframe=Timeframe.D1,
            timestamp=current.timestamp,
            open=current.open,
            high=10_000.0,
            low=1.0,
            close=9_999.0,
            volume=1.0,
        ),
        Bar(
            symbol="BTCUSD",
            timeframe=Timeframe.D1,
            timestamp=current.timestamp + timedelta(days=1),
            open=9_999.0,
            high=20_000.0,
            low=9_000.0,
            close=19_000.0,
            volume=1.0,
        ),
    ]
    shocked = causal_daily_returns(
        future_shocked, current_bar_timestamp=current.timestamp
    )
    assert causal == shocked
    assert all(day < current.timestamp.date() for day, _ in causal)

    params = PortfolioSizingParams(
        mode=AllocationMode.INVERSE_VOLATILITY,
        lookback_mode=LookbackMode.STATIC,
        min_observations=3,
    )
    base = allocate_portfolio(
        book_ids=("BTC",),
        returns_by_book={"BTC": causal},
        params=params,
    )
    after = allocate_portfolio(
        book_ids=("BTC",),
        returns_by_book={"BTC": shocked},
        params=params,
    )
    assert base.weights["BTC"] == after.weights["BTC"]
    assert base.vols["BTC"] == after.vols["BTC"]


@pytest.mark.unit
def test_weight_bounds_and_validation_fail_closed() -> None:
    with pytest.raises(RiskVetoError, match="infeasible"):
        apply_weight_bounds(
            {"A": 0.5, "B": 0.5},
            ("A", "B"),
            min_weight=0.0,
            max_weight=0.4,
        )
    with pytest.raises(RiskVetoError, match=r"sum to 1\.0"):
        validate_allocation_weights(
            {"A": 0.4, "B": 0.4},
            active_books=("A", "B"),
            suspended_books=(),
        )
    with pytest.raises(RiskVetoError, match=r"weight 0\.0"):
        validate_allocation_weights(
            {"A": 1.0, "B": 0.2},
            active_books=("A",),
            suspended_books=("B",),
        )
    assert effective_risk_frac(weight=0.8, n_active=2, base_risk_frac=0.01) == 0.01
    bounded = apply_weight_bounds(
        {"A": 0.95, "B": 0.05},
        ("A", "B"),
        min_weight=0.2,
        max_weight=0.8,
    )
    assert bounded["A"] == pytest.approx(0.8)
    assert bounded["B"] == pytest.approx(0.2)
    assert math.isfinite(bounded["A"])


@pytest.mark.unit
def test_params_reject_invalid_base_risk_and_duplicate_suspensions() -> None:
    with pytest.raises(RiskVetoError, match="base_risk_frac"):
        PortfolioSizingParams(base_risk_frac=0.02)
    with pytest.raises(RiskVetoError, match="duplicates"):
        PortfolioSizingParams(suspended_books=("A", "A"))

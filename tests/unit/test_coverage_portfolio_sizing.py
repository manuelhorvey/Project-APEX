"""Edge-branch coverage for shadow portfolio sizing."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta

import pytest

from apex.domain import Bar, RiskVetoError, Timeframe
from apex.risk import (
    LookbackMode,
    PortfolioSizingParams,
    allocate_portfolio,
    apply_weight_bounds,
    causal_daily_returns,
    equal_risk_contribution_weights,
    regularized_sample_covariance,
    risk_contributions,
)
from apex.risk.portfolio_sizing import (
    _align_returns,
    _normalize_positive,
    _normalize_vector,
    _sample_std,
)

T0 = datetime(2026, 6, 1, tzinfo=UTC)


def _bar(day: int, hour: int, close: float) -> Bar:
    return Bar(
        symbol="EURUSD",
        timeframe=Timeframe.H1,
        timestamp=T0 + timedelta(days=day, hours=hour),
        open=close if close > 0 else 1.0,
        high=max(close, 1.0) + 0.01,
        low=0.5,
        close=close,
        volume=1.0,
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_weight": -0.1},
        {"min_weight": float("nan")},
        {"max_weight": 0.0},
        {"max_weight": 1.5},
        {"min_weight": 0.6, "max_weight": 0.5},
        {"vol_window": 1},
        {"cov_window": 1},
        {"cov_ridge": -1.0},
        {"erc_l2_tolerance": 0.0},
        {"erc_max_iterations": 0},
        {"min_observations": 1},
    ],
)
def test_sizing_params_reject_invalid_values(kwargs: dict[str, float]) -> None:
    with pytest.raises(RiskVetoError):
        PortfolioSizingParams(**kwargs)  # type: ignore[arg-type]


def test_causal_daily_returns_skip_invalid_closes_and_keep_latest_per_day() -> None:
    bars = [
        _bar(0, 1, 1.0),
        _bar(0, 5, 1.1),
        _bar(0, 3, 1.05),
        _bar(1, 1, float("nan")),
        _bar(1, 2, 1.2),
        _bar(2, 1, 1.32),
        _bar(3, 0, 1.4),
    ]
    rets = causal_daily_returns(bars, current_bar_timestamp=T0 + timedelta(days=3))
    assert [d for d, _ in rets] == [date(2026, 6, 2), date(2026, 6, 3)]
    assert rets[0][1] == pytest.approx(1.2 / 1.1 - 1.0)


def test_sample_std_zero_variance_returns_zero() -> None:
    assert _sample_std([0.01, 0.01, 0.01]) == 0.0


def test_covariance_rejects_malformed_inputs() -> None:
    with pytest.raises(RiskVetoError, match="non-empty"):
        regularized_sample_covariance([], ridge=0.0)
    with pytest.raises(RiskVetoError, match="at least one asset"):
        regularized_sample_covariance([[]], ridge=0.0)
    with pytest.raises(RiskVetoError, match="two observations"):
        regularized_sample_covariance([[0.1, 0.2]], ridge=0.0)
    with pytest.raises(RiskVetoError, match="equal length"):
        regularized_sample_covariance([[0.1, 0.2], [0.1]], ridge=0.0)


def test_covariance_zero_variance_diagonal_gets_floor() -> None:
    cov = regularized_sample_covariance(
        [[0.0, 0.1], [0.0, -0.1], [0.0, 0.05]], ridge=0.0
    )
    assert cov[0][0] > 0.0


def test_risk_contributions_degenerate_variance_is_equal() -> None:
    rc = risk_contributions([0.5, 0.5], [[0.0, 0.0], [0.0, 0.0]])
    assert rc == pytest.approx((0.5, 0.5))


def test_erc_trivial_sizes_and_iteration_cap() -> None:
    assert (
        equal_risk_contribution_weights([], l2_tolerance=1e-10, max_iterations=10) == ()
    )
    assert equal_risk_contribution_weights(
        [[0.04]], l2_tolerance=1e-10, max_iterations=10
    ) == (1.0,)
    cov = [[0.04, 0.01, 0.0], [0.01, 0.09, 0.02], [0.0, 0.02, 0.16]]
    capped = equal_risk_contribution_weights(cov, max_iterations=1, l2_tolerance=0.0)
    assert len(capped) == 3
    assert sum(capped) == pytest.approx(1.0)
    assert all(math.isfinite(w) and w > 0.0 for w in capped)


def test_weight_bounds_edge_cases() -> None:
    assert apply_weight_bounds({}, [], min_weight=0.0, max_weight=1.0) == {}
    with pytest.raises(RiskVetoError, match="min_weight"):
        apply_weight_bounds(
            {"A": 0.5, "B": 0.5}, ["A", "B"], min_weight=0.6, max_weight=1.0
        )
    bounded = apply_weight_bounds(
        {"A": 0.8, "B": 0.15, "C": 0.05},
        ["A", "B", "C"],
        min_weight=0.1,
        max_weight=0.5,
    )
    assert sum(bounded.values()) == pytest.approx(1.0)
    assert max(bounded.values()) <= 0.5 + 1e-9
    assert min(bounded.values()) >= 0.1 - 1e-9
    pinned = apply_weight_bounds(
        {"A": 0.5, "B": 0.5}, ["A", "B"], min_weight=0.5, max_weight=0.5
    )
    assert pinned["A"] == pytest.approx(0.5)


def test_normalizers_fall_back_to_equal_weights() -> None:
    assert _normalize_positive({"A": 0.0, "B": -1.0}, ["A", "B"]) == {
        "A": 0.5,
        "B": 0.5,
    }
    assert _normalize_vector([0.0, 0.0]) == [0.5, 0.5]
    assert _align_returns({}, [], lookback_mode=LookbackMode.TRAILING, window=5) == (
        [],
        [],
    )


def test_allocate_portfolio_rejects_empty_or_duplicate_books() -> None:
    with pytest.raises(RiskVetoError, match="at least one"):
        allocate_portfolio(
            book_ids=[], returns_by_book={}, params=PortfolioSizingParams()
        )
    with pytest.raises(RiskVetoError, match="duplicates"):
        allocate_portfolio(
            book_ids=["A", "A"], returns_by_book={}, params=PortfolioSizingParams()
        )


def test_allocate_portfolio_falls_back_when_history_is_short() -> None:
    params = PortfolioSizingParams(mode="inverse_volatility")  # type: ignore[arg-type]
    result = allocate_portfolio(
        book_ids=["A", "B"],
        returns_by_book={"A": [(date(2026, 6, 1), 0.01)], "B": []},
        params=params,
    )
    assert result.used_fallback_equal_weight is True
    assert result.weights["A"] == pytest.approx(0.5)

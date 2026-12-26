"""Portfolio risk-budgeting allocator for shadow sizing.

Supports three deterministic modes:

* ``equal_weight`` — 1/N over active books (production default).
* ``inverse_volatility`` — static or trailing inverse-vol weights.
* ``risk_parity_erc`` — Equal Risk Contribution on regularized sample covariance.

All trailing windows are strictly causal: only observations with timestamp
``t < current_bar`` are used. Suspended books receive weight ``0.0``. Active
weights are validated to sum to ``1.0``. This module proposes budgets only;
``IndependentRiskAuthority`` remains the veto for 1% / 2% / 2.5% / 4-slot caps.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from types import MappingProxyType

from apex.domain import Bar, RiskVetoError

__all__ = [
    "AllocationMode",
    "LookbackMode",
    "PortfolioAllocationResult",
    "PortfolioSizingParams",
    "allocate_portfolio",
    "apply_weight_bounds",
    "causal_daily_returns",
    "effective_risk_frac",
    "equal_risk_contribution_weights",
    "inverse_volatility_weights",
    "regularized_sample_covariance",
    "risk_contributions",
    "validate_allocation_weights",
]

_WEIGHT_SUM_TOLERANCE = 1e-9
_MIN_VOL = 1e-16


class AllocationMode(StrEnum):
    """Explicit portfolio risk-budgeting modes."""

    EQUAL_WEIGHT = "equal_weight"
    INVERSE_VOLATILITY = "inverse_volatility"
    RISK_PARITY_ERC = "risk_parity_erc"


class LookbackMode(StrEnum):
    """Whether weights use the full causal history or a trailing window."""

    STATIC = "static"
    TRAILING = "trailing"


@dataclass(frozen=True, slots=True)
class PortfolioSizingParams:
    """Deterministic allocator parameters (fractions, not percent units)."""

    mode: AllocationMode = AllocationMode.EQUAL_WEIGHT
    base_risk_frac: float = 0.005
    min_weight: float = 0.0
    max_weight: float = 1.0
    suspended_books: tuple[str, ...] = ()
    lookback_mode: LookbackMode = LookbackMode.TRAILING
    vol_window: int = 20
    cov_window: int = 60
    cov_ridge: float = 1e-6
    erc_l2_tolerance: float = 1e-10
    erc_max_iterations: int = 500
    min_observations: int = 5

    def __post_init__(self) -> None:
        if not math.isfinite(self.base_risk_frac) or not (
            0.0 < self.base_risk_frac <= 0.01
        ):
            msg = "base_risk_frac must be in (0.0, 0.01]"
            raise RiskVetoError(msg)
        if not math.isfinite(self.min_weight) or self.min_weight < 0.0:
            msg = "min_weight must be finite and >= 0"
            raise RiskVetoError(msg)
        if not math.isfinite(self.max_weight) or not (0.0 < self.max_weight <= 1.0):
            msg = "max_weight must be in (0.0, 1.0]"
            raise RiskVetoError(msg)
        if self.min_weight > self.max_weight:
            msg = "min_weight cannot exceed max_weight"
            raise RiskVetoError(msg)
        if self.vol_window < 2 or self.cov_window < 2:
            msg = "vol_window and cov_window must be >= 2"
            raise RiskVetoError(msg)
        if self.cov_ridge < 0.0 or not math.isfinite(self.cov_ridge):
            msg = "cov_ridge must be finite and >= 0"
            raise RiskVetoError(msg)
        if self.erc_l2_tolerance <= 0.0 or not math.isfinite(self.erc_l2_tolerance):
            msg = "erc_l2_tolerance must be finite and positive"
            raise RiskVetoError(msg)
        if self.erc_max_iterations < 1:
            msg = "erc_max_iterations must be >= 1"
            raise RiskVetoError(msg)
        if self.min_observations < 2:
            msg = "min_observations must be >= 2"
            raise RiskVetoError(msg)
        if len(set(self.suspended_books)) != len(self.suspended_books):
            msg = "suspended_books must not contain duplicates"
            raise RiskVetoError(msg)


@dataclass(frozen=True, slots=True)
class PortfolioAllocationResult:
    """Validated allocation snapshot for one decision timestamp."""

    mode: AllocationMode
    weights: Mapping[str, float]
    vols: Mapping[str, float]
    effective_risk_frac: Mapping[str, float]
    suspended_books: tuple[str, ...]
    active_books: tuple[str, ...]
    used_fallback_equal_weight: bool
    observations_used: int
    detail: str = ""


def _ensure_utc(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        msg = "Timestamp must be timezone-aware (UTC)"
        raise RiskVetoError(msg)
    return ts.astimezone(UTC)


def causal_daily_returns(
    bars: Sequence[Bar],
    *,
    current_bar_timestamp: datetime,
) -> tuple[tuple[date, float], ...]:
    """Return UTC-date close-to-close simple returns using bars with ``t < current``.

    The current decision bar is excluded even when it is present in ``bars``.
    """
    cutoff = _ensure_utc(current_bar_timestamp)
    last_close_by_date: dict[date, tuple[datetime, float]] = {}
    for bar in bars:
        ts = _ensure_utc(bar.timestamp)
        if ts >= cutoff:
            continue
        close = float(bar.close)
        if not math.isfinite(close) or close <= 0.0:
            continue
        day = ts.date()
        previous = last_close_by_date.get(day)
        if previous is None or ts >= previous[0]:
            last_close_by_date[day] = (ts, close)

    ordered_days = sorted(last_close_by_date)
    returns: list[tuple[date, float]] = []
    for idx in range(1, len(ordered_days)):
        prev_close = last_close_by_date[ordered_days[idx - 1]][1]
        close = last_close_by_date[ordered_days[idx]][1]
        ret = (close / prev_close) - 1.0
        if math.isfinite(ret):
            returns.append((ordered_days[idx], ret))
    return tuple(returns)


def _windowed_series(
    dated_returns: Sequence[tuple[date, float]],
    *,
    lookback_mode: LookbackMode,
    window: int,
) -> tuple[tuple[date, float], ...]:
    if lookback_mode is LookbackMode.TRAILING and window > 0:
        return tuple(dated_returns[-window:])
    return tuple(dated_returns)


def _sample_std(values: Sequence[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / float(n)
    var = sum((value - mean) ** 2 for value in values) / float(n - 1)
    if var <= 0.0 or not math.isfinite(var):
        return 0.0
    return math.sqrt(var)


def inverse_volatility_weights(
    vols: Mapping[str, float],
    active_books: Sequence[str],
) -> dict[str, float]:
    """Return inverse-vol weights over ``active_books`` (unnormalized inputs OK)."""
    raw: dict[str, float] = {}
    for book_id in active_books:
        vol = float(vols.get(book_id, 0.0))
        raw[book_id] = 0.0 if (not math.isfinite(vol) or vol <= _MIN_VOL) else 1.0 / vol
    return _normalize_positive(raw, active_books)


def regularized_sample_covariance(
    aligned_returns: Sequence[Sequence[float]],
    *,
    ridge: float,
) -> list[list[float]]:
    """Sample covariance of a T x N return matrix, plus ``ridge * I``."""
    if not aligned_returns:
        msg = "aligned_returns must be non-empty"
        raise RiskVetoError(msg)
    n_obs = len(aligned_returns)
    n_assets = len(aligned_returns[0])
    if n_assets == 0:
        msg = "aligned_returns rows must contain at least one asset"
        raise RiskVetoError(msg)
    if n_obs < 2:
        msg = "sample covariance requires at least two observations"
        raise RiskVetoError(msg)
    for row in aligned_returns:
        if len(row) != n_assets:
            msg = "aligned_returns rows must have equal length"
            raise RiskVetoError(msg)

    means = [
        sum(aligned_returns[t][j] for t in range(n_obs)) / float(n_obs)
        for j in range(n_assets)
    ]
    cov = [[0.0] * n_assets for _ in range(n_assets)]
    denom = float(n_obs - 1)
    for i in range(n_assets):
        for j in range(i, n_assets):
            acc = 0.0
            for t in range(n_obs):
                acc += (aligned_returns[t][i] - means[i]) * (
                    aligned_returns[t][j] - means[j]
                )
            value = acc / denom
            cov[i][j] = value
            cov[j][i] = value
        cov[i][i] += float(ridge)
        if cov[i][i] <= 0.0 or not math.isfinite(cov[i][i]):
            cov[i][i] = max(float(ridge), _MIN_VOL)
    return cov


def _matvec(cov: Sequence[Sequence[float]], weights: Sequence[float]) -> list[float]:
    n = len(weights)
    return [sum(cov[i][j] * weights[j] for j in range(n)) for i in range(n)]


def _l2_norm(values: Sequence[float]) -> float:
    return math.sqrt(sum(value * value for value in values))


def risk_contributions(
    weights: Sequence[float],
    cov: Sequence[Sequence[float]],
) -> tuple[float, ...]:
    """Return percentage risk contributions ``w_i * (Σw)_i / (w'Σw)``."""
    sigma_w = _matvec(cov, weights)
    variance = sum(weights[i] * sigma_w[i] for i in range(len(weights)))
    if variance <= 0.0 or not math.isfinite(variance):
        n = max(len(weights), 1)
        return tuple(1.0 / float(n) for _ in weights)
    return tuple(weights[i] * sigma_w[i] / variance for i in range(len(weights)))


def equal_risk_contribution_weights(
    cov: Sequence[Sequence[float]],
    *,
    l2_tolerance: float,
    max_iterations: int,
) -> tuple[float, ...]:
    """Solve long-only ERC via cyclical coordinate descent (Roncalli CCD).

    Convergence is declared when the L2 norm of successive weight vectors is
    below ``l2_tolerance``. Iteration order is deterministic.
    """
    n = len(cov)
    if n == 0:
        return ()
    if n == 1:
        return (1.0,)
    budget = 1.0 / float(n)
    y = [math.sqrt(budget / max(cov[i][i], _MIN_VOL)) for i in range(n)]
    prev_w = _normalize_vector(y)

    for _ in range(max_iterations):
        for i in range(n):
            sigma_ii = max(cov[i][i], _MIN_VOL)
            cross = sum(cov[i][j] * y[j] for j in range(n) if j != i)
            disc = cross * cross + 4.0 * sigma_ii * budget
            y[i] = (-cross + math.sqrt(max(disc, 0.0))) / (2.0 * sigma_ii)
            if y[i] <= 0.0 or not math.isfinite(y[i]):
                y[i] = math.sqrt(budget / sigma_ii)
        weights = _normalize_vector(y)
        delta = [weights[i] - prev_w[i] for i in range(n)]
        if _l2_norm(delta) <= l2_tolerance:
            return tuple(weights)
        prev_w = weights
    return tuple(prev_w)


def apply_weight_bounds(
    raw_weights: Mapping[str, float],
    active_books: Sequence[str],
    *,
    min_weight: float,
    max_weight: float,
) -> dict[str, float]:
    """Project active weights onto the simplex with box constraints."""
    n_active = len(active_books)
    if n_active == 0:
        return {}
    if max_weight * float(n_active) + _WEIGHT_SUM_TOLERANCE < 1.0:
        msg = (
            f"max_weight {max_weight} is infeasible for {n_active} active books "
            "(max_weight * n_active must be >= 1)"
        )
        raise RiskVetoError(msg)
    if min_weight * float(n_active) - _WEIGHT_SUM_TOLERANCE > 1.0:
        msg = (
            f"min_weight {min_weight} is infeasible for {n_active} active books "
            "(min_weight * n_active must be <= 1)"
        )
        raise RiskVetoError(msg)

    weights = {
        book_id: max(0.0, float(raw_weights.get(book_id, 0.0)))
        for book_id in active_books
    }
    weights = _normalize_positive(weights, active_books)

    for _ in range(32):
        clipped = {
            book_id: min(max_weight, max(min_weight, weights[book_id]))
            for book_id in active_books
        }
        total = sum(clipped.values())
        if abs(total - 1.0) <= 1e-12:
            return clipped
        free = [
            book_id
            for book_id in active_books
            if min_weight < clipped[book_id] < max_weight
        ]
        residual = 1.0 - total
        if not free:
            # Bounds bind everywhere; renormalize within the feasible box.
            return _normalize_positive(clipped, active_books)
        free_total = sum(clipped[book_id] for book_id in free)
        if free_total <= 0.0:
            share = residual / float(len(free))
            for book_id in free:
                clipped[book_id] += share
        else:
            for book_id in free:
                clipped[book_id] += residual * (clipped[book_id] / free_total)
        weights = clipped
    return _normalize_positive(weights, active_books)


def validate_allocation_weights(
    weights: Mapping[str, float],
    *,
    active_books: Sequence[str],
    suspended_books: Sequence[str],
) -> None:
    """Raise ``RiskVetoError`` unless suspended weights are 0 and active sum to 1."""
    for book_id in suspended_books:
        weight = float(weights.get(book_id, 0.0))
        if abs(weight) > _WEIGHT_SUM_TOLERANCE:
            msg = f"Suspended book {book_id!r} must have weight 0.0, got {weight}"
            raise RiskVetoError(msg)
    if not active_books:
        return
    total = 0.0
    for book_id in active_books:
        weight = float(weights.get(book_id, 0.0))
        if not math.isfinite(weight) or weight < -_WEIGHT_SUM_TOLERANCE:
            msg = f"Active book {book_id!r} has invalid weight {weight}"
            raise RiskVetoError(msg)
        total += weight
    if abs(total - 1.0) > 1e-8:
        msg = f"Active book weights must sum to 1.0, got {total}"
        raise RiskVetoError(msg)


def effective_risk_frac(
    *,
    weight: float,
    n_active: int,
    base_risk_frac: float,
    max_risk_per_trade_frac: float = 0.01,
) -> float:
    """Map a budget weight to per-trade risk, capped at the 1% owner limit."""
    if n_active <= 0 or weight <= 0.0:
        return 0.0
    scaled = base_risk_frac * weight * float(n_active)
    return min(max_risk_per_trade_frac, max(0.0, scaled))


def _normalize_positive(
    raw: Mapping[str, float],
    keys: Sequence[str],
) -> dict[str, float]:
    total = sum(max(0.0, float(raw.get(key, 0.0))) for key in keys)
    if total <= 0.0:
        equal = 1.0 / float(len(keys))
        return dict.fromkeys(keys, equal)
    return {key: max(0.0, float(raw.get(key, 0.0))) / total for key in keys}


def _normalize_vector(values: Sequence[float]) -> list[float]:
    total = sum(max(0.0, value) for value in values)
    n = len(values)
    if total <= 0.0:
        return [1.0 / float(n)] * n
    return [max(0.0, value) / total for value in values]


def _align_returns(
    returns_by_book: Mapping[str, Sequence[tuple[date, float]]],
    active_books: Sequence[str],
    *,
    lookback_mode: LookbackMode,
    window: int,
) -> tuple[list[date], list[list[float]]]:
    windowed: dict[str, dict[date, float]] = {}
    for book_id in active_books:
        series = _windowed_series(
            returns_by_book.get(book_id, ()),
            lookback_mode=lookback_mode,
            window=window,
        )
        windowed[book_id] = dict(series)

    if not active_books:
        return [], []
    common: set[date] | None = None
    for book_id in active_books:
        days = set(windowed[book_id])
        common = days if common is None else (common & days)
    ordered = sorted(common or ())
    matrix = [[windowed[book_id][day] for book_id in active_books] for day in ordered]
    return ordered, matrix


def allocate_portfolio(
    *,
    book_ids: Sequence[str],
    returns_by_book: Mapping[str, Sequence[tuple[date, float]]],
    params: PortfolioSizingParams,
    suspended_books: Sequence[str] | None = None,
) -> PortfolioAllocationResult:
    """Compute deterministic risk-budget weights for ``book_ids``."""
    if not book_ids:
        msg = "allocate_portfolio requires at least one book_id"
        raise RiskVetoError(msg)
    if len(set(book_ids)) != len(book_ids):
        msg = "book_ids must not contain duplicates"
        raise RiskVetoError(msg)

    suspended = tuple(
        book_id
        for book_id in book_ids
        if book_id in set(suspended_books or params.suspended_books)
    )
    suspended_set = set(suspended)
    requested_active = tuple(
        book_id for book_id in book_ids if book_id not in suspended_set
    )

    vols: dict[str, float] = dict.fromkeys(book_ids, 0.0)
    usable_active: list[str] = []
    window = (
        params.cov_window
        if params.mode is AllocationMode.RISK_PARITY_ERC
        else params.vol_window
    )
    for book_id in requested_active:
        series = _windowed_series(
            returns_by_book.get(book_id, ()),
            lookback_mode=params.lookback_mode,
            window=window,
        )
        values = [ret for _, ret in series]
        vols[book_id] = _sample_std(values)
        if len(values) >= params.min_observations and vols[book_id] > _MIN_VOL:
            usable_active.append(book_id)

    used_fallback = False
    observations_used = 0
    raw_active: dict[str, float]

    if params.mode is AllocationMode.EQUAL_WEIGHT or not usable_active:
        active = requested_active
        raw_active = dict.fromkeys(active, 1.0)
        used_fallback = (
            params.mode is not AllocationMode.EQUAL_WEIGHT and not usable_active
        )
        detail = (
            "equal_weight"
            if params.mode is AllocationMode.EQUAL_WEIGHT
            else "insufficient causal history; fell back to equal_weight"
        )
    elif params.mode is AllocationMode.INVERSE_VOLATILITY:
        active = tuple(usable_active)
        raw_active = inverse_volatility_weights(vols, active)
        observations_used = min(
            len(
                _windowed_series(
                    returns_by_book.get(book_id, ()),
                    lookback_mode=params.lookback_mode,
                    window=params.vol_window,
                )
            )
            for book_id in active
        )
        detail = "inverse_volatility"
    else:
        active = tuple(usable_active)
        _, matrix = _align_returns(
            returns_by_book,
            active,
            lookback_mode=params.lookback_mode,
            window=params.cov_window,
        )
        observations_used = len(matrix)
        if observations_used < params.min_observations:
            raw_active = dict.fromkeys(requested_active, 1.0)
            active = requested_active
            used_fallback = True
            detail = (
                "insufficient aligned covariance history; fell back to equal_weight"
            )
        else:
            cov = regularized_sample_covariance(matrix, ridge=params.cov_ridge)
            erc = equal_risk_contribution_weights(
                cov,
                l2_tolerance=params.erc_l2_tolerance,
                max_iterations=params.erc_max_iterations,
            )
            raw_active = {book_id: erc[idx] for idx, book_id in enumerate(active)}
            detail = "risk_parity_erc"

    bounded = apply_weight_bounds(
        raw_active,
        active,
        min_weight=params.min_weight,
        max_weight=params.max_weight,
    )
    weights = dict.fromkeys(book_ids, 0.0)
    for book_id, weight in bounded.items():
        weights[book_id] = weight

    validate_allocation_weights(weights, active_books=active, suspended_books=suspended)

    n_active = len(active)
    effective = {
        book_id: effective_risk_frac(
            weight=weights[book_id],
            n_active=n_active,
            base_risk_frac=params.base_risk_frac,
        )
        for book_id in book_ids
    }
    return PortfolioAllocationResult(
        mode=params.mode,
        weights=MappingProxyType(weights),
        vols=MappingProxyType(vols),
        effective_risk_frac=MappingProxyType(effective),
        suspended_books=suspended,
        active_books=tuple(active),
        used_fallback_equal_weight=used_fallback,
        observations_used=observations_used,
        detail=detail,
    )

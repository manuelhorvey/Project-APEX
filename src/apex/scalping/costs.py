"""Spread-, commission-, and slippage-adjusted expectancy calculations."""

from __future__ import annotations

import math

from apex.scalping.types import CostAdjustedExpectancy

__all__ = [
    "compute_cost_adjusted_expectancy",
]


def compute_cost_adjusted_expectancy(
    *,
    stop_distance: float,
    target_distance: float,
    spread_price: float,
    point_size: float,
    contract_size: float,
    lots: float,
    quote_to_usd: float = 1.0,
    commission_per_lot_usd: float = 0.0,
    expected_slippage_points: float = 2.0,
    win_prob_estimate: float = 0.35,
    min_net_rr: float = 2.5,
    max_cost_to_reward_ratio: float = 0.35,
) -> CostAdjustedExpectancy:
    """Compute full post-cost expectancy for a candidate scalping setup.

    Accounts for entry+exit spread, round-turn commission, and round-turn slippage
    (2 * expected_slippage_points). Fails closed (is_positive=False) on invalid
    inputs, sub-minimum net R:R, excessive cost drag, or non-positive net EV.
    """
    if (
        stop_distance <= 0.0
        or target_distance <= 0.0
        or lots <= 0.0
        or contract_size <= 0.0
        or quote_to_usd <= 0.0
        or point_size <= 0.0
        or not (0.0 < win_prob_estimate < 1.0)
        or any(
            not math.isfinite(x)
            for x in (
                stop_distance,
                target_distance,
                spread_price,
                commission_per_lot_usd,
                expected_slippage_points,
                quote_to_usd,
            )
        )
    ):
        return CostAdjustedExpectancy(
            lots=max(lots, 0.0),
            gross_reward_usd=0.0,
            gross_risk_usd=0.0,
            spread_cost_usd=0.0,
            commission_usd=0.0,
            slippage_cost_usd=0.0,
            total_cost_usd=0.0,
            net_reward_usd=0.0,
            net_risk_usd=0.0,
            net_rr=0.0,
            win_prob_estimate=win_prob_estimate,
            expected_value_usd=-1.0,
            cost_to_reward_ratio=1.0,
            is_positive=False,
        )

    usd_per_price_unit = contract_size * lots * quote_to_usd
    gross_reward_usd = target_distance * usd_per_price_unit
    gross_risk_usd = stop_distance * usd_per_price_unit

    spread_cost_usd = max(spread_price, 0.0) * usd_per_price_unit
    commission_usd = max(commission_per_lot_usd, 0.0) * lots
    slippage_price = 2.0 * max(expected_slippage_points, 0.0) * point_size
    slippage_cost_usd = slippage_price * usd_per_price_unit
    total_cost_usd = spread_cost_usd + commission_usd + slippage_cost_usd

    net_reward_usd = gross_reward_usd - total_cost_usd
    net_risk_usd = gross_risk_usd + total_cost_usd
    net_rr = net_reward_usd / net_risk_usd if net_risk_usd > 0.0 else 0.0
    cost_to_reward_ratio = (
        total_cost_usd / gross_reward_usd if gross_reward_usd > 0.0 else 1.0
    )

    expected_value_usd = (
        win_prob_estimate * net_reward_usd - (1.0 - win_prob_estimate) * net_risk_usd
    )
    is_positive = (
        net_reward_usd > 0.0
        and net_rr >= min_net_rr
        and cost_to_reward_ratio <= max_cost_to_reward_ratio
        and expected_value_usd > 0.0
    )
    return CostAdjustedExpectancy(
        lots=lots,
        gross_reward_usd=round(gross_reward_usd, 6),
        gross_risk_usd=round(gross_risk_usd, 6),
        spread_cost_usd=round(spread_cost_usd, 6),
        commission_usd=round(commission_usd, 6),
        slippage_cost_usd=round(slippage_cost_usd, 6),
        total_cost_usd=round(total_cost_usd, 6),
        net_reward_usd=round(net_reward_usd, 6),
        net_risk_usd=round(net_risk_usd, 6),
        net_rr=round(net_rr, 6),
        win_prob_estimate=win_prob_estimate,
        expected_value_usd=round(expected_value_usd, 6),
        cost_to_reward_ratio=round(cost_to_reward_ratio, 6),
        is_positive=is_positive,
    )

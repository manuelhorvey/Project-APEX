"""Factory assembling the pre-registered APEX live shadow strategy registry."""

from __future__ import annotations

from pathlib import Path

from apex.domain import Timeframe
from apex.governance import LifecycleStatus
from apex.observability import MetricsRegistry
from apex.strategies.btc_challengers import (
    BtcRocTrendStrategy,
    BtcVolExpansionStrategy,
)
from apex.strategies.donchian import (
    T09DonchianEnsembleStrategy,
    T09ReplicaStrategy,
    XauT09DonchianStrategy,
)
from apex.strategies.interfaces import Strategy
from apex.strategies.mean_reversion import build_mr_diversifier_strategies
from apex.strategies.registry import InMemoryStrategyRegistry
from apex.strategies.session_orb import SessionOrbStrategy
from apex.strategies.squeeze import VolSqueezeBreakoutStrategy

__all__ = ["build_shadow_strategy_registry"]


def build_shadow_strategy_registry(
    *,
    catalog_path: Path | None = None,
    metrics: MetricsRegistry | None = None,
    include_portfolio_replica: bool = True,
    include_mr_diversifiers: bool = False,
) -> InMemoryStrategyRegistry:
    """Build an ``InMemoryStrategyRegistry`` with all pre-registered shadow strategies.

    Parameters match ``research/live/forecasts/T09_btc_cent_forecast.json`` and
    ``research/live/forecasts/shadow_candidates_p1_p3_forecast.json``.
    """
    registry = InMemoryStrategyRegistry(metrics=metrics)
    if catalog_path is not None:
        registry.load_catalog(catalog_path)

    strategies: list[Strategy] = [
        # Reference BTC T09 Donchian ensemble (D1 / H4 / H1)
        T09DonchianEnsembleStrategy(
            strategy_id="T09_BTC_D1_CENT",
            timeframe=Timeframe.D1,
            channels=(10, 20, 40, 80),
            stop_atr_mult=2.0,
            mode="long_short",
            symbol="BTCUSD",
            status=LifecycleStatus.SHADOW,
        ),
        T09DonchianEnsembleStrategy(
            strategy_id="T09_BTC_H4_CENT",
            timeframe=Timeframe.H4,
            channels=(20, 40, 80, 160),
            stop_atr_mult=3.0,
            mode="long_short",
            symbol="BTCUSD",
            status=LifecycleStatus.SHADOW,
        ),
        T09DonchianEnsembleStrategy(
            strategy_id="T09_BTC_H1_CENT",
            timeframe=Timeframe.H1,
            channels=(48, 96, 192, 384),
            stop_atr_mult=3.0,
            mode="long_only",
            symbol="BTCUSD",
            status=LifecycleStatus.SHADOW,
        ),
        # P1 candidates
        VolSqueezeBreakoutStrategy(
            strategy_id="P1_NZDJPY_SQZ_H4_STD",
            symbol="NZDJPY",
            timeframe=Timeframe.H4,
            pct_win=60,
            bo_n=10,
            exit_mode="fixed_2p5r",
            stop_atr_mult=1.5,
            status=LifecycleStatus.SHADOW,
        ),
        XauT09DonchianStrategy(
            strategy_id="P1_XAUUSD_T09_H4_CENT",
            symbol="XAUUSD",
            timeframe=Timeframe.H4,
            channels=((20, 10),),
            exit_mode="atr_trail",
            stop_atr_mult=2.0,
            status=LifecycleStatus.SHADOW,
        ),
        # P2 & P3 BTC challengers
        BtcRocTrendStrategy(
            strategy_id="P2_BTCUSD_ROC_H4_CENT",
            symbol="BTCUSD",
            timeframe=Timeframe.H4,
            roc_d=20,
            trend_d=100,
            stop_atr_mult=2.0,
            mode="long_short",
            exit_mode="trail",
            trail_k=2.5,
            status=LifecycleStatus.SHADOW,
        ),
        BtcVolExpansionStrategy(
            strategy_id="P3_BTCUSD_VOLEXP_H4_CENT",
            symbol="BTCUSD",
            timeframe=Timeframe.H4,
            k=1.0,
            n_d=20,
            stop_atr_mult=2.0,
            mode="long_short",
            exit_mode="time",
            time_bars=120,
            status=LifecycleStatus.SHADOW,
        ),
        # P3 USDJPY Session ORBs
        SessionOrbStrategy(
            strategy_id="P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
            symbol="USDJPY",
            timeframe=Timeframe.M15,
            session_name="ORB_LONDON",
            range_start_h=7,
            range_end_h=8,
            entry_end_h=12,
            flat_h=17,
            exit_mode="time_stop",
            status=LifecycleStatus.SHADOW,
        ),
        SessionOrbStrategy(
            strategy_id="P3_USDJPY_ORBASIA_M15_STD",
            symbol="USDJPY",
            timeframe=Timeframe.M15,
            session_name="ORB_ASIAN",
            range_start_h=0,
            range_end_h=6,
            entry_end_h=11,
            flat_h=17,
            exit_mode="time_stop",
            status=LifecycleStatus.SHADOW,
        ),
    ]
    if include_portfolio_replica:
        strategies.append(
            T09ReplicaStrategy(
                strategy_id="BTC_T09_H4_STOP3",
                timeframe=Timeframe.H4,
                channels=(20, 40, 80, 160),
                stop_atr_mult=3.0,
                mode="long_short",
                symbol="BTCUSD",
                status=LifecycleStatus.SHADOW,
            )
        )
    if include_mr_diversifiers:
        strategies.extend(build_mr_diversifier_strategies())
    for strategy in strategies:
        registry.register(strategy)
    return registry

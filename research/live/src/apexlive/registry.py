"""Strategy registry and Gate 3 survivor T09 BTC Donchian Ensemble configs."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import numpy as np
from apexbt.config import BacktestConfig, CostConfig, RiskConfig, SwapRateConfig, VolOverlayConfig
from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Signal

from apexlive.feed import get_timeframe_spec


def _atr(view: BarHistoryView, period: int = 14) -> float:
    n = len(view)
    if n < 2:
        return 0.0
    h = view.high
    lo = view.low
    c = view.close
    tr = np.maximum(
        h[1:] - lo[1:],
        np.maximum(np.abs(h[1:] - c[:-1]), np.abs(lo[1:] - c[:-1])),
    )
    window = tr[-period:] if len(tr) >= period else tr
    return float(np.mean(window)) if len(window) > 0 else 0.0


class T09BTCDonchianEnsembleStrategy(Strategy):
    """T09: 4-channel Donchian breakout ensemble (Gate 3 BTC Cent survivor).

    Exact causal implementation matching Gate 3 Specialist A (research/gate3/strategies/A-trend).
    """

    name = "T09_BTC_DONCHIAN_ENSEMBLE"

    def __init__(
        self,
        channels: tuple[int, ...] = (10, 20, 40, 80),
        stop_atr_mult: float = 2.0,
        mode: str = "long_short",
        symbol: str = "BTCUSD",
    ) -> None:
        if mode not in ("long_short", "long_only"):
            raise ValueError("mode must be 'long_short' or 'long_only'")
        self.channels = tuple(int(c) for c in channels)
        self.max_ch = max(self.channels)
        self.stop_atr_mult = float(stop_atr_mult)
        self.mode = mode
        self.symbol = symbol
        self._ch_state: dict[int, int] = {c: 0 for c in self.channels}

    def params(self) -> dict[str, Any]:
        return {
            "channels": list(self.channels),
            "stop_atr_mult": self.stop_atr_mult,
            "mode": self.mode,
            "symbol": self.symbol,
        }

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        view = history.get(self.symbol)
        if view is None:
            return []
        n = len(view)
        if n <= self.max_ch + 1 or n < 15:
            return []

        highs = view.high
        lows = view.low
        c_now = float(view.close[-1])

        for length in self.channels:
            hh = float(np.max(highs[-length - 1 : -1]))
            ll = float(np.min(lows[-length - 1 : -1]))
            mid = 0.5 * (hh + ll)
            st = self._ch_state[length]
            if c_now > hh:
                st = 1
            elif c_now < ll:
                st = -1 if self.mode == "long_short" else 0
            elif st == 1 and c_now < mid or st == -1 and c_now > mid:
                st = 0
            self._ch_state[length] = st

        score = sum(self._ch_state.values()) / float(len(self.channels))
        if abs(score) < 0.25:
            return [
                Signal(
                    symbol=self.symbol,
                    direction=0,
                    strength=1.0,
                    stop_distance=None,
                    tag="t09_flat",
                )
            ]

        direction = 1 if score > 0.0 else -1
        atr = _atr(view, 14)
        stop_dist = atr * self.stop_atr_mult if atr > 0.0 else None
        strength = min(1.0, max(0.25, abs(score)))

        return [
            Signal(
                symbol=self.symbol,
                direction=direction,
                strength=strength,
                stop_distance=stop_dist,
                target_distance=None,
                tag=f"t09_{self.mode}_s{score:+.2f}",
            )
        ]


@dataclass(frozen=True, slots=True)
class StrategySpec:
    """Registered strategy configuration eligible for live shadow execution."""

    config_id: str
    strategy_id: str
    symbol: str
    timeframe: str
    profile_id: str
    params: dict[str, Any]
    warmup_bars: int
    status: str
    builder: Callable[[], Strategy]


class StrategyRegistry:
    """Extensible registry of strategy configurations for Engine 02 live shadow mode."""

    def __init__(self) -> None:
        self._specs: dict[str, StrategySpec] = {}

    def register(self, spec: StrategySpec) -> None:
        if spec.config_id in self._specs:
            raise ValueError(f"Strategy config '{spec.config_id}' is already registered")
        self._specs[spec.config_id] = spec

    def get(self, config_id: str) -> StrategySpec:
        if config_id not in self._specs:
            raise KeyError(
                f"Unknown strategy config '{config_id}'; available: {sorted(self._specs)}"
            )
        return self._specs[config_id]

    def list_specs(self) -> list[StrategySpec]:
        return [self._specs[k] for k in sorted(self._specs)]

    def build(self, config_id: str) -> Strategy:
        return self.get(config_id).builder()


def build_btc_cent_backtest_config(
    timeframe: str,
    *,
    initial_equity_usd: float = 500.0,
    spread_stress_mult: float = 1.0,
    btc_swap_markup_annual: float = 0.05,
) -> BacktestConfig:
    """Build exact Gate 3 BacktestConfig for BTCUSD on Exness Standard Cent."""
    spec = get_timeframe_spec(timeframe)
    costs = CostConfig(
        spread_stress_mult=spread_stress_mult,
        swaps={
            "BTCUSD": SwapRateConfig(
                mode="rate_diff",
                base_rate_annual=0.0,
                quote_rate_annual=0.0,
                broker_markup_annual=btc_swap_markup_annual,
            )
        },
    )
    risk = RiskConfig(
        initial_equity_usd=initial_equity_usd,
        risk_per_trade_pct=0.01,
        max_aggregate_open_risk_pct=0.02,
        max_concurrent_positions=4,
        daily_dd_halt_pct=0.025,
    )
    return BacktestConfig(
        timeframe=spec.name,
        bars_per_year=float(spec.bars_per_year),
        risk=risk,
        costs=costs,
        vol_overlay=VolOverlayConfig(enabled=False),
    )


def default_registry() -> StrategyRegistry:
    """Return registry pre-populated with the Gate 3 T09 BTC Cent survivor configs."""
    reg = StrategyRegistry()

    reg.register(
        StrategySpec(
            config_id="T09_BTC_D1_CENT",
            strategy_id="T09_BTC_DONCHIAN_ENSEMBLE",
            symbol="BTCUSD",
            timeframe="D1",
            profile_id="exness-standard-cent",
            params={"channels": [10, 20, 40, 80], "stop_atr_mult": 2.0, "mode": "long_short"},
            warmup_bars=130,
            status="shadow_candidate",
            builder=lambda: T09BTCDonchianEnsembleStrategy(
                channels=(10, 20, 40, 80),
                stop_atr_mult=2.0,
                mode="long_short",
                symbol="BTCUSD",
            ),
        )
    )

    reg.register(
        StrategySpec(
            config_id="T09_BTC_H4_CENT",
            strategy_id="T09_BTC_DONCHIAN_ENSEMBLE",
            symbol="BTCUSD",
            timeframe="H4",
            profile_id="exness-standard-cent",
            params={"channels": [20, 40, 80, 160], "stop_atr_mult": 3.0, "mode": "long_short"},
            warmup_bars=350,
            status="shadow_candidate",
            builder=lambda: T09BTCDonchianEnsembleStrategy(
                channels=(20, 40, 80, 160),
                stop_atr_mult=3.0,
                mode="long_short",
                symbol="BTCUSD",
            ),
        )
    )

    reg.register(
        StrategySpec(
            config_id="T09_BTC_H1_CENT",
            strategy_id="T09_BTC_DONCHIAN_ENSEMBLE",
            symbol="BTCUSD",
            timeframe="H1",
            profile_id="exness-standard-cent",
            params={"channels": [48, 96, 192, 384], "stop_atr_mult": 3.0, "mode": "long_only"},
            warmup_bars=420,
            status="shadow_candidate",
            builder=lambda: T09BTCDonchianEnsembleStrategy(
                channels=(48, 96, 192, 384),
                stop_atr_mult=3.0,
                mode="long_only",
                symbol="BTCUSD",
            ),
        )
    )

    return reg

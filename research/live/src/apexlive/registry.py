"""Strategy registry and Gate 3 survivor T09 BTC Donchian Ensemble configs."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from apexbt.config import (
    BacktestConfig,
    CostConfig,
    RiskConfig,
    RollingDrawdownWindow,
    SwapRateConfig,
    VolOverlayConfig,
)
from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Signal

from apexlive.feed import get_timeframe_spec

APPROVED_ROLLING_DD_WINDOWS: tuple[tuple[int, float], ...] = ((5, 0.04), (20, 0.06))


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
    # Shadow-candidate metadata (defaults keep the original BTC T09 behaviour).
    feed: str = "binance"  # "binance" | "mt5"
    aux_symbols: tuple[str, ...] = ()  # conversion series fed alongside (never traded)
    risk_per_trade_pct: float = 0.01
    rolling_dd_windows: tuple[tuple[int, float], ...] | None = APPROVED_ROLLING_DD_WINDOWS
    swap: tuple[float, float, float] | None = None  # (base, quote, markup) annual; None = BTC 5%
    forecast_file: str = "T09_btc_cent_forecast.json"
    forecast_commit_sha: str | None = None  # None = service default (BTC T09 forecast)
    forecast_config_id: str | None = None
    price_source: str = "binance_public BTCUSDT spot klines"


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
    rolling_dd_windows: tuple[tuple[int, float], ...] | None = APPROVED_ROLLING_DD_WINDOWS,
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
        rolling_dd_breaker_enabled=rolling_dd_windows is not None,
        rolling_dd_windows=(
            tuple(RollingDrawdownWindow(d, p) for d, p in rolling_dd_windows)
            if rolling_dd_windows is not None
            else RiskConfig().rolling_dd_windows
        ),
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


SHADOW_FORECAST_FILE = "shadow_candidates_p1_p3_forecast.json"
SHADOW_FORECAST_COMMIT_SHA = "74e68a40f4222f19bae60e06b44c57ab2f75d4fa"
MT5_PRICE_SOURCE = (
    "exness_mt5_bridge 127.0.0.1:18812 (read-only) Exness-MT5Trial9 demo, Exness Pro pricing; "
    "sizing profile is the registered Standard / Standard Cent profile"
)

# Development-period swap assumptions recorded by the Gate 3B research protocols.
NZDJPY_SWAP = (0.026908333333333333, 0.0015802156250000002, 0.015)
USDJPY_SWAP = (0.019642, 0.000472, 0.015)
XAUUSD_SWAP = (0.0, 0.0, 0.015)
BTC_SWAP_15 = (0.0, 0.0, 0.15)


def build_shadow_candidates_registry() -> StrategyRegistry:
    """Registry with the BTC T09 configs plus the pre-registered P1-P3 shadow candidates."""
    from apexlive import research_strategies as rs

    reg = default_registry()
    common: dict[str, Any] = {
        "forecast_file": SHADOW_FORECAST_FILE,
        "forecast_commit_sha": SHADOW_FORECAST_COMMIT_SHA,
        "status": "shadow_candidate",
    }
    reg.register(
        StrategySpec(
            config_id="P1_NZDJPY_SQZ_H4_STD",
            strategy_id="SQZ_p60_fixed_2p5r",
            symbol="NZDJPY",
            timeframe="H4",
            profile_id="exness-standard",
            params={
                "pct_win": 60,
                "bo_n": 10,
                "squeeze_percentile": 25.0,
                "exit_mode": "fixed_2p5r",
                "stop_atr_mult": 1.5,
                "target_r": 2.5,
            },
            warmup_bars=400,
            builder=rs.build_nzdjpy_squeeze,
            feed="mt5",
            aux_symbols=("USDJPY",),
            swap=NZDJPY_SWAP,
            price_source=MT5_PRICE_SOURCE,
            forecast_config_id="P1_NZDJPY_SQZ_H4_STD",
            **common,
        )
    )
    reg.register(
        StrategySpec(
            config_id="P1_XAUUSD_T09_H4_CENT",
            strategy_id="T09_20_10_atr_trail",
            symbol="XAUUSD",
            timeframe="H4",
            profile_id="exness-standard-cent",
            params={"channels": [[20, 10]], "exit_mode": "atr_trail", "stop_atr_mult": 2.0},
            warmup_bars=400,
            builder=rs.build_xau_t09,
            feed="mt5",
            swap=XAUUSD_SWAP,
            price_source=MT5_PRICE_SOURCE,
            forecast_config_id="P1_XAUUSD_T09_H4_CENT",
            **common,
        )
    )
    reg.register(
        StrategySpec(
            config_id="P2_BTCUSD_ROC_H4_CENT",
            strategy_id="ROC_EXITS",
            symbol="BTCUSD",
            timeframe="H4",
            profile_id="exness-standard-cent",
            params={
                "exit_mode": "trail",
                "mode": "long_short",
                "roc_d": 20,
                "stop_atr_mult": 2.0,
                "trail_k": 2.5,
            },
            warmup_bars=650,
            builder=rs.build_btc_roc,
            feed="binance",
            swap=BTC_SWAP_15,
            forecast_config_id="P2_BTCUSD_ROC_H4_CENT",
            **common,
        )
    )
    reg.register(
        StrategySpec(
            config_id="P3_BTCUSD_VOLEXP_H4_CENT",
            strategy_id="VOLEXP_EXITS",
            symbol="BTCUSD",
            timeframe="H4",
            profile_id="exness-standard-cent",
            params={
                "exit_mode": "time",
                "k": 1.0,
                "mode": "long_short",
                "stop_atr_mult": 2.0,
                "time_bars": 120,
            },
            warmup_bars=400,
            builder=rs.build_btc_volexp,
            feed="binance",
            swap=BTC_SWAP_15,
            forecast_config_id="P3_BTCUSD_VOLEXP_H4_CENT",
            **common,
        )
    )
    reg.register(
        StrategySpec(
            config_id="P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
            strategy_id="ORBLON_7_8_time_stop",
            symbol="USDJPY",
            timeframe="M15",
            profile_id="exness-standard-cent",
            params={
                "session_name": "ORB_LONDON",
                "range_start_h": 7,
                "range_end_h": 8,
                "entry_end_h": 12,
                "flat_h": 17,
                "exit_mode": "time_stop",
                "session_clock": "Europe/London",
                "local_range": "08:00-09:00 London",
            },
            warmup_bars=700,
            builder=rs.build_usdjpy_orb_london,
            feed="mt5",
            swap=USDJPY_SWAP,
            rolling_dd_windows=APPROVED_ROLLING_DD_WINDOWS,
            price_source=MT5_PRICE_SOURCE,
            forecast_config_id="P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
            **common,
        )
    )
    reg.register(
        StrategySpec(
            config_id="P3_USDJPY_ORBASIA_M15_STD",
            strategy_id="ORBASIA_0_6_time_stop",
            symbol="USDJPY",
            timeframe="M15",
            profile_id="exness-standard",
            params={
                "session_name": "ORB_ASIAN",
                "range_start_h": 0,
                "range_end_h": 6,
                "entry_end_h": 11,
                "flat_h": 17,
                "exit_mode": "time_stop",
                "session_clock": "UTC",
            },
            warmup_bars=700,
            builder=rs.build_usdjpy_orb_asian,
            feed="mt5",
            swap=USDJPY_SWAP,
            price_source=MT5_PRICE_SOURCE,
            forecast_config_id="P3_USDJPY_ORBASIA_M15_STD",
            **common,
        )
    )
    return reg


def build_config_backtest_config(
    spec: StrategySpec, timeframe: str | None = None
) -> BacktestConfig:
    """BacktestConfig for a registered config, matching its research protocol costs/risk."""
    tf = timeframe or spec.timeframe
    if spec.swap is None and spec.risk_per_trade_pct == 0.01:
        return build_btc_cent_backtest_config(tf, rolling_dd_windows=spec.rolling_dd_windows)
    base, quote, markup = spec.swap if spec.swap is not None else (0.0, 0.0, 0.05)
    tfs = get_timeframe_spec(tf)
    costs = CostConfig(
        spread_stress_mult=1.0,
        swaps={
            spec.symbol: SwapRateConfig(
                mode="rate_diff",
                base_rate_annual=base,
                quote_rate_annual=quote,
                broker_markup_annual=markup,
            )
        },
    )
    windows = spec.rolling_dd_windows
    risk = RiskConfig(
        initial_equity_usd=500.0,
        risk_per_trade_pct=spec.risk_per_trade_pct,
        max_aggregate_open_risk_pct=0.02,
        max_concurrent_positions=4,
        daily_dd_halt_pct=0.025,
        rolling_dd_breaker_enabled=windows is not None,
        rolling_dd_windows=(
            tuple(RollingDrawdownWindow(d, p) for d, p in windows)
            if windows is not None
            else RiskConfig().rolling_dd_windows
        ),
    )
    fx_fallback = {"USDJPY": 135.0, "USDCHF": 0.90, "USDCAD": 1.35}
    return BacktestConfig(
        timeframe=tfs.name,
        bars_per_year=float(tfs.bars_per_year),
        risk=risk,
        costs=costs,
        vol_overlay=VolOverlayConfig(enabled=False),
        fx_rates_fallback_to_usd=fx_fallback,
    )


REPO_ROOT_PROFILES = Path(__file__).resolve().parents[4] / "research" / "brokers" / "profiles"


def load_profile_for_spec(spec: StrategySpec) -> Any:
    """Load the broker profile a registered config is sized on."""
    from apexbt.broker import load_profile
    from apexbt.config import ResearchOverrides

    return load_profile(
        REPO_ROOT_PROFILES / f"{spec.profile_id}.json",
        overrides=ResearchOverrides(volume_step_fallback=0.01),
    )

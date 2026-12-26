"""Causal FX H4 z-score mean-reversion strategies for shadow diversifiers.

Port of Gate 3B ``FX_R09_ZScore`` (window 20, |z| >= 2.0, 1.0x ATR stop,
fixed 2.5R target). Strategies emit pure ``Signal`` objects and never size,
gate, or read trend-axis regime labels.
"""

from __future__ import annotations

import math
from pathlib import Path
from types import MappingProxyType

from apex.domain import Signal, Timeframe
from apex.governance import LifecycleStatus
from apex.strategies.indicators import atr
from apex.strategies.interfaces import StrategyContext, StrategyMetadata
from apex.strategies.registry import compute_file_sha256

__all__ = [
    "AUDCAD_H4_MR_STRATEGY_ID",
    "GBPAUD_H4_MR_STRATEGY_ID",
    "ZScoreMeanReversionStrategy",
    "build_mr_diversifier_strategies",
]

AUDCAD_H4_MR_STRATEGY_ID = "AUDCAD_H4_MR_CENT"
GBPAUD_H4_MR_STRATEGY_ID = "GBPAUD_H4_MR_CENT"


def _module_code_hash() -> str:
    return compute_file_sha256(Path(__file__).resolve())


class ZScoreMeanReversionStrategy:
    """Fade causal close z-score extremes versus a trailing SMA window."""

    def __init__(
        self,
        *,
        strategy_id: str,
        symbol: str,
        timeframe: Timeframe = Timeframe.H4,
        window: int = 20,
        z_entry: float = 2.0,
        stop_atr_mult: float = 1.0,
        target_r: float = 2.5,
        max_hold_bars: int = 10,
        status: LifecycleStatus = LifecycleStatus.SHADOW,
        version: str = "1.0.0",
        code_hash: str | None = None,
    ) -> None:
        if window < 2:
            msg = "window must be >= 2"
            raise ValueError(msg)
        if z_entry <= 0.0 or not math.isfinite(z_entry):
            msg = "z_entry must be finite and positive"
            raise ValueError(msg)
        self._symbol = symbol.upper()
        self._window = int(window)
        self._z_entry = float(z_entry)
        self._stop_atr_mult = float(stop_atr_mult)
        self._target_r = float(target_r)
        self._max_hold_bars = int(max_hold_bars)
        self._pos_dir = 0
        self._bars_in_pos = 0
        self._metadata = StrategyMetadata(
            strategy_id=strategy_id,
            name="R09_ZSCORE",
            version=version,
            symbols=(self._symbol,),
            timeframe=timeframe,
            status=status,
            code_hash=code_hash or _module_code_hash(),
            parameters=MappingProxyType(
                {
                    "window": self._window,
                    "z_entry": self._z_entry,
                    "stop_atr_mult": self._stop_atr_mult,
                    "target_r": self._target_r,
                    "max_hold_bars": self._max_hold_bars,
                    "target_symbol": self._symbol,
                }
            ),
        )

    @property
    def metadata(self) -> StrategyMetadata:
        """Return immutable strategy metadata."""
        return self._metadata

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        """Evaluate closed bars causally and emit a ``Signal`` or ``None``."""
        if context.symbol.upper() != self._symbol:
            return None
        bars = context.bars
        if len(bars) < self._window + 15:
            return None
        last = bars[-1]
        atr_val = atr(bars, 14)
        if atr_val <= 0.0 or last.close <= 0.0:
            return None

        if self._pos_dir != 0:
            self._bars_in_pos += 1
            if self._bars_in_pos >= self._max_hold_bars:
                self._pos_dir = 0
                self._bars_in_pos = 0
                return Signal(
                    strategy_id=self._metadata.strategy_id,
                    symbol=self._symbol,
                    timeframe=context.timeframe,
                    timestamp=last.timestamp,
                    direction=0,
                    tag="mr_time_stop",
                )

        closes = [float(bar.close) for bar in bars[-self._window :]]
        mean = sum(closes) / float(self._window)
        var = sum((px - mean) ** 2 for px in closes) / float(self._window - 1)
        if var <= 1e-18 or not math.isfinite(var):
            return None
        z_score = (closes[-1] - mean) / math.sqrt(var)
        direction = 0
        if z_score >= self._z_entry:
            direction = -1
        elif z_score <= -self._z_entry:
            direction = 1
        if direction == 0 or direction == self._pos_dir:
            return None

        stop_dist = atr_val * self._stop_atr_mult
        self._pos_dir = direction
        self._bars_in_pos = 0
        return Signal(
            strategy_id=self._metadata.strategy_id,
            symbol=self._symbol,
            timeframe=context.timeframe,
            timestamp=last.timestamp,
            direction=direction,
            strength=1.0,
            stop_distance=stop_dist,
            target_distance=stop_dist * self._target_r,
            tag=f"mr_z{z_score:.2f}",
        )


def build_mr_diversifier_strategies() -> tuple[ZScoreMeanReversionStrategy, ...]:
    """Return the AUDCAD and GBPAUD H4 mean-reversion shadow diversifiers."""
    return (
        ZScoreMeanReversionStrategy(
            strategy_id=AUDCAD_H4_MR_STRATEGY_ID,
            symbol="AUDCAD",
        ),
        ZScoreMeanReversionStrategy(
            strategy_id=GBPAUD_H4_MR_STRATEGY_ID,
            symbol="GBPAUD",
        ),
    )

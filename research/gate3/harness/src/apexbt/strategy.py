"""Strategy plug-in interface and T01 single-lookback TSMOM reference implementation."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

import numpy as np

from apexbt.types import Signal


class BarHistoryView:
    """Read-only causal view of a symbol OHLC bars up to and including bar t."""

    __slots__ = ("_ts", "_open", "_high", "_low", "_close", "_volume", "_spread", "_end")

    def __init__(
        self,
        ts: np.ndarray,
        open_: np.ndarray,
        high: np.ndarray,
        low: np.ndarray,
        close: np.ndarray,
        volume: np.ndarray,
        spread: np.ndarray,
        end_exclusive: int,
    ) -> None:
        self._ts = ts
        self._open = open_
        self._high = high
        self._low = low
        self._close = close
        self._volume = volume
        self._spread = spread
        self._end = end_exclusive

    def __len__(self) -> int:
        return self._end

    @property
    def open(self) -> np.ndarray:
        return self._open[: self._end]

    @property
    def high(self) -> np.ndarray:
        return self._high[: self._end]

    @property
    def low(self) -> np.ndarray:
        return self._low[: self._end]

    @property
    def close(self) -> np.ndarray:
        return self._close[: self._end]

    @property
    def volume(self) -> np.ndarray:
        return self._volume[: self._end]

    @property
    def spread(self) -> np.ndarray:
        return self._spread[: self._end]

    @property
    def last_close(self) -> float:
        return float(self._close[self._end - 1])


class Strategy(ABC):
    """Abstract base class for Project APEX Gate 3 strategy plug-ins."""

    name: str = "unnamed_strategy"

    @abstractmethod
    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        """Compute causal signals on bar close ts using only history (bars <= ts)."""

    def params(self) -> dict[str, Any]:
        """Return serializable parameter dictionary for trial logging and reporting."""
        return {}


class T01TSMOMStrategy(Strategy):
    """T01 reference strategy: single-lookback Time-Series Momentum (Moskowitz et al. 2012)."""

    name = "T01_TSMOM"

    def __init__(
        self,
        lookback_bars: int = 252,
        rebalance_every_bars: int = 21,
        stop_atr_mult: float | None = None,
        target_rr: float | None = None,
    ) -> None:
        if lookback_bars < 2:
            raise ValueError("lookback_bars must be >= 2")
        if rebalance_every_bars < 1:
            raise ValueError("rebalance_every_bars must be >= 1")
        self.lookback_bars = lookback_bars
        self.rebalance_every_bars = rebalance_every_bars
        self.stop_atr_mult = stop_atr_mult
        self.target_rr = target_rr
        self._bar_counter: dict[str, int] = {}

    def params(self) -> dict[str, Any]:
        return {
            "lookback_bars": self.lookback_bars,
            "rebalance_every_bars": self.rebalance_every_bars,
            "stop_atr_mult": self.stop_atr_mult,
            "target_rr": self.target_rr,
        }

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        signals: list[Signal] = []
        for sym, view in history.items():
            n = len(view)
            if n <= self.lookback_bars:
                continue
            cnt = self._bar_counter.get(sym, 0)
            self._bar_counter[sym] = cnt + 1
            if cnt % self.rebalance_every_bars != 0:
                continue

            closes = view.close
            ret = float(closes[-1] / closes[-1 - self.lookback_bars] - 1.0)
            direction = 0 if ret == 0.0 else (1 if ret > 0.0 else -1)

            stop_dist: float | None = None
            target_dist: float | None = None
            if self.stop_atr_mult is not None and n >= 15:
                h = view.high
                lo = view.low
                c = view.close
                tr = np.maximum(
                    h[1:] - lo[1:],
                    np.maximum(np.abs(h[1:] - c[:-1]), np.abs(lo[1:] - c[:-1])),
                )
                atr14 = float(np.mean(tr[-14:]))
                if atr14 > 0:
                    stop_dist = atr14 * self.stop_atr_mult
                    if self.target_rr is not None:
                        target_dist = stop_dist * self.target_rr

            signals.append(
                Signal(
                    symbol=sym,
                    direction=direction,
                    strength=1.0,
                    stop_distance=stop_dist,
                    target_distance=target_dist,
                    tag=f"t01_lb{self.lookback_bars}",
                )
            )
        return signals

"""Mandatory Gate 3 benchmark strategies (Class 3 from Gate 2 final report)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np

from apexbt.strategy import BarHistoryView, Strategy, T01TSMOMStrategy
from apexbt.types import Signal


class T03HistoricalMeanStrategy(Strategy):
    """T03 mandatory benchmark: Historical-Mean rule (Huang, Li, Wang & Zhou 2020).

    Goes long when the causal expanding (or trailing) historical mean return is positive,
    short when negative, rebalanced every rebalance_every_bars.
    """

    name = "T03_HISTORICAL_MEAN"

    def __init__(
        self,
        min_history_bars: int = 252,
        rebalance_every_bars: int = 21,
        expanding: bool = True,
        trailing_bars: int | None = None,
        stop_atr_mult: float | None = None,
    ) -> None:
        if min_history_bars < 5:
            raise ValueError("min_history_bars must be >= 5")
        self.min_history_bars = min_history_bars
        self.rebalance_every_bars = rebalance_every_bars
        self.expanding = expanding
        self.trailing_bars = trailing_bars
        self.stop_atr_mult = stop_atr_mult
        self._bar_counter: dict[str, int] = {}

    def params(self) -> dict[str, Any]:
        return {
            "min_history_bars": self.min_history_bars,
            "rebalance_every_bars": self.rebalance_every_bars,
            "expanding": self.expanding,
            "trailing_bars": self.trailing_bars,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        signals: list[Signal] = []
        for sym, view in history.items():
            n = len(view)
            if n < self.min_history_bars:
                continue
            cnt = self._bar_counter.get(sym, 0)
            self._bar_counter[sym] = cnt + 1
            if cnt % self.rebalance_every_bars != 0:
                continue

            closes = view.close
            if not self.expanding and self.trailing_bars is not None and n > self.trailing_bars:
                closes = closes[-self.trailing_bars :]
            rets = np.diff(closes) / closes[:-1]
            mean_ret = float(np.mean(rets))
            direction = 0 if mean_ret == 0.0 else (1 if mean_ret > 0.0 else -1)

            stop_dist: float | None = None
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

            signals.append(
                Signal(
                    symbol=sym,
                    direction=direction,
                    strength=1.0,
                    stop_distance=stop_dist,
                    tag="t03_hist_mean",
                )
            )
        return signals


class BuyAndHoldStrategy(Strategy):
    """Long-only, unstopped buy-and-hold benchmark (enters once ATR warmup is available).

    The single entry per symbol is sized by the owner risk rules from ``stop_atr_mult`` x ATR(14)
    at the signal bar (default 1.0, the harness default stop), exactly as a normally stopped
    entry would be. No stop-loss is attached, so the position is held to the end of the run
    (mark-to-market) and is never re-entered. Because the size is fixed by the 1% risk budget,
    the benchmark's return is a risk-sized fraction of the underlying's buy-and-hold return,
    not the full unlevered spot return.
    """

    name = "BENCH_BUY_AND_HOLD"

    def __init__(self, warmup_bars: int = 15, stop_atr_mult: float = 1.0) -> None:
        if warmup_bars < 1:
            raise ValueError("warmup_bars must be >= 1")
        if stop_atr_mult <= 0.0:
            raise ValueError("stop_atr_mult must be > 0")
        self.warmup_bars = warmup_bars
        self.stop_atr_mult = stop_atr_mult
        self._entered: set[str] = set()

    def params(self) -> dict[str, Any]:
        return {
            "warmup_bars": self.warmup_bars,
            "stop_atr_mult": self.stop_atr_mult,
            "attach_stop": False,
        }

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        signals: list[Signal] = []
        for sym, view in history.items():
            n = len(view)
            if sym in self._entered or n < max(self.warmup_bars, 15):
                continue
            h = view.high
            lo = view.low
            c = view.close
            tr = np.maximum(
                h[1:] - lo[1:],
                np.maximum(np.abs(h[1:] - c[:-1]), np.abs(lo[1:] - c[:-1])),
            )
            atr14 = float(np.mean(tr[-14:]))
            if not atr14 > 0.0:
                continue
            self._entered.add(sym)
            signals.append(
                Signal(
                    symbol=sym,
                    direction=1,
                    strength=1.0,
                    stop_distance=atr14 * self.stop_atr_mult,
                    tag="buy_and_hold",
                    attach_stop=False,
                )
            )
        return signals


class FlatCashStrategy(Strategy):
    """Flat/cash zero-risk benchmark."""

    name = "BENCH_FLAT_CASH"

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        return []


__all__ = [
    "T03HistoricalMeanStrategy",
    "T01TSMOMStrategy",
    "BuyAndHoldStrategy",
    "FlatCashStrategy",
]

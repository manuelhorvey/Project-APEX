"""NZDJPY H4 volatility-squeeze breakout strategy (port of FxxVolSqueezeStrategy)."""

from __future__ import annotations

from pathlib import Path
from types import MappingProxyType

from apex.domain import Signal, Timeframe
from apex.governance import LifecycleStatus
from apex.strategies.indicators import atr, percentile_linear
from apex.strategies.interfaces import StrategyContext, StrategyMetadata
from apex.strategies.registry import compute_file_sha256

__all__ = ["VolSqueezeBreakoutStrategy"]


def _module_code_hash() -> str:
    return compute_file_sha256(Path(__file__).resolve())


class VolSqueezeBreakoutStrategy:
    """ATR/close compression <= 25th percentile + N-bar breakout.

    Exact causal port of Gate 3B ``fx-crosses/strategies.py:FxxVolSqueezeStrategy``.
    """

    def __init__(
        self,
        *,
        strategy_id: str = "P1_NZDJPY_SQZ_H4_STD",
        symbol: str = "NZDJPY",
        timeframe: Timeframe = Timeframe.H4,
        pct_win: int = 60,
        bo_n: int = 10,
        exit_mode: str = "fixed_2p5r",
        stop_atr_mult: float = 1.5,
        trail_atr_mult: float = 2.0,
        max_hold_bars: int = 20,
        status: LifecycleStatus = LifecycleStatus.SHADOW,
        version: str = "1.0.0",
        code_hash: str | None = None,
    ) -> None:
        self._symbol = symbol
        self._pct_win = int(pct_win)
        self._bo_n = int(bo_n)
        self._exit_mode = exit_mode
        self._stop_atr_mult = float(stop_atr_mult)
        self._trail_atr_mult = float(trail_atr_mult)
        self._max_hold_bars = int(max_hold_bars)
        self._atr_ratio_hist: list[float] = []
        self._pos_dir: int = 0
        self._peak_px: float = 0.0
        self._bars_in_pos: int = 0
        self._metadata = StrategyMetadata(
            strategy_id=strategy_id,
            name="VOL_SQUEEZE",
            version=version,
            symbols=(symbol,),
            timeframe=timeframe,
            status=status,
            code_hash=code_hash or _module_code_hash(),
            parameters=MappingProxyType(
                {
                    "pct_win": self._pct_win,
                    "bo_n": self._bo_n,
                    "exit_mode": self._exit_mode,
                    "stop_atr_mult": self._stop_atr_mult,
                    "target_symbol": self._symbol,
                }
            ),
        )

    @property
    def metadata(self) -> StrategyMetadata:
        """Return immutable strategy metadata."""
        return self._metadata

    def _check_exit_state(self, close_px: float, atr_val: float) -> bool:
        if self._pos_dir == 0:
            return False
        self._bars_in_pos += 1
        if self._exit_mode == "atr_trail" and atr_val > 0.0:
            if self._pos_dir > 0:
                if close_px > self._peak_px:
                    self._peak_px = close_px
                if close_px <= self._peak_px - self._trail_atr_mult * atr_val:
                    self._pos_dir = 0
                    self._bars_in_pos = 0
                    return True
            else:
                if close_px < self._peak_px:
                    self._peak_px = close_px
                if close_px >= self._peak_px + self._trail_atr_mult * atr_val:
                    self._pos_dir = 0
                    self._bars_in_pos = 0
                    return True
        elif (
            self._exit_mode == "time_stop" and self._bars_in_pos >= self._max_hold_bars
        ):
            self._pos_dir = 0
            self._bars_in_pos = 0
            return True
        return False

    def _enter_state(self, direction: int, close_px: float) -> None:
        self._pos_dir = direction
        self._peak_px = close_px
        self._bars_in_pos = 0

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        """Evaluate closed bars causally and emit a ``Signal`` or ``None``."""
        if context.symbol != self._symbol:
            return None
        bars = context.bars
        if len(bars) < 20:
            return None

        last = bars[-1]
        px = last.close
        ts = last.timestamp
        atr_val = atr(bars, 14)
        if atr_val <= 0.0 or px <= 0.0:
            return None

        ratio = atr_val / px
        self._atr_ratio_hist.append(ratio)
        if len(self._atr_ratio_hist) > self._pct_win + 5:
            self._atr_ratio_hist.pop(0)

        if self._check_exit_state(px, atr_val):
            return Signal(
                strategy_id=self._metadata.strategy_id,
                symbol=self._symbol,
                timeframe=context.timeframe,
                timestamp=ts,
                direction=0,
                tag="sqz_exit",
            )

        if len(self._atr_ratio_hist) < self._pct_win:
            return None

        hist_slice = self._atr_ratio_hist[-self._pct_win :]
        thresh = percentile_linear(hist_slice[:-1], 25.0)
        in_squeeze = self._atr_ratio_hist[-2] <= thresh
        if not in_squeeze:
            return None

        bo_win = bars[-self._bo_n - 1 : -1]
        hi_b = max(b.high for b in bo_win)
        lo_b = min(b.low for b in bo_win)
        stop_dist = atr_val * self._stop_atr_mult
        target_dist = stop_dist * 2.5 if self._exit_mode == "fixed_2p5r" else None
        if px > hi_b and self._pos_dir != 1:
            self._enter_state(1, px)
            return Signal(
                strategy_id=self._metadata.strategy_id,
                symbol=self._symbol,
                timeframe=context.timeframe,
                timestamp=ts,
                direction=1,
                strength=1.0,
                stop_distance=stop_dist,
                target_distance=target_dist,
                tag="sqz_long",
            )
        if px < lo_b and self._pos_dir != -1:
            self._enter_state(-1, px)
            return Signal(
                strategy_id=self._metadata.strategy_id,
                symbol=self._symbol,
                timeframe=context.timeframe,
                timestamp=ts,
                direction=-1,
                strength=1.0,
                stop_distance=stop_dist,
                target_distance=target_dist,
                tag="sqz_short",
            )
        return None

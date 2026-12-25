"""Strictly causal strategy library for Project APEX Gate 3B — Energy (APEX-G3B-NRG).

All strategies read only BarHistoryView slices up to bar t (O(1) tail slicing) and emit
Signal objects executed on bar t+1 open by BacktestEngine.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

import numpy as np
from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Signal


def _atr(view: BarHistoryView, period: int = 14) -> float:
    n = len(view)
    if n < period + 1:
        return 0.0
    h = view.high[-(period + 1) :]
    lo = view.low[-(period + 1) :]
    c = view.close[-(period + 1) :]
    tr = np.maximum(
        h[1:] - lo[1:],
        np.maximum(np.abs(h[1:] - c[:-1]), np.abs(lo[1:] - c[:-1])),
    )
    val = float(np.mean(tr))
    return val if math.isfinite(val) and val > 0.0 else 0.0


def _ema(arr: np.ndarray, span: int) -> float:
    if len(arr) == 0:
        return 0.0
    alpha = 2.0 / (span + 1.0)
    val = float(arr[0])
    for x in arr[1:]:
        val = alpha * float(x) + (1.0 - alpha) * val
    return val


class _ManagedExitBase(Strategy):
    """Base class adding causal ATR trailing stop, fixed 2.5R target, and time stop management.

    Note: BacktestEngine executes Signal(direction=0) at bar t+1 open. Hard initial ATR stop
    and optional 2.5R take-profit are always attached via Signal.stop_distance / target_distance.
    """

    def __init__(
        self,
        exit_mode: str = "signal",
        stop_atr_mult: float = 1.5,
        trail_atr_mult: float = 2.0,
        target_rr: float = 2.5,
        max_hold_bars: int = 20,
    ) -> None:
        self.exit_mode = exit_mode
        self.stop_atr_mult = stop_atr_mult
        self.trail_atr_mult = trail_atr_mult
        self.target_rr = target_rr
        self.max_hold_bars = max_hold_bars
        # Causal position tracking per symbol (tracks emitted directional state)
        self._pos_dir: dict[str, int] = {}
        self._bars_in_pos: dict[str, int] = {}
        self._extreme_px: dict[str, float] = {}

    def _reset_state(self, sym: str) -> None:
        self._pos_dir[sym] = 0
        self._bars_in_pos[sym] = 0
        self._extreme_px.pop(sym, None)

    def _check_managed_exit(self, sym: str, view: BarHistoryView, atr: float) -> bool:
        d = self._pos_dir.get(sym, 0)
        if d == 0:
            return False
        self._bars_in_pos[sym] = self._bars_in_pos.get(sym, 0) + 1
        close = float(view.close[-1])
        high = float(view.high[-1])
        low = float(view.low[-1])

        if (
            self.exit_mode == "time_stop"
            and self._bars_in_pos[sym] >= self.max_hold_bars
        ):
            self._reset_state(sym)
            return True

        if self.exit_mode == "atr_trail" and atr > 0.0:
            if d > 0:
                prev_ext = self._extreme_px.get(sym, high)
                ext = max(prev_ext, high)
                self._extreme_px[sym] = ext
                if close < ext - self.trail_atr_mult * atr:
                    self._reset_state(sym)
                    return True
            else:
                prev_ext = self._extreme_px.get(sym, low)
                ext = min(prev_ext, low)
                self._extreme_px[sym] = ext
                if close > ext + self.trail_atr_mult * atr:
                    self._reset_state(sym)
                    return True
        return False

    def _make_entry_signal(
        self, sym: str, direction: int, view: BarHistoryView, atr: float, tag: str = ""
    ) -> Signal | None:
        if direction == 0:
            self._reset_state(sym)
            return Signal(symbol=sym, direction=0, tag=tag or "flat")
        if atr <= 0.0:
            return None
        stop_dist = atr * self.stop_atr_mult
        target_dist = (
            stop_dist * self.target_rr if self.exit_mode == "fixed_2p5r" else None
        )
        self._pos_dir[sym] = direction
        self._bars_in_pos[sym] = 0
        self._extreme_px[sym] = (
            float(view.high[-1]) if direction > 0 else float(view.low[-1])
        )
        return Signal(
            symbol=sym,
            direction=direction,
            stop_distance=stop_dist,
            target_distance=target_dist,
            tag=tag or self.name,
        )


# ---------------------------------------------------------------------------
# 1. T01 TSMOM (Gate 3 candidate)
# ---------------------------------------------------------------------------
class T01EnergyStrategy(_ManagedExitBase):
    name = "T01_TSMOM"

    def __init__(
        self,
        lookback_bars: int = 126,
        rebalance_every_bars: int = 21,
        exit_mode: str = "signal",
        stop_atr_mult: float = 1.5,
    ) -> None:
        super().__init__(exit_mode=exit_mode, stop_atr_mult=stop_atr_mult)
        self.lookback_bars = lookback_bars
        self.rebalance_every_bars = rebalance_every_bars
        self._cnt: dict[str, int] = {}

    def params(self) -> dict[str, Any]:
        return {
            "family": "T01_TSMOM",
            "reopened": False,
            "lookback_bars": self.lookback_bars,
            "rebalance_every_bars": self.rebalance_every_bars,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        for sym, view in history.items():
            if len(view) <= max(self.lookback_bars, 20):
                continue
            atr = _atr(view, 14)
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="managed_exit"))
                continue
            c = self._cnt.get(sym, 0)
            self._cnt[sym] = c + 1
            if c % self.rebalance_every_bars != 0:
                continue
            ret = float(view.close[-1] / view.close[-1 - self.lookback_bars] - 1.0)
            d = 1 if ret > 0 else (-1 if ret < 0 else 0)
            if d != self._pos_dir.get(sym, 0) or self.exit_mode == "fixed_2p5r":
                sig = self._make_entry_signal(sym, d, view, atr, tag="t01")
                if sig is not None:
                    sigs.append(sig)
        return sigs


# ---------------------------------------------------------------------------
# 2. T02 Multi-Horizon Trend Blend (Gate 3 candidate)
# ---------------------------------------------------------------------------
class T02MultiHorizonStrategy(_ManagedExitBase):
    name = "T02_MULTI_HORIZON"

    def __init__(
        self,
        horizons: tuple[int, int, int] = (21, 63, 252),
        rebalance_every_bars: int = 21,
        exit_mode: str = "signal",
        stop_atr_mult: float = 1.5,
    ) -> None:
        super().__init__(exit_mode=exit_mode, stop_atr_mult=stop_atr_mult)
        self.horizons = tuple(int(h) for h in horizons)
        self.rebalance_every_bars = rebalance_every_bars
        self._cnt: dict[str, int] = {}

    def params(self) -> dict[str, Any]:
        return {
            "family": "T02_MULTI_HORIZON",
            "reopened": False,
            "horizons": list(self.horizons),
            "rebalance_every_bars": self.rebalance_every_bars,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        max_h = max(self.horizons)
        for sym, view in history.items():
            if len(view) <= max(max_h, 20):
                continue
            atr = _atr(view, 14)
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="managed_exit"))
                continue
            c = self._cnt.get(sym, 0)
            self._cnt[sym] = c + 1
            if c % self.rebalance_every_bars != 0:
                continue
            score = 0.0
            for h in self.horizons:
                r = float(view.close[-1] / view.close[-1 - h] - 1.0)
                score += 1.0 if r > 0 else (-1.0 if r < 0 else 0.0)
            d = 1 if score > 0 else (-1 if score < 0 else 0)
            if d != self._pos_dir.get(sym, 0) or self.exit_mode == "fixed_2p5r":
                sig = self._make_entry_signal(sym, d, view, atr, tag="t02")
                if sig is not None:
                    sigs.append(sig)
        return sigs


# ---------------------------------------------------------------------------
# 3. T09 Donchian Channel Ensemble / Single-Channel Breakout (Gate 3 candidate)
# ---------------------------------------------------------------------------
class T09DonchianStrategy(_ManagedExitBase):
    name = "T09_DONCHIAN"

    def __init__(
        self,
        channels: tuple[int, ...] = (20, 40, 60, 80),
        exit_mode: str = "channel_exit",
        stop_atr_mult: float = 1.5,
    ) -> None:
        super().__init__(exit_mode=exit_mode, stop_atr_mult=stop_atr_mult)
        self.channels = tuple(int(ch) for ch in channels)
        self._sub_state: dict[str, list[int]] = {}

    def params(self) -> dict[str, Any]:
        return {
            "family": "T09_DONCHIAN",
            "reopened": False,
            "channels": list(self.channels),
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        max_ch = max(self.channels)
        for sym, view in history.items():
            if len(view) <= max(max_ch + 2, 20):
                continue
            atr = _atr(view, 14)
            if self.exit_mode in ("atr_trail", "time_stop"):
                if self._check_managed_exit(sym, view, atr):
                    sigs.append(Signal(symbol=sym, direction=0, tag="managed_exit"))
                    continue

            close = float(view.close[-1])
            states = self._sub_state.setdefault(sym, [0] * len(self.channels))
            for i, ch in enumerate(self.channels):
                # Prior ch bars excluding current bar
                hi = float(np.max(view.high[-(ch + 1) : -1]))
                lo = float(np.min(view.low[-(ch + 1) : -1]))
                exit_len = max(5, ch // 2)
                ex_hi = float(np.max(view.high[-(exit_len + 1) : -1]))
                ex_lo = float(np.min(view.low[-(exit_len + 1) : -1]))

                st = states[i]
                if close > hi:
                    st = 1
                elif close < lo:
                    st = -1
                elif self.exit_mode == "channel_exit":
                    if st == 1 and close < ex_lo:
                        st = 0
                    elif st == -1 and close > ex_hi:
                        st = 0
                states[i] = st

            vote = sum(states)
            d = 1 if vote > 0 else (-1 if vote < 0 else 0)
            if d != self._pos_dir.get(sym, 0):
                sig = self._make_entry_signal(sym, d, view, atr, tag="t09")
                if sig is not None:
                    sigs.append(sig)
        return sigs


# ---------------------------------------------------------------------------
# 4. R09 Z-Score Mean Reversion (Gate 3 candidate)
# ---------------------------------------------------------------------------
class R09ZScoreRevStrategy(_ManagedExitBase):
    name = "R09_ZSCORE_REV"

    def __init__(
        self,
        lookback: int = 20,
        entry_z: float = 2.0,
        exit_mode: str = "fixed_2p5r",
        stop_atr_mult: float = 1.0,
        max_hold_bars: int = 10,
    ) -> None:
        super().__init__(
            exit_mode=exit_mode,
            stop_atr_mult=stop_atr_mult,
            max_hold_bars=max_hold_bars,
        )
        self.lookback = lookback
        self.entry_z = entry_z

    def params(self) -> dict[str, Any]:
        return {
            "family": "R09_ZSCORE_REV",
            "reopened": False,
            "lookback": self.lookback,
            "entry_z": self.entry_z,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
            "max_hold_bars": self.max_hold_bars,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        for sym, view in history.items():
            if len(view) <= max(self.lookback, 20):
                continue
            atr = _atr(view, 14)
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="time_exit"))
                continue
            win = view.close[-self.lookback :]
            mu = float(np.mean(win))
            sd = float(np.std(win, ddof=1))
            if sd <= 1e-12:
                continue
            z = (float(view.close[-1]) - mu) / sd
            cur = self._pos_dir.get(sym, 0)
            if cur == 0:
                if z <= -self.entry_z:
                    sig = self._make_entry_signal(sym, 1, view, atr, tag="r09_long")
                    if sig is not None:
                        sigs.append(sig)
                elif z >= self.entry_z:
                    sig = self._make_entry_signal(sym, -1, view, atr, tag="r09_short")
                    if sig is not None:
                        sigs.append(sig)
            elif self.exit_mode == "time_stop" and abs(z) < 0.25:
                self._reset_state(sym)
                sigs.append(Signal(symbol=sym, direction=0, tag="r09_mean"))
        return sigs


# ---------------------------------------------------------------------------
# 5. Bollinger Reversion (Gate 3 candidate)
# ---------------------------------------------------------------------------
class BollingerRevStrategy(R09ZScoreRevStrategy):
    name = "BOLLINGER_REV"

    def __init__(
        self,
        lookback: int = 20,
        std_mult: float = 2.0,
        exit_mode: str = "fixed_2p5r",
        stop_atr_mult: float = 1.0,
        max_hold_bars: int = 10,
    ) -> None:
        super().__init__(
            lookback=lookback,
            entry_z=std_mult,
            exit_mode=exit_mode,
            stop_atr_mult=stop_atr_mult,
            max_hold_bars=max_hold_bars,
        )
        self.std_mult = std_mult

    def params(self) -> dict[str, Any]:
        return {
            "family": "BOLLINGER_REV",
            "reopened": False,
            "lookback": self.lookback,
            "std_mult": self.std_mult,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
            "max_hold_bars": self.max_hold_bars,
        }


# ---------------------------------------------------------------------------
# 6. REOPENED: Session / Opening-Range Breakout (Intraday H1, M15)
# ---------------------------------------------------------------------------
class SessionBreakoutStrategy(_ManagedExitBase):
    name = "REOPENED_SESSION_BO"

    def __init__(
        self,
        session: str = "london_open",
        exit_mode: str = "fixed_2p5r",
        stop_atr_mult: float = 1.2,
        max_hold_bars: int = 8,
    ) -> None:
        super().__init__(
            exit_mode=exit_mode,
            stop_atr_mult=stop_atr_mult,
            max_hold_bars=max_hold_bars,
        )
        self.session = session
        self._day_range_hi: dict[str, float] = {}
        self._day_range_lo: dict[str, float] = {}
        self._last_day: dict[str, Any] = {}
        self._traded_today: dict[str, bool] = {}

    def params(self) -> dict[str, Any]:
        return {
            "family": "REOPENED_SESSION_BO",
            "reopened": True,
            "session": self.session,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
            "max_hold_bars": self.max_hold_bars,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        hr = ts.hour
        day = ts.date()
        # Session definitions (UTC)
        if self.session == "asian_to_london":
            range_hours = range(0, 7)
            trade_hours = range(7, 13)
            flat_hour = 20
        elif self.session == "london_open":
            range_hours = range(7, 9)
            trade_hours = range(9, 14)
            flat_hour = 20
        else:  # ny_open
            range_hours = range(12, 14)
            trade_hours = range(14, 19)
            flat_hour = 21

        for sym, view in history.items():
            if len(view) < 25:
                continue
            atr = _atr(view, 14)
            if self._last_day.get(sym) != day:
                self._last_day[sym] = day
                self._day_range_hi.pop(sym, None)
                self._day_range_lo.pop(sym, None)
                self._traded_today[sym] = False

            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="session_exit"))
                continue

            if hr >= flat_hour and self._pos_dir.get(sym, 0) != 0:
                self._reset_state(sym)
                sigs.append(Signal(symbol=sym, direction=0, tag="eod_flat"))
                continue

            if hr in range_hours:
                hi = float(view.high[-1])
                lo = float(view.low[-1])
                self._day_range_hi[sym] = max(self._day_range_hi.get(sym, hi), hi)
                self._day_range_lo[sym] = min(self._day_range_lo.get(sym, lo), lo)
            elif hr in trade_hours and not self._traded_today.get(sym, False):
                rhi = self._day_range_hi.get(sym)
                rlo = self._day_range_lo.get(sym)
                if rhi is None or rlo is None or rhi <= rlo:
                    continue
                close = float(view.close[-1])
                if close > rhi:
                    sig = self._make_entry_signal(
                        sym, 1, view, atr, tag=f"{self.session}_long"
                    )
                    if sig is not None:
                        self._traded_today[sym] = True
                        sigs.append(sig)
                elif close < rlo:
                    sig = self._make_entry_signal(
                        sym, -1, view, atr, tag=f"{self.session}_short"
                    )
                    if sig is not None:
                        self._traded_today[sym] = True
                        sigs.append(sig)
        return sigs


# ---------------------------------------------------------------------------
# 7. REOPENED: Volatility Squeeze / NR7 / ATR-Expansion Breakout
# ---------------------------------------------------------------------------
class VolSqueezeStrategy(_ManagedExitBase):
    name = "REOPENED_VOL_SQUEEZE"

    def __init__(
        self,
        squeeze_mode: str = "nr7",
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 1.5,
        max_hold_bars: int = 15,
    ) -> None:
        super().__init__(
            exit_mode=exit_mode,
            stop_atr_mult=stop_atr_mult,
            max_hold_bars=max_hold_bars,
        )
        self.squeeze_mode = squeeze_mode
        self._armed_hi: dict[str, float] = {}
        self._armed_lo: dict[str, float] = {}
        self._armed_ttl: dict[str, int] = {}

    def params(self) -> dict[str, Any]:
        return {
            "family": "REOPENED_VOL_SQUEEZE",
            "reopened": True,
            "squeeze_mode": self.squeeze_mode,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
            "max_hold_bars": self.max_hold_bars,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        for sym, view in history.items():
            if len(view) < 55:
                continue
            atr14 = _atr(view, 14)
            if self._check_managed_exit(sym, view, atr14):
                sigs.append(Signal(symbol=sym, direction=0, tag="squeeze_exit"))
                continue

            # Check if previously armed breakout triggers
            ttl = self._armed_ttl.get(sym, 0)
            close = float(view.close[-1])
            if ttl > 0 and self._pos_dir.get(sym, 0) == 0:
                self._armed_ttl[sym] = ttl - 1
                if close > self._armed_hi[sym]:
                    self._armed_ttl[sym] = 0
                    sig = self._make_entry_signal(
                        sym, 1, view, atr14, tag="squeeze_long"
                    )
                    if sig is not None:
                        sigs.append(sig)
                    continue
                elif close < self._armed_lo[sym]:
                    self._armed_ttl[sym] = 0
                    sig = self._make_entry_signal(
                        sym, -1, view, atr14, tag="squeeze_short"
                    )
                    if sig is not None:
                        sigs.append(sig)
                    continue

            # Detect new squeeze causally on bar t
            is_squeeze = False
            if self.squeeze_mode == "nr7":
                ranges = view.high[-7:] - view.low[-7:]
                is_squeeze = float(ranges[-1]) <= float(np.min(ranges)) + 1e-12
            else:  # atr_ratio: short ATR < 0.75 * long ATR
                atr7 = _atr(view, 7)
                atr50 = _atr(view, 50)
                is_squeeze = atr50 > 0 and (atr7 / atr50) < 0.75

            if is_squeeze:
                self._armed_hi[sym] = float(view.high[-1])
                self._armed_lo[sym] = float(view.low[-1])
                self._armed_ttl[sym] = 3
        return sigs


# ---------------------------------------------------------------------------
# 8. REOPENED: Moving Average Crossover (EMA fast/slow)
# ---------------------------------------------------------------------------
class MACrossStrategy(_ManagedExitBase):
    name = "REOPENED_MA_CROSS"

    def __init__(
        self,
        fast: int = 20,
        slow: int = 50,
        exit_mode: str = "signal",
        stop_atr_mult: float = 1.5,
    ) -> None:
        super().__init__(exit_mode=exit_mode, stop_atr_mult=stop_atr_mult)
        self.fast = fast
        self.slow = slow

    def params(self) -> dict[str, Any]:
        return {
            "family": "REOPENED_MA_CROSS",
            "reopened": True,
            "fast": self.fast,
            "slow": self.slow,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        win = max(self.slow * 2, 60)
        for sym, view in history.items():
            if len(view) < max(self.slow + 5, 25):
                continue
            atr = _atr(view, 14)
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="ma_trail_exit"))
                continue
            tail = view.close[-min(len(view), win) :]
            ef = _ema(tail, self.fast)
            es = _ema(tail, self.slow)
            d = 1 if ef > es else (-1 if ef < es else 0)
            if d != self._pos_dir.get(sym, 0):
                sig = self._make_entry_signal(sym, d, view, atr, tag="ma_cross")
                if sig is not None:
                    sigs.append(sig)
        return sigs


# ---------------------------------------------------------------------------
# 9. REOPENED: ROC Momentum with SMA Trend Filter
# ---------------------------------------------------------------------------
class ROCTrendStrategy(_ManagedExitBase):
    name = "REOPENED_ROC_TREND"

    def __init__(
        self,
        roc_lb: int = 20,
        trend_ma: int = 100,
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 1.5,
        max_hold_bars: int = 20,
    ) -> None:
        super().__init__(
            exit_mode=exit_mode,
            stop_atr_mult=stop_atr_mult,
            max_hold_bars=max_hold_bars,
        )
        self.roc_lb = roc_lb
        self.trend_ma = trend_ma

    def params(self) -> dict[str, Any]:
        return {
            "family": "REOPENED_ROC_TREND",
            "reopened": True,
            "roc_lb": self.roc_lb,
            "trend_ma": self.trend_ma,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
            "max_hold_bars": self.max_hold_bars,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        need = max(self.trend_ma, self.roc_lb) + 2
        for sym, view in history.items():
            if len(view) < need:
                continue
            atr = _atr(view, 14)
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="roc_exit"))
                continue
            c = float(view.close[-1])
            sma = float(np.mean(view.close[-self.trend_ma :]))
            roc = c / float(view.close[-1 - self.roc_lb]) - 1.0
            d = 0
            if c > sma and roc > 0.0:
                d = 1
            elif c < sma and roc < 0.0:
                d = -1
            if d != 0 and d != self._pos_dir.get(sym, 0):
                sig = self._make_entry_signal(sym, d, view, atr, tag="roc_trend")
                if sig is not None:
                    sigs.append(sig)
            elif (
                d == 0 and self._pos_dir.get(sym, 0) != 0 and self.exit_mode == "signal"
            ):
                self._reset_state(sym)
                sigs.append(Signal(symbol=sym, direction=0, tag="roc_flat"))
        return sigs


# ---------------------------------------------------------------------------
# 10. REOPENED: EIA Wednesday Inventory-Day & Weekly Seasonality (WTI & BRENT)
# ---------------------------------------------------------------------------
class EIAInventoryStrategy(_ManagedExitBase):
    """Tests EIA Weekly Petroleum Status Report (Wed ~14:30/15:30 UTC) effects.

    - D1 modes:
        * wed_momentum: on Wed close (weekday==2), follow Wed bar direction (close vs open)
        * thu_followthrough: on Wed close, enter in direction of Tue-Wed 2-day move, hold 2-3 days
        * wed_fade: on Wed close, fade Wed bar direction
    - Intraday (H1/M15) modes:
        * post_eia_breakout: on Wednesday 15:00-16:00 UTC bar close, follow the post-EIA impulse
          (14:00->16:00 UTC direction)
        * post_eia_fade: on Wednesday 15:00-16:00 UTC bar close, fade the post-EIA impulse
    """

    name = "REOPENED_EIA_INVENTORY"

    def __init__(
        self,
        mode: str = "wed_momentum",
        timeframe: str = "D1",
        exit_mode: str = "time_stop",
        stop_atr_mult: float = 1.2,
        max_hold_bars: int = 3,
    ) -> None:
        super().__init__(
            exit_mode=exit_mode,
            stop_atr_mult=stop_atr_mult,
            max_hold_bars=max_hold_bars,
        )
        self.mode = mode
        self.timeframe = timeframe
        self._last_wed_date: dict[str, Any] = {}

    def params(self) -> dict[str, Any]:
        return {
            "family": "REOPENED_EIA_INVENTORY",
            "reopened": True,
            "mode": self.mode,
            "timeframe": self.timeframe,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
            "max_hold_bars": self.max_hold_bars,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        wd = ts.weekday()  # Mon=0, Tue=1, Wed=2, Thu=3, Fri=4
        hr = ts.hour
        day = ts.date()

        for sym, view in history.items():
            if len(view) < 25:
                continue
            atr = _atr(view, 14)
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="eia_exit"))
                continue

            if self.timeframe == "D1":
                # HistData D1 ts is session open 22:00 UTC previous day (so Wed session has ts on Tue 22:00 UTC -> weekday==1)
                # Yahoo D1 ts is 04:00/14:30 UTC on the calendar day -> weekday==2
                is_wed = (wd == 1 and hr >= 20) or (wd == 2 and hr < 20)
                if not is_wed or self._last_wed_date.get(sym) == day:
                    continue
                self._last_wed_date[sym] = day
                bar_ret = float(view.close[-1] - view.open[-1])
                two_day_ret = float(view.close[-1] - view.close[-3])
                if self.mode == "wed_momentum":
                    d = 1 if bar_ret > 0 else (-1 if bar_ret < 0 else 0)
                elif self.mode == "thu_followthrough":
                    d = 1 if two_day_ret > 0 else (-1 if two_day_ret < 0 else 0)
                else:  # wed_fade
                    d = -1 if bar_ret > 0 else (1 if bar_ret < 0 else 0)
                if d != 0:
                    sig = self._make_entry_signal(
                        sym, d, view, atr, tag=f"eia_{self.mode}"
                    )
                    if sig is not None:
                        sigs.append(sig)
            else:
                # Intraday H1 / M15: Wednesday 15:00-16:00 UTC post-EIA release (10:30 ET = 14:30 EDT / 15:30 EST)
                if wd != 2 or hr != 16 or self._last_wed_date.get(sym) == day:
                    continue
                self._last_wed_date[sym] = day
                lb = 2 if self.timeframe == "H1" else 8
                imp = float(view.close[-1] - view.close[-1 - lb])
                if self.mode == "post_eia_breakout":
                    d = 1 if imp > 0 else (-1 if imp < 0 else 0)
                else:
                    d = -1 if imp > 0 else (1 if imp < 0 else 0)
                if d != 0:
                    sig = self._make_entry_signal(
                        sym, d, view, atr, tag=f"eia_{self.mode}"
                    )
                    if sig is not None:
                        sigs.append(sig)
        return sigs


# ---------------------------------------------------------------------------
# 11. REOPENED: Natural-Gas & Energy Calendar Seasonality (D1)
# ---------------------------------------------------------------------------
class EnergySeasonalityStrategy(_ManagedExitBase):
    """Calendar seasonality for NATGAS (injection/withdrawal) and Crude (driving season).

    - NATGAS modes:
        * winter_build_long: Long Sep-Nov (pre-winter storage/heating build), flat otherwise
        * full_seasonal_long_short: Long Sep-Nov & Mar-May, Short Dec-Feb (post-peak winter fade) & Jun-Aug
        * seasonal_trend_gated: Long Sep-Nov only if close > SMA50; Short Dec-Feb only if close < SMA50
    - Crude (WTI/BRENT) modes:
        * driving_seasonal: Long Feb-Jun (pre-driving & summer demand), Short Sep-Nov (refinery turnaround)
        * seasonal_trend_gated: Same windows gated by close vs SMA50
    """

    name = "REOPENED_ENERGY_SEASONALITY"

    def __init__(
        self,
        mode: str = "winter_build_long",
        exit_mode: str = "signal",
        stop_atr_mult: float = 1.5,
    ) -> None:
        super().__init__(exit_mode=exit_mode, stop_atr_mult=stop_atr_mult)
        self.mode = mode

    def params(self) -> dict[str, Any]:
        return {
            "family": "REOPENED_ENERGY_SEASONALITY",
            "reopened": True,
            "mode": self.mode,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        m = ts.month
        for sym, view in history.items():
            if len(view) < 55:
                continue
            atr = _atr(view, 14)
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="seas_exit"))
                continue

            sma50 = float(np.mean(view.close[-50:]))
            close = float(view.close[-1])
            d = 0
            if self.mode == "winter_build_long":
                d = 1 if m in (9, 10, 11) else 0
            elif self.mode == "full_seasonal_long_short":
                if m in (9, 10, 11, 3, 4):
                    d = 1
                elif m in (12, 1, 2, 7, 8):
                    d = -1
            elif self.mode == "seasonal_trend_gated":
                if sym == "NATGAS":
                    if m in (9, 10, 11) and close > sma50:
                        d = 1
                    elif m in (12, 1, 2) and close < sma50:
                        d = -1
                else:
                    if m in (2, 3, 4, 5, 6) and close > sma50:
                        d = 1
                    elif m in (9, 10, 11) and close < sma50:
                        d = -1
            elif self.mode == "driving_seasonal":
                if m in (2, 3, 4, 5, 6):
                    d = 1
                elif m in (9, 10, 11):
                    d = -1

            if d != self._pos_dir.get(sym, 0):
                sig = self._make_entry_signal(
                    sym, d, view, atr, tag=f"seas_{self.mode}"
                )
                if sig is not None:
                    sigs.append(sig)
        return sigs

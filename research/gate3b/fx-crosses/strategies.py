"""Project APEX Gate 3B — FX Crosses Strategy Library (APEX-G3B-FXX).

All strategies are strictly causal (operate only on BarHistoryView <= ts) and
use O(window) slicing for fast execution on H1/M15.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Signal


def _atr(
    high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14
) -> float:
    n = len(close)
    if n < period + 1:
        return 0.0
    h = high[-(period + 1) :]
    lo = low[-(period + 1) :]
    c_prev = close[-(period + 1) : -1]
    tr = np.maximum(
        h[1:] - lo[1:], np.maximum(np.abs(h[1:] - c_prev), np.abs(lo[1:] - c_prev))
    )
    val = float(np.mean(tr))
    return val if np.isfinite(val) and val > 0.0 else 0.0


def _ema_last(arr: np.ndarray, span: int) -> float:
    # Fast causal EMA over tail of 4*span bars (error < 1e-4)
    w = min(len(arr), max(span * 4, span + 10))
    sub = arr[-w:]
    alpha = 2.0 / (span + 1.0)
    val = float(sub[0])
    for x in sub[1:]:
        val = alpha * float(x) + (1.0 - alpha) * val
    return val


class WarmupGatedStrategy(Strategy):
    """Wraps a single-symbol strategy: gates signals before trade_start_ts and
    filters history to target_symbol only (so FX conversion pair is never traded).
    """

    def __init__(
        self,
        inner: Strategy,
        target_symbol: str,
        trade_start_ts: datetime | None = None,
    ) -> None:
        self.inner = inner
        self.target_symbol = target_symbol
        self.trade_start_ts = trade_start_ts
        self.name = inner.name

    def params(self) -> dict[str, Any]:
        p = dict(self.inner.params())
        p["target_symbol"] = self.target_symbol
        return p

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        if self.target_symbol not in history:
            return []
        sub_hist = {self.target_symbol: history[self.target_symbol]}
        sigs = self.inner.generate_signals(ts, sub_hist)
        if self.trade_start_ts is not None and ts < self.trade_start_ts:
            return []
        return sigs


class _TrailMixin:
    """Causal ATR trailing-stop / time-stop state tracker per symbol."""

    def _init_state(self) -> None:
        self._pos_dir: int = 0
        self._peak_px: float = 0.0
        self._bars_in_pos: int = 0

    def _check_exit_state(
        self,
        close_px: float,
        atr: float,
        exit_mode: str,
        trail_atr_mult: float = 2.0,
        max_hold_bars: int = 20,
    ) -> bool:
        if self._pos_dir == 0:
            return False
        self._bars_in_pos += 1
        if exit_mode == "atr_trail" and atr > 0:
            if self._pos_dir > 0:
                if close_px > self._peak_px:
                    self._peak_px = close_px
                if close_px <= self._peak_px - trail_atr_mult * atr:
                    self._pos_dir = 0
                    self._bars_in_pos = 0
                    return True
            else:
                if close_px < self._peak_px:
                    self._peak_px = close_px
                if close_px >= self._peak_px + trail_atr_mult * atr:
                    self._pos_dir = 0
                    self._bars_in_pos = 0
                    return True
        elif exit_mode == "time_stop":
            if self._bars_in_pos >= max_hold_bars:
                self._pos_dir = 0
                self._bars_in_pos = 0
                return True
        return False

    def _enter_state(self, direction: int, close_px: float) -> None:
        self._pos_dir = direction
        self._peak_px = close_px
        self._bars_in_pos = 0


def _make_signal(
    sym: str,
    direction: int,
    atr: float,
    exit_mode: str,
    stop_atr_mult: float,
    tag: str,
) -> Signal:
    stop_dist = atr * stop_atr_mult if atr > 0 else None
    target_dist = (
        (stop_dist * 2.5)
        if (exit_mode == "fixed_2p5r" and stop_dist is not None)
        else None
    )
    return Signal(
        symbol=sym,
        direction=direction,
        strength=1.0,
        stop_distance=stop_dist,
        target_distance=target_dist,
        tag=tag,
    )


# 1. T01_TSMOM (Gate 3)
class FxxT01Strategy(_TrailMixin, Strategy):
    name = "T01_TSMOM"

    def __init__(
        self,
        lookback: int = 60,
        rebalance: int = 10,
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 1.5,
    ) -> None:
        self.lookback = lookback
        self.rebalance = rebalance
        self.exit_mode = exit_mode
        self.stop_atr_mult = stop_atr_mult
        self._cnt = 0
        self._init_state()

    def params(self) -> dict[str, Any]:
        return {
            "family": self.name,
            "reopened": False,
            "lookback": self.lookback,
            "rebalance": self.rebalance,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sym, view = next(iter(history.items()))
        n = len(view)
        if n <= max(self.lookback, 16):
            return []
        c = view.close
        atr = _atr(view.high, view.low, c, 14)
        if self._check_exit_state(float(c[-1]), atr, self.exit_mode):
            return [Signal(symbol=sym, direction=0, tag="t01_exit")]
        self._cnt += 1
        if (self._cnt - 1) % self.rebalance != 0:
            return []
        ret = float(c[-1] / c[-1 - self.lookback] - 1.0)
        d = 1 if ret > 0 else (-1 if ret < 0 else 0)
        if d != 0:
            self._enter_state(d, float(c[-1]))
        return [
            _make_signal(
                sym,
                d,
                atr,
                self.exit_mode,
                self.stop_atr_mult,
                f"t01_lb{self.lookback}",
            )
        ]


# 2. T02_MULTI_TREND (Gate 3)
class FxxT02Strategy(_TrailMixin, Strategy):
    name = "T02_MULTI_TREND"

    def __init__(
        self,
        lbs: tuple[int, int, int] = (21, 63, 252),
        rebalance: int = 10,
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 1.5,
    ) -> None:
        self.lbs = lbs
        self.rebalance = rebalance
        self.exit_mode = exit_mode
        self.stop_atr_mult = stop_atr_mult
        self._cnt = 0
        self._init_state()

    def params(self) -> dict[str, Any]:
        return {
            "family": self.name,
            "reopened": False,
            "lbs": list(self.lbs),
            "rebalance": self.rebalance,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sym, view = next(iter(history.items()))
        n = len(view)
        if n <= max(self.lbs) + 1:
            return []
        c = view.close
        atr = _atr(view.high, view.low, c, 14)
        if self._check_exit_state(float(c[-1]), atr, self.exit_mode):
            return [Signal(symbol=sym, direction=0, tag="t02_exit")]
        self._cnt += 1
        if (self._cnt - 1) % self.rebalance != 0:
            return []
        score = sum(
            1 if c[-1] > c[-1 - lb] else (-1 if c[-1] < c[-1 - lb] else 0)
            for lb in self.lbs
        )
        d = 1 if score > 0 else (-1 if score < 0 else 0)
        if d != 0:
            self._enter_state(d, float(c[-1]))
        return [
            _make_signal(sym, d, atr, self.exit_mode, self.stop_atr_mult, "t02_blend")
        ]


# 3. T09_DONCHIAN (Gate 3 — now tested on all FX crosses)
class FxxT09DonchianStrategy(_TrailMixin, Strategy):
    name = "T09_DONCHIAN"

    def __init__(
        self,
        entry_n: int = 20,
        exit_mode: str = "channel_exit",
        stop_atr_mult: float = 1.5,
    ) -> None:
        self.entry_n = entry_n
        self.exit_n = max(5, entry_n // 2)
        self.exit_mode = exit_mode
        self.stop_atr_mult = stop_atr_mult
        self._init_state()

    def params(self) -> dict[str, Any]:
        return {
            "family": self.name,
            "reopened": False,
            "entry_n": self.entry_n,
            "exit_n": self.exit_n,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sym, view = next(iter(history.items()))
        n = len(view)
        if n <= max(self.entry_n + 2, 16):
            return []
        h, lo, c = view.high, view.low, view.close
        px = float(c[-1])
        atr = _atr(h, lo, c, 14)

        if self.exit_mode == "channel_exit" and self._pos_dir != 0:
            ex_hi = float(np.max(h[-self.exit_n - 1 : -1]))
            ex_lo = float(np.min(lo[-self.exit_n - 1 : -1]))
            if (self._pos_dir > 0 and px < ex_lo) or (self._pos_dir < 0 and px > ex_hi):
                self._pos_dir = 0
                return [
                    Signal(symbol=sym, direction=0, tag=f"t09_ch_exit_{self.exit_n}")
                ]
        elif self._check_exit_state(px, atr, self.exit_mode):
            return [Signal(symbol=sym, direction=0, tag="t09_trail_exit")]

        hi_n = float(np.max(h[-self.entry_n - 1 : -1]))
        lo_n = float(np.min(lo[-self.entry_n - 1 : -1]))
        if px > hi_n and self._pos_dir != 1:
            self._enter_state(1, px)
            return [
                _make_signal(
                    sym,
                    1,
                    atr,
                    self.exit_mode,
                    self.stop_atr_mult,
                    f"t09_long_{self.entry_n}",
                )
            ]
        if px < lo_n and self._pos_dir != -1:
            self._enter_state(-1, px)
            return [
                _make_signal(
                    sym,
                    -1,
                    atr,
                    self.exit_mode,
                    self.stop_atr_mult,
                    f"t09_short_{self.entry_n}",
                )
            ]
        return []


# 4. R09_ZSCORE_REV (Gate 3)
class FxxR09ZScoreStrategy(_TrailMixin, Strategy):
    name = "R09_ZSCORE_REV"

    def __init__(
        self,
        window: int = 20,
        z_entry: float = 2.0,
        exit_mode: str = "time_stop",
        max_hold: int = 10,
        stop_atr_mult: float = 1.5,
    ) -> None:
        self.window = window
        self.z_entry = z_entry
        self.exit_mode = exit_mode
        self.max_hold = max_hold
        self.stop_atr_mult = stop_atr_mult
        self._init_state()

    def params(self) -> dict[str, Any]:
        return {
            "family": self.name,
            "reopened": False,
            "window": self.window,
            "z_entry": self.z_entry,
            "exit_mode": self.exit_mode,
            "max_hold": self.max_hold,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sym, view = next(iter(history.items()))
        n = len(view)
        if n <= max(self.window + 2, 16):
            return []
        c = view.close
        px = float(c[-1])
        atr = _atr(view.high, view.low, c, 14)
        win = c[-self.window :]
        mu = float(np.mean(win))
        sd = float(np.std(win))
        if sd <= 1e-12:
            return []
        z = (px - mu) / sd

        if self._pos_dir != 0:
            if self.exit_mode == "time_stop":
                if (
                    (self._pos_dir > 0 and z >= 0.0)
                    or (self._pos_dir < 0 and z <= 0.0)
                    or self._check_exit_state(
                        px, atr, "time_stop", max_hold_bars=self.max_hold
                    )
                ):
                    self._pos_dir = 0
                    self._bars_in_pos = 0
                    return [Signal(symbol=sym, direction=0, tag="r09_exit")]
            else:
                self._bars_in_pos += 1

        if z <= -self.z_entry and self._pos_dir != 1:
            self._enter_state(1, px)
            return [
                _make_signal(
                    sym,
                    1,
                    atr,
                    self.exit_mode,
                    self.stop_atr_mult,
                    f"r09_long_w{self.window}",
                )
            ]
        if z >= self.z_entry and self._pos_dir != -1:
            self._enter_state(-1, px)
            return [
                _make_signal(
                    sym,
                    -1,
                    atr,
                    self.exit_mode,
                    self.stop_atr_mult,
                    f"r09_short_w{self.window}",
                )
            ]
        return []


# 5. BOLLINGER_REV (Gate 3)
class FxxBollingerStrategy(_TrailMixin, Strategy):
    name = "BOLLINGER_REV"

    def __init__(
        self,
        window: int = 20,
        k: float = 2.0,
        exit_mode: str = "channel_exit",
        stop_atr_mult: float = 1.5,
    ) -> None:
        self.window = window
        self.k = k
        self.exit_mode = exit_mode
        self.stop_atr_mult = stop_atr_mult
        self._init_state()

    def params(self) -> dict[str, Any]:
        return {
            "family": self.name,
            "reopened": False,
            "window": self.window,
            "k": self.k,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sym, view = next(iter(history.items()))
        n = len(view)
        if n <= max(self.window + 2, 16):
            return []
        c = view.close
        px = float(c[-1])
        atr = _atr(view.high, view.low, c, 14)
        win = c[-self.window :]
        mu = float(np.mean(win))
        sd = float(np.std(win))
        if sd <= 1e-12:
            return []
        upper = mu + self.k * sd
        lower = mu - self.k * sd

        if self.exit_mode == "channel_exit" and self._pos_dir != 0:
            if (self._pos_dir > 0 and px >= mu) or (self._pos_dir < 0 and px <= mu):
                self._pos_dir = 0
                return [Signal(symbol=sym, direction=0, tag="bb_mid_exit")]

        if px < lower and self._pos_dir != 1:
            self._enter_state(1, px)
            return [
                _make_signal(sym, 1, atr, self.exit_mode, self.stop_atr_mult, "bb_long")
            ]
        if px > upper and self._pos_dir != -1:
            self._enter_state(-1, px)
            return [
                _make_signal(
                    sym, -1, atr, self.exit_mode, self.stop_atr_mult, "bb_short"
                )
            ]
        return []


# 6. CARRY_TILT (Gate 3 — strictly lagged 1-month CARRY_3M_DIFF tilt on Donchian-20)
class FxxCarryTiltStrategy(_TrailMixin, Strategy):
    name = "CARRY_TILT"

    def __init__(
        self,
        carry_dates_ord: np.ndarray,
        carry_diffs: np.ndarray,
        entry_n: int = 20,
        exit_mode: str = "channel_exit",
        stop_atr_mult: float = 1.5,
    ) -> None:
        self._carry_dates_ord = carry_dates_ord
        self._carry_diffs = carry_diffs
        self.entry_n = entry_n
        self.exit_n = max(5, entry_n // 2)
        self.exit_mode = exit_mode
        self.stop_atr_mult = stop_atr_mult
        self._init_state()

    def params(self) -> dict[str, Any]:
        return {
            "family": self.name,
            "reopened": False,
            "entry_n": self.entry_n,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def _lagged_carry_sign(self, ts: datetime) -> int:
        # Strictly lagged by 1 calendar month: use latest date <= (first of prev month)
        y, m = ts.year, ts.month - 1
        if m == 0:
            y -= 1
            m = 12
        cutoff = datetime(y, m, 1).toordinal()
        idx = int(np.searchsorted(self._carry_dates_ord, cutoff, side="right")) - 1
        if idx < 0:
            return 0
        diff = float(self._carry_diffs[idx])
        if diff > 0.15:
            return 1
        if diff < -0.15:
            return -1
        return 0

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sym, view = next(iter(history.items()))
        n = len(view)
        if n <= max(self.entry_n + 2, 16):
            return []
        h, lo, c = view.high, view.low, view.close
        px = float(c[-1])
        atr = _atr(h, lo, c, 14)

        if self.exit_mode == "channel_exit" and self._pos_dir != 0:
            ex_hi = float(np.max(h[-self.exit_n - 1 : -1]))
            ex_lo = float(np.min(lo[-self.exit_n - 1 : -1]))
            if (self._pos_dir > 0 and px < ex_lo) or (self._pos_dir < 0 and px > ex_hi):
                self._pos_dir = 0
                return [Signal(symbol=sym, direction=0, tag="carry_ch_exit")]

        csign = self._lagged_carry_sign(ts)
        if csign == 0:
            return []
        hi_n = float(np.max(h[-self.entry_n - 1 : -1]))
        lo_n = float(np.min(lo[-self.entry_n - 1 : -1]))
        if csign > 0 and px > hi_n and self._pos_dir != 1:
            self._enter_state(1, px)
            return [
                _make_signal(
                    sym, 1, atr, self.exit_mode, self.stop_atr_mult, "carry_long"
                )
            ]
        if csign < 0 and px < lo_n and self._pos_dir != -1:
            self._enter_state(-1, px)
            return [
                _make_signal(
                    sym, -1, atr, self.exit_mode, self.stop_atr_mult, "carry_short"
                )
            ]
        return []


# 7. SESSION_BO (REOPENED — Intraday H1/M15 London & NY opening-range breakout)
class FxxSessionBreakoutStrategy(_TrailMixin, Strategy):
    name = "SESSION_BO"

    def __init__(
        self,
        session: str = "london_open",
        exit_mode: str = "time_stop",
        stop_atr_mult: float = 1.2,
    ) -> None:
        self.session = session  # "london_open" | "ny_open"
        self.exit_mode = exit_mode
        self.stop_atr_mult = stop_atr_mult
        self._cur_day: int = -1
        self._rng_hi: float = -np.inf
        self._rng_lo: float = np.inf
        self._traded_today: bool = False
        self._init_state()

    def params(self) -> dict[str, Any]:
        return {
            "family": self.name,
            "reopened": True,
            "session": self.session,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sym, view = next(iter(history.items()))
        if len(view) < 20:
            return []
        day = ts.toordinal()
        hr = ts.hour
        h_px = float(view.high[-1])
        l_px = float(view.low[-1])
        c_px = float(view.close[-1])

        if day != self._cur_day:
            self._cur_day = day
            self._rng_hi = -np.inf
            self._rng_lo = np.inf
            self._traded_today = False
            if self._pos_dir != 0 and self.exit_mode == "time_stop":
                self._pos_dir = 0
                return [Signal(symbol=sym, direction=0, tag="sess_day_close")]

        if self.session == "london_open":
            rng_start, rng_end, trd_end, exit_hr = 0, 7, 12, 16
        else:  # ny_open
            rng_start, rng_end, trd_end, exit_hr = 7, 13, 18, 21

        if rng_start <= hr < rng_end:
            if h_px > self._rng_hi:
                self._rng_hi = h_px
            if l_px < self._rng_lo:
                self._rng_lo = l_px
            return []

        if self.exit_mode == "time_stop" and self._pos_dir != 0 and hr >= exit_hr:
            self._pos_dir = 0
            return [Signal(symbol=sym, direction=0, tag=f"sess_close_{self.session}")]

        if (
            rng_end <= hr < trd_end
            and not self._traded_today
            and np.isfinite(self._rng_hi)
            and np.isfinite(self._rng_lo)
        ):
            atr = _atr(view.high, view.low, view.close, 14)
            if atr <= 0:
                return []
            if c_px > self._rng_hi:
                self._traded_today = True
                self._enter_state(1, c_px)
                return [
                    _make_signal(
                        sym,
                        1,
                        atr,
                        self.exit_mode,
                        self.stop_atr_mult,
                        f"sess_long_{self.session}",
                    )
                ]
            if c_px < self._rng_lo:
                self._traded_today = True
                self._enter_state(-1, c_px)
                return [
                    _make_signal(
                        sym,
                        -1,
                        atr,
                        self.exit_mode,
                        self.stop_atr_mult,
                        f"sess_short_{self.session}",
                    )
                ]
        return []


# 8. VOL_SQUEEZE (REOPENED — ATR/close compression <= 25th pct + 10-bar breakout)
class FxxVolSqueezeStrategy(_TrailMixin, Strategy):
    name = "VOL_SQUEEZE"

    def __init__(
        self,
        pct_win: int = 60,
        bo_n: int = 10,
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 1.5,
    ) -> None:
        self.pct_win = pct_win
        self.bo_n = bo_n
        self.exit_mode = exit_mode
        self.stop_atr_mult = stop_atr_mult
        self._atr_ratio_hist: list[float] = []
        self._init_state()

    def params(self) -> dict[str, Any]:
        return {
            "family": self.name,
            "reopened": True,
            "pct_win": self.pct_win,
            "bo_n": self.bo_n,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sym, view = next(iter(history.items()))
        n = len(view)
        if n < 20:
            return []
        h, lo, c = view.high, view.low, view.close
        px = float(c[-1])
        atr = _atr(h, lo, c, 14)
        if atr <= 0 or px <= 0:
            return []
        ratio = atr / px
        self._atr_ratio_hist.append(ratio)
        if len(self._atr_ratio_hist) > self.pct_win + 5:
            self._atr_ratio_hist.pop(0)

        if self._check_exit_state(px, atr, self.exit_mode):
            return [Signal(symbol=sym, direction=0, tag="sqz_exit")]

        if len(self._atr_ratio_hist) < self.pct_win:
            return []
        # Was in squeeze on prior bar (<= 25th percentile of trailing pct_win)
        hist_arr = np.asarray(self._atr_ratio_hist[-self.pct_win :], dtype=float)
        thresh = float(np.percentile(hist_arr[:-1], 25.0))
        in_squeeze = self._atr_ratio_hist[-2] <= thresh
        if not in_squeeze:
            return []

        hi_b = float(np.max(h[-self.bo_n - 1 : -1]))
        lo_b = float(np.min(lo[-self.bo_n - 1 : -1]))
        if px > hi_b and self._pos_dir != 1:
            self._enter_state(1, px)
            return [
                _make_signal(
                    sym, 1, atr, self.exit_mode, self.stop_atr_mult, "sqz_long"
                )
            ]
        if px < lo_b and self._pos_dir != -1:
            self._enter_state(-1, px)
            return [
                _make_signal(
                    sym, -1, atr, self.exit_mode, self.stop_atr_mult, "sqz_short"
                )
            ]
        return []


# 9. MA_CROSS (REOPENED — EMA fast/slow crossover)
class FxxMACrossStrategy(_TrailMixin, Strategy):
    name = "MA_CROSS"

    def __init__(
        self,
        fast: int = 10,
        slow: int = 30,
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 1.5,
    ) -> None:
        self.fast = fast
        self.slow = slow
        self.exit_mode = exit_mode
        self.stop_atr_mult = stop_atr_mult
        self._af = 2.0 / (fast + 1.0)
        self._as = 2.0 / (slow + 1.0)
        self._ef: float | None = None
        self._es: float | None = None
        self._prev_diff: float | None = None
        self._init_state()

    def params(self) -> dict[str, Any]:
        return {
            "family": self.name,
            "reopened": True,
            "fast": self.fast,
            "slow": self.slow,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sym, view = next(iter(history.items()))
        n = len(view)
        c = view.close
        px = float(c[-1])
        if self._ef is None:
            self._ef = px
            self._es = px
            return []
        self._ef = self._af * px + (1.0 - self._af) * self._ef
        self._es = self._as * px + (1.0 - self._as) * self._es
        if n <= self.slow + 5:
            self._prev_diff = self._ef - self._es
            return []
        atr = _atr(view.high, view.low, c, 14)
        diff = self._ef - self._es
        prev = self._prev_diff
        self._prev_diff = diff

        if self._check_exit_state(px, atr, self.exit_mode):
            return [Signal(symbol=sym, direction=0, tag="ma_exit")]
        if prev is None:
            return []
        if prev <= 0.0 and diff > 0.0 and self._pos_dir != 1:
            self._enter_state(1, px)
            return [
                _make_signal(
                    sym,
                    1,
                    atr,
                    self.exit_mode,
                    self.stop_atr_mult,
                    f"ma_long_{self.fast}_{self.slow}",
                )
            ]
        if prev >= 0.0 and diff < 0.0 and self._pos_dir != -1:
            self._enter_state(-1, px)
            return [
                _make_signal(
                    sym,
                    -1,
                    atr,
                    self.exit_mode,
                    self.stop_atr_mult,
                    f"ma_short_{self.fast}_{self.slow}",
                )
            ]
        return []


# 10. ROC_TREND (REOPENED — ROC momentum with slow SMA trend filter)
class FxxROCTrendStrategy(_TrailMixin, Strategy):
    name = "ROC_TREND"

    def __init__(
        self,
        roc_n: int = 20,
        sma_n: int = 100,
        rebalance: int = 5,
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 1.5,
    ) -> None:
        self.roc_n = roc_n
        self.sma_n = sma_n
        self.rebalance = rebalance
        self.exit_mode = exit_mode
        self.stop_atr_mult = stop_atr_mult
        self._cnt = 0
        self._init_state()

    def params(self) -> dict[str, Any]:
        return {
            "family": self.name,
            "reopened": True,
            "roc_n": self.roc_n,
            "sma_n": self.sma_n,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sym, view = next(iter(history.items()))
        n = len(view)
        if n <= max(self.sma_n, self.roc_n) + 2:
            return []
        c = view.close
        px = float(c[-1])
        atr = _atr(view.high, view.low, c, 14)

        if self._check_exit_state(px, atr, self.exit_mode):
            return [Signal(symbol=sym, direction=0, tag="roc_exit")]

        self._cnt += 1
        if (self._cnt - 1) % self.rebalance != 0:
            return []
        sma = float(np.mean(c[-self.sma_n :]))
        roc = float(c[-1] / c[-1 - self.roc_n] - 1.0)
        if px > sma and roc > 0.005 and self._pos_dir != 1:
            self._enter_state(1, px)
            return [
                _make_signal(
                    sym, 1, atr, self.exit_mode, self.stop_atr_mult, "roc_long"
                )
            ]
        if px < sma and roc < -0.005 and self._pos_dir != -1:
            self._enter_state(-1, px)
            return [
                _make_signal(
                    sym, -1, atr, self.exit_mode, self.stop_atr_mult, "roc_short"
                )
            ]
        return []

"""Strictly causal strategy library for Project APEX Gate 3B FX Majors.

Covers both Gate 3 families (partially contaminated holdout) and REOPENED hypotheses (clean holdout).
All indicators use O(1) incremental or bounded-window slice computations for speed on M15/H1.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo
from typing import Any

import numpy as np

from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Signal


def _atr_fast(view: BarHistoryView, period: int = 14) -> float:
    n = len(view)
    if n < period + 1:
        return 0.0
    h = view.high[n - period :]
    l = view.low[n - period :]
    pc = view.close[n - period - 1 : n - 1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    return float(np.mean(tr))


def _ema_tail(arr: np.ndarray, span: int) -> float:
    """Compute causal EMA on a bounded tail (min(len, 4*span)) for speed."""
    n = len(arr)
    w = min(n, max(span * 4, span + 20))
    sub = arr[n - w :]
    alpha = 2.0 / (span + 1.0)
    val = float(sub[0])
    for x in sub[1:]:
        val = alpha * float(x) + (1.0 - alpha) * val
    return val


class _BaseManagedStrategy(Strategy):
    """Base helper providing causal trailing stop, channel exit, and time stop management."""

    def __init__(
        self,
        exit_mode: str = "fixed_2.5R",
        stop_atr_mult: float = 1.5,
        trail_atr_mult: float = 2.0,
        channel_exit_n: int = 10,
        max_hold_bars: int = 20,
        target_rr: float = 2.5,
    ) -> None:
        self.exit_mode = exit_mode
        self.stop_atr_mult = stop_atr_mult
        self.trail_atr_mult = trail_atr_mult
        self.channel_exit_n = channel_exit_n
        self.max_hold_bars = max_hold_bars
        self.target_rr = max(2.5, target_rr)
        # Per-symbol causal state (synchronized with approximate stop/target hits)
        self._pos_dir: dict[str, int] = {}
        self._bars_in_pos: dict[str, int] = {}
        self._best_price: dict[str, float] = {}
        self._stop_px: dict[str, float] = {}
        self._target_px: dict[str, float | None] = {}

    def _reset_pos(self, sym: str) -> None:
        self._pos_dir[sym] = 0
        self._bars_in_pos[sym] = 0
        self._best_price.pop(sym, None)
        self._stop_px.pop(sym, None)
        self._target_px.pop(sym, None)

    def _open_signal(
        self,
        sym: str,
        direction: int,
        close_px: float,
        stop_dist: float,
        tag: str = "",
    ) -> Signal:
        self._pos_dir[sym] = direction
        self._bars_in_pos[sym] = 0
        self._best_price[sym] = close_px
        target_dist = (
            stop_dist * self.target_rr if self.exit_mode == "fixed_2.5R" else None
        )
        if direction == 1:
            self._stop_px[sym] = close_px - stop_dist
            self._target_px[sym] = (
                (close_px + target_dist) if target_dist is not None else None
            )
        else:
            self._stop_px[sym] = close_px + stop_dist
            self._target_px[sym] = (
                (close_px - target_dist) if target_dist is not None else None
            )
        return Signal(
            symbol=sym,
            direction=direction,
            stop_distance=stop_dist,
            target_distance=target_dist,
            tag=tag,
        )

    def _sync_stop_target(self, sym: str, view: BarHistoryView) -> None:
        """Reset internal tracker if the current bar touched the protective stop or take-profit."""
        d = self._pos_dir.get(sym, 0)
        if d == 0:
            return
        h = float(view.high[-1])
        l = float(view.low[-1])
        sp = self._stop_px.get(sym)
        tp = self._target_px.get(sym)
        if d == 1:
            if (sp is not None and l <= sp) or (tp is not None and h >= tp):
                self._reset_pos(sym)
        else:
            if (sp is not None and h >= sp) or (tp is not None and l <= tp):
                self._reset_pos(sym)

    def _check_managed_exit(self, sym: str, view: BarHistoryView, atr: float) -> bool:
        """Return True if an open position should emit a flat exit signal on this bar close."""
        self._sync_stop_target(sym, view)
        d = self._pos_dir.get(sym, 0)
        if d == 0:
            return False
        self._bars_in_pos[sym] = self._bars_in_pos.get(sym, 0) + 1
        c = float(view.close[-1])
        h = float(view.high[-1])
        l = float(view.low[-1])

        if self.exit_mode == "atr_trail":
            if d == 1:
                bp = max(self._best_price.get(sym, h), h)
                self._best_price[sym] = bp
                if c < bp - self.trail_atr_mult * atr:
                    self._reset_pos(sym)
                    return True
            else:
                bp = min(self._best_price.get(sym, l), l)
                self._best_price[sym] = bp
                if c > bp + self.trail_atr_mult * atr:
                    self._reset_pos(sym)
                    return True
        elif self.exit_mode == "channel_exit":
            n = len(view)
            en = self.channel_exit_n
            if n > en:
                if d == 1 and c < float(np.min(view.low[n - en - 1 : n - 1])):
                    self._reset_pos(sym)
                    return True
                if d == -1 and c > float(np.max(view.high[n - en - 1 : n - 1])):
                    self._reset_pos(sym)
                    return True
        elif self.exit_mode == "time_stop":
            if self._bars_in_pos[sym] >= self.max_hold_bars:
                self._reset_pos(sym)
                return True
        return False


# ---------------------------------------------------------------------------
# A. GATE 3 FAMILIES (holdout = partially contaminated)
# ---------------------------------------------------------------------------


class FX_T01_TSMOM(_BaseManagedStrategy):
    name = "T01_TSMOM"

    def __init__(
        self,
        lookback: int = 120,
        rebalance: int = 20,
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 1.5,
    ) -> None:
        super().__init__(exit_mode=exit_mode, stop_atr_mult=stop_atr_mult)
        self.lookback = lookback
        self.rebalance = rebalance
        self._cnt: dict[str, int] = {}

    def params(self) -> dict[str, Any]:
        return {
            "family": "T01_TSMOM",
            "reopened": False,
            "lookback": self.lookback,
            "rebalance": self.rebalance,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        for sym, view in history.items():
            n = len(view)
            if n <= self.lookback + 15:
                continue
            atr = _atr_fast(view, 14)
            if atr <= 0:
                continue
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="managed_exit"))
                continue
            c = self._cnt.get(sym, 0)
            self._cnt[sym] = c + 1
            if c % self.rebalance != 0:
                continue
            ret = float(view.close[-1] / view.close[-1 - self.lookback] - 1.0)
            d = 1 if ret > 0 else (-1 if ret < 0 else 0)
            if d != 0 and d != self._pos_dir.get(sym, 0):
                sigs.append(
                    self._open_signal(
                        sym, d, float(view.close[-1]), self.stop_atr_mult * atr, "t01"
                    )
                )
        return sigs


class FX_T02_MultiTrend(_BaseManagedStrategy):
    name = "T02_MULTI_TREND"

    def __init__(
        self,
        lookbacks: tuple[int, int, int] = (21, 63, 252),
        rebalance: int = 10,
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 1.5,
    ) -> None:
        super().__init__(exit_mode=exit_mode, stop_atr_mult=stop_atr_mult)
        self.lookbacks = lookbacks
        self.rebalance = rebalance
        self._cnt: dict[str, int] = {}

    def params(self) -> dict[str, Any]:
        return {
            "family": "T02_MULTI_TREND",
            "reopened": False,
            "lookbacks": list(self.lookbacks),
            "rebalance": self.rebalance,
            "exit_mode": self.exit_mode,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        max_lb = max(self.lookbacks)
        for sym, view in history.items():
            n = len(view)
            if n <= max_lb + 15:
                continue
            atr = _atr_fast(view, 14)
            if atr <= 0:
                continue
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="managed_exit"))
                continue
            c = self._cnt.get(sym, 0)
            self._cnt[sym] = c + 1
            if c % self.rebalance != 0:
                continue
            score = 0
            last = float(view.close[-1])
            for lb in self.lookbacks:
                r = last / float(view.close[-1 - lb]) - 1.0
                score += 1 if r > 0 else (-1 if r < 0 else 0)
            # Require majority agreement (>= 2 of 3)
            d = 1 if score >= 2 else (-1 if score <= -2 else 0)
            if d == 0 and self._pos_dir.get(sym, 0) != 0:
                self._reset_pos(sym)
                sigs.append(Signal(symbol=sym, direction=0, tag="t02_flat"))
            elif d != 0 and d != self._pos_dir.get(sym, 0):
                sigs.append(
                    self._open_signal(sym, d, last, self.stop_atr_mult * atr, "t02")
                )
        return sigs


class FX_T09_Donchian(_BaseManagedStrategy):
    name = "T09_DONCHIAN"

    def __init__(
        self,
        entry_n: int = 20,
        exit_mode: str = "channel_exit",
        stop_atr_mult: float = 1.5,
    ) -> None:
        super().__init__(
            exit_mode=exit_mode,
            stop_atr_mult=stop_atr_mult,
            channel_exit_n=max(5, entry_n // 2),
        )
        self.entry_n = entry_n

    def params(self) -> dict[str, Any]:
        return {
            "family": "T09_DONCHIAN",
            "reopened": False,
            "entry_n": self.entry_n,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        for sym, view in history.items():
            n = len(view)
            if n <= self.entry_n + 15:
                continue
            atr = _atr_fast(view, 14)
            if atr <= 0:
                continue
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="managed_exit"))
                continue
            c = float(view.close[-1])
            hi = float(np.max(view.high[n - self.entry_n - 1 : n - 1]))
            lo = float(np.min(view.low[n - self.entry_n - 1 : n - 1]))
            d = 1 if c > hi else (-1 if c < lo else 0)
            if d != 0 and d != self._pos_dir.get(sym, 0):
                sigs.append(
                    self._open_signal(sym, d, c, self.stop_atr_mult * atr, "donchian")
                )
        return sigs


class FX_R09_ZScore(_BaseManagedStrategy):
    name = "R09_ZSCORE"

    def __init__(
        self,
        window: int = 20,
        z_entry: float = 2.0,
        exit_mode: str = "fixed_2.5R",
        stop_atr_mult: float = 1.0,
        max_hold_bars: int = 10,
    ) -> None:
        super().__init__(
            exit_mode=exit_mode,
            stop_atr_mult=stop_atr_mult,
            max_hold_bars=max_hold_bars,
        )
        self.window = window
        self.z_entry = z_entry

    def params(self) -> dict[str, Any]:
        return {
            "family": "R09_ZSCORE",
            "reopened": False,
            "window": self.window,
            "z_entry": self.z_entry,
            "exit_mode": self.exit_mode,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        for sym, view in history.items():
            n = len(view)
            if n <= self.window + 15:
                continue
            atr = _atr_fast(view, 14)
            if atr <= 0:
                continue
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="managed_exit"))
                continue
            w = view.close[n - self.window :]
            mu = float(np.mean(w))
            sd = float(np.std(w, ddof=1))
            if sd <= 1e-12:
                continue
            c = float(w[-1])
            z = (c - mu) / sd
            # Mean revert: fade extremes
            d = -1 if z >= self.z_entry else (1 if z <= -self.z_entry else 0)
            if d != 0 and d != self._pos_dir.get(sym, 0):
                sigs.append(
                    self._open_signal(sym, d, c, self.stop_atr_mult * atr, "zscore")
                )
        return sigs


class FX_CarryTilt(_BaseManagedStrategy):
    name = "CARRY_TILT"

    def __init__(
        self,
        carry_series: dict[str, tuple[np.ndarray, np.ndarray]],
        entry_n: int = 20,
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 1.5,
    ) -> None:
        super().__init__(exit_mode=exit_mode, stop_atr_mult=stop_atr_mult)
        self._carry = carry_series
        self.entry_n = entry_n

    def params(self) -> dict[str, Any]:
        return {
            "family": "CARRY_TILT",
            "reopened": False,
            "entry_n": self.entry_n,
            "exit_mode": self.exit_mode,
        }

    def _carry_sign(self, sym: str, ts: datetime) -> int:
        pair = self._carry.get(sym)
        if pair is None:
            return 0
        ts_ns_arr, vals = pair
        cur_ns = int(ts.timestamp() * 1e9)
        idx = int(np.searchsorted(ts_ns_arr, cur_ns, side="right")) - 1
        if idx < 0:
            return 0
        v = float(vals[idx])
        return 1 if v > 0 else (-1 if v < 0 else 0)

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        for sym, view in history.items():
            n = len(view)
            if n <= self.entry_n + 15:
                continue
            atr = _atr_fast(view, 14)
            if atr <= 0:
                continue
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="managed_exit"))
                continue
            cs = self._carry_sign(sym, ts)
            if cs == 0:
                continue
            c = float(view.close[-1])
            hi = float(np.max(view.high[n - self.entry_n - 1 : n - 1]))
            lo = float(np.min(view.low[n - self.entry_n - 1 : n - 1]))
            d = 1 if (c > hi and cs > 0) else (-1 if (c < lo and cs < 0) else 0)
            if d != 0 and d != self._pos_dir.get(sym, 0):
                sigs.append(
                    self._open_signal(sym, d, c, self.stop_atr_mult * atr, "carry_tilt")
                )
        return sigs


# ---------------------------------------------------------------------------
# B. REOPENED HYPOTHESES (flagged REOPENED, holdout = clean)
# ---------------------------------------------------------------------------


# Session clocks for the reopened opening-range breakouts (Gate 3B audit issue 2).
# The original strategies compared the UTC hour of each bar with fixed UTC hours, so the
# "London open" window 07:00-08:00 UTC was the London opening hour only during BST.
# Each session's windows are now defined on the clock of the market that defines them:
#   ORB_LONDON: Europe/London   ORB_NY: America/New_York   ORB_ASIAN: UTC (Tokyo has no DST)
# The pre-declared hour parameters were UTC hours that matched the local session in summer, so
# they are mapped to local hours with the summer offset (London BST = UTC+1, New York EDT = UTC-4).
SESSION_TZ: dict[str, ZoneInfo | None] = {
    "ORB_LONDON": ZoneInfo("Europe/London"),
    "ORB_NY": ZoneInfo("America/New_York"),
    "ORB_ASIAN": None,  # fixed UTC clock
}
SUMMER_UTC_OFFSET_H: dict[str, int] = {
    "ORB_LONDON": 1,
    "ORB_NY": -4,
    "ORB_ASIAN": 0,
}


def session_clock(
    ts: datetime, session_name: str
) -> tuple[tuple[int, int, int], float]:
    """Return (local session day key, local hour as a float) for a UTC bar-open timestamp."""
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    tz = SESSION_TZ.get(session_name)
    local = ts.astimezone(tz) if tz is not None else ts.astimezone(UTC)
    return (local.year, local.month, local.day), local.hour + local.minute / 60.0


class FX_SessionORB(_BaseManagedStrategy):
    """[REOPENED] Opening-Range / Session Breakout (London open, NY open, Asian range) on M15/H1.

    DST-FIXED: ``range_start_h``, ``range_end_h``, ``entry_end_h`` and ``flat_h`` keep the
    original pre-declared UTC values, but are interpreted on the session's local clock
    (see SESSION_TZ) after mapping them with the summer offset. Bar timestamps are UTC bar
    opens and are converted with zoneinfo, so windows follow BST/GMT and EDT/EST changes.
    """

    def __init__(
        self,
        session_name: str = "ORB_LONDON",
        range_start_h: int = 7,
        range_end_h: int = 8,
        entry_end_h: int = 12,
        flat_h: int = 17,
        exit_mode: str = "fixed_2.5R",
        stop_atr_mult: float = 1.0,
    ) -> None:
        super().__init__(
            exit_mode=exit_mode, stop_atr_mult=stop_atr_mult, trail_atr_mult=1.5
        )
        self.name = session_name
        self.session_name = session_name
        self.range_start_h = range_start_h
        self.range_end_h = range_end_h
        self.entry_end_h = entry_end_h
        self.flat_h = flat_h
        off = SUMMER_UTC_OFFSET_H.get(session_name, 0)
        self.local_range_start_h = range_start_h + off
        self.local_range_end_h = range_end_h + off
        self.local_entry_end_h = entry_end_h + off
        self.local_flat_h = flat_h + off
        # Per-symbol daily state (keyed by the session-local calendar day)
        self._cur_day: dict[str, tuple[int, int, int]] = {}
        self._range_hi: dict[str, float] = {}
        self._range_lo: dict[str, float] = {}
        self._range_bars: dict[str, int] = {}
        self._traded_today: dict[str, bool] = {}

    def params(self) -> dict[str, Any]:
        tz = SESSION_TZ.get(self.session_name)
        return {
            "family": self.session_name,
            "reopened": True,
            "range_hours": f"{self.range_start_h:02d}-{self.range_end_h:02d}UTC",
            "session_clock": str(tz) if tz is not None else "UTC",
            "local_range_hours": f"{self.local_range_start_h:02d}-{self.local_range_end_h:02d}",
            "entry_end_h": self.entry_end_h,
            "flat_h": self.flat_h,
            "exit_mode": self.exit_mode,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        day_key, hr = session_clock(ts, self.session_name)

        for sym, view in history.items():
            n = len(view)
            if n < 20:
                continue

            self._sync_stop_target(sym, view)
            if self._cur_day.get(sym) != day_key:
                self._cur_day[sym] = day_key
                self._range_hi[sym] = -math.inf
                self._range_lo[sym] = math.inf
                self._range_bars[sym] = 0
                self._traded_today[sym] = False
                # Close any leftover overnight position for intraday ORB strategies
                if self._pos_dir.get(sym, 0) != 0:
                    self._reset_pos(sym)
                    sigs.append(Signal(symbol=sym, direction=0, tag="eod_reset"))

            h = float(view.high[-1])
            l = float(view.low[-1])
            c = float(view.close[-1])

            # 1. Accumulate opening range strictly causally
            if self.local_range_start_h <= hr < self.local_range_end_h:
                self._range_hi[sym] = max(self._range_hi[sym], h)
                self._range_lo[sym] = min(self._range_lo[sym], l)
                self._range_bars[sym] += 1
                continue

            atr = _atr_fast(view, 14)
            if atr <= 0:
                continue

            # 2. Session end time-stop exit (also enforces intraday flatness before swap rollover)
            if self._pos_dir.get(sym, 0) != 0:
                if hr >= self.local_flat_h and self.exit_mode in (
                    "time_stop",
                    "atr_trail",
                ):
                    self._reset_pos(sym)
                    sigs.append(Signal(symbol=sym, direction=0, tag="session_flat"))
                    continue
                if self.exit_mode == "atr_trail" and self._check_managed_exit(
                    sym, view, atr
                ):
                    sigs.append(Signal(symbol=sym, direction=0, tag="orb_trail"))
                    continue

            # 3. Breakout entry during entry window (max 1 trade per day)
            if (
                self.local_range_end_h <= hr < self.local_entry_end_h
                and not self._traded_today[sym]
                and self._range_bars[sym] >= 1
                and self._pos_dir.get(sym, 0) == 0
            ):
                r_hi = self._range_hi[sym]
                r_lo = self._range_lo[sym]
                r_width = r_hi - r_lo
                if r_width <= 0:
                    continue
                # Stop distance: max(range width, 1.0 * ATR) so stops are never unrealistically tight
                stop_dist = max(r_width, self.stop_atr_mult * atr)
                if c > r_hi:
                    self._traded_today[sym] = True
                    sigs.append(
                        self._open_signal(sym, 1, c, stop_dist, self.session_name)
                    )
                elif c < r_lo:
                    self._traded_today[sym] = True
                    sigs.append(
                        self._open_signal(sym, -1, c, stop_dist, self.session_name)
                    )
        return sigs


class FX_VolSqueeze(_BaseManagedStrategy):
    """[REOPENED] Volatility Squeeze / NR7 / BB-width compression breakout."""

    name = "VOL_SQUEEZE"

    def __init__(
        self,
        trigger: str = "bb_squeeze",  # "bb_squeeze" | "nr7_breakout"
        exit_mode: str = "fixed_2.5R",
        stop_atr_mult: float = 1.5,
    ) -> None:
        super().__init__(
            exit_mode=exit_mode, stop_atr_mult=stop_atr_mult, channel_exit_n=10
        )
        self.trigger = trigger
        self._bb_widths: dict[str, list[float]] = {}

    def params(self) -> dict[str, Any]:
        return {
            "family": "VOL_SQUEEZE",
            "reopened": True,
            "trigger": self.trigger,
            "exit_mode": self.exit_mode,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        for sym, view in history.items():
            n = len(view)
            if n < 30:
                continue
            atr = _atr_fast(view, 14)
            if atr <= 0:
                continue
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="managed_exit"))
                continue

            c = float(view.close[-1])
            d = 0
            if self.trigger == "bb_squeeze":
                w = view.close[n - 20 :]
                mu = float(np.mean(w))
                sd = float(np.std(w, ddof=1))
                bb_w = (4.0 * sd / mu) if mu > 0 else 0.0
                hist = self._bb_widths.setdefault(sym, [])
                hist.append(bb_w)
                if len(hist) > 100:
                    del hist[:-100]
                if len(hist) >= 50:
                    # Previous bar was in bottom 20th percentile of BB width (squeeze)
                    p20 = float(np.percentile(hist[:-1], 20))
                    was_squeezed = hist[-2] <= p20
                    if was_squeezed:
                        hi = float(np.max(view.high[n - 21 : n - 1]))
                        lo = float(np.min(view.low[n - 21 : n - 1]))
                        if c > hi:
                            d = 1
                        elif c < lo:
                            d = -1
            elif self.trigger == "nr7_breakout":
                # Previous bar (n-2) was the narrowest range of the 7 bars ending at n-2
                ranges = view.high[n - 8 : n - 1] - view.low[n - 8 : n - 1]
                if (
                    len(ranges) == 7
                    and float(ranges[-1]) <= float(np.min(ranges)) + 1e-12
                ):
                    nr_hi = float(view.high[n - 2])
                    nr_lo = float(view.low[n - 2])
                    if c > nr_hi:
                        d = 1
                    elif c < nr_lo:
                        d = -1

            if d != 0 and d != self._pos_dir.get(sym, 0):
                sigs.append(
                    self._open_signal(sym, d, c, self.stop_atr_mult * atr, self.trigger)
                )
        return sigs


class FX_MACross(_BaseManagedStrategy):
    """[REOPENED] EMA Crossover family."""

    name = "MA_CROSS"

    def __init__(
        self,
        fast: int = 10,
        slow: int = 30,
        exit_mode: str = "signal_cross",
        stop_atr_mult: float = 1.5,
    ) -> None:
        super().__init__(exit_mode=exit_mode, stop_atr_mult=stop_atr_mult)
        self.fast = fast
        self.slow = slow
        self._ema_f: dict[str, float] = {}
        self._ema_s: dict[str, float] = {}
        self._prev_diff: dict[str, float] = {}

    def params(self) -> dict[str, Any]:
        return {
            "family": "MA_CROSS",
            "reopened": True,
            "fast": self.fast,
            "slow": self.slow,
            "exit_mode": self.exit_mode,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        af = 2.0 / (self.fast + 1.0)
        as_ = 2.0 / (self.slow + 1.0)
        for sym, view in history.items():
            n = len(view)
            c = float(view.close[-1])
            if sym not in self._ema_f:
                self._ema_f[sym] = c
                self._ema_s[sym] = c
                self._prev_diff[sym] = 0.0
                continue
            ef = af * c + (1.0 - af) * self._ema_f[sym]
            es = as_ * c + (1.0 - as_) * self._ema_s[sym]
            self._ema_f[sym] = ef
            self._ema_s[sym] = es
            diff = ef - es
            prev = self._prev_diff[sym]
            self._prev_diff[sym] = diff

            if n <= self.slow + 15:
                continue
            atr = _atr_fast(view, 14)
            if atr <= 0:
                continue
            if self.exit_mode != "signal_cross" and self._check_managed_exit(
                sym, view, atr
            ):
                sigs.append(Signal(symbol=sym, direction=0, tag="managed_exit"))
                continue

            if prev <= 0.0 and diff > 0.0:
                sigs.append(
                    self._open_signal(
                        sym, 1, c, self.stop_atr_mult * atr, "ma_cross_up"
                    )
                )
            elif prev >= 0.0 and diff < 0.0:
                sigs.append(
                    self._open_signal(
                        sym, -1, c, self.stop_atr_mult * atr, "ma_cross_dn"
                    )
                )
        return sigs


class FX_ROCTrend(_BaseManagedStrategy):
    """[REOPENED] Rate-of-Change momentum with EMA200 trend filter."""

    name = "ROC_TREND"

    def __init__(
        self,
        roc_n: int = 20,
        trend_ma: int = 200,
        exit_mode: str = "fixed_2.5R",
        stop_atr_mult: float = 1.5,
        max_hold_bars: int = 20,
    ) -> None:
        super().__init__(
            exit_mode=exit_mode,
            stop_atr_mult=stop_atr_mult,
            max_hold_bars=max_hold_bars,
        )
        self.roc_n = roc_n
        self.trend_ma = trend_ma
        self._ema200: dict[str, float] = {}

    def params(self) -> dict[str, Any]:
        return {
            "family": "ROC_TREND",
            "reopened": True,
            "roc_n": self.roc_n,
            "trend_ma": self.trend_ma,
            "exit_mode": self.exit_mode,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        sigs: list[Signal] = []
        a = 2.0 / (self.trend_ma + 1.0)
        for sym, view in history.items():
            n = len(view)
            c = float(view.close[-1])
            if sym not in self._ema200:
                self._ema200[sym] = c
                continue
            em = a * c + (1.0 - a) * self._ema200[sym]
            self._ema200[sym] = em

            if n <= max(self.trend_ma, self.roc_n) + 15:
                continue
            atr = _atr_fast(view, 14)
            if atr <= 0:
                continue
            if self._check_managed_exit(sym, view, atr):
                sigs.append(Signal(symbol=sym, direction=0, tag="managed_exit"))
                continue

            roc = c - float(view.close[-1 - self.roc_n])
            # Require breakout momentum > 1.0 ATR in direction of EMA200 trend
            d = 1 if (c > em and roc > atr) else (-1 if (c < em and roc < -atr) else 0)
            if d != 0 and d != self._pos_dir.get(sym, 0):
                sigs.append(
                    self._open_signal(sym, d, c, self.stop_atr_mult * atr, "roc_trend")
                )
        return sigs


@dataclass(frozen=True)
class StrategySpec:
    spec_id: str
    family: str
    reopened: bool
    timeframe: str
    horizon: str  # "swing" | "intraday"
    params: dict[str, Any]

    def build(
        self, carry_series: dict[str, tuple[np.ndarray, np.ndarray]] | None = None
    ) -> Strategy:
        p = self.params
        if self.family == "T01_TSMOM":
            return FX_T01_TSMOM(**p)
        if self.family == "T02_MULTI_TREND":
            return FX_T02_MultiTrend(
                lookbacks=tuple(p["lookbacks"]),
                rebalance=p["rebalance"],
                exit_mode=p["exit_mode"],
            )
        if self.family == "T09_DONCHIAN":
            return FX_T09_Donchian(**p)
        if self.family == "R09_ZSCORE":
            return FX_R09_ZScore(**p)
        if self.family == "CARRY_TILT":
            assert carry_series is not None
            return FX_CarryTilt(carry_series=carry_series, **p)
        if self.family in ("ORB_LONDON", "ORB_NY", "ORB_ASIAN"):
            return FX_SessionORB(session_name=self.family, **p)
        if self.family == "VOL_SQUEEZE":
            return FX_VolSqueeze(**p)
        if self.family == "MA_CROSS":
            return FX_MACross(**p)
        if self.family == "ROC_TREND":
            return FX_ROCTrend(**p)
        raise ValueError(f"Unknown family: {self.family}")


def get_predeclared_specs(timeframe: str) -> list[StrategySpec]:
    """Return the exact small pre-declared grid from PLAN.md for a given timeframe."""
    specs: list[StrategySpec] = []
    horizon = "swing" if timeframe in ("D1", "H4") else "intraday"

    if timeframe == "D1":
        for lb in (60, 120, 252):
            for ex in ("atr_trail", "fixed_2.5R"):
                specs.append(
                    StrategySpec(
                        f"T01_lb{lb}_{ex}",
                        "T01_TSMOM",
                        False,
                        "D1",
                        horizon,
                        {"lookback": lb, "rebalance": 20, "exit_mode": ex},
                    )
                )
        for ex in ("atr_trail", "fixed_2.5R"):
            specs.append(
                StrategySpec(
                    f"T02_{ex}",
                    "T02_MULTI_TREND",
                    False,
                    "D1",
                    horizon,
                    {"lookbacks": (21, 63, 252), "rebalance": 10, "exit_mode": ex},
                )
            )
        for en in (20, 55):
            for ex in ("channel_exit", "atr_trail", "fixed_2.5R"):
                specs.append(
                    StrategySpec(
                        f"T09_n{en}_{ex}",
                        "T09_DONCHIAN",
                        False,
                        "D1",
                        horizon,
                        {"entry_n": en, "exit_mode": ex},
                    )
                )
        for ze in (2.0, 2.5):
            for ex in ("fixed_2.5R", "time_stop"):
                specs.append(
                    StrategySpec(
                        f"R09_z{ze}_{ex}",
                        "R09_ZSCORE",
                        False,
                        "D1",
                        horizon,
                        {
                            "window": 20,
                            "z_entry": ze,
                            "exit_mode": ex,
                            "max_hold_bars": 10,
                        },
                    )
                )
        for ex in ("atr_trail", "fixed_2.5R"):
            specs.append(
                StrategySpec(
                    f"CARRY_n20_{ex}",
                    "CARRY_TILT",
                    False,
                    "D1",
                    horizon,
                    {"entry_n": 20, "exit_mode": ex},
                )
            )
        for trig in ("bb_squeeze", "nr7_breakout"):
            for ex in ("fixed_2.5R", "atr_trail", "channel_exit"):
                specs.append(
                    StrategySpec(
                        f"VSQ_{trig}_{ex}",
                        "VOL_SQUEEZE",
                        True,
                        "D1",
                        horizon,
                        {"trigger": trig, "exit_mode": ex},
                    )
                )
        for f, s in ((10, 30), (20, 50)):
            for ex in ("signal_cross", "atr_trail", "fixed_2.5R"):
                specs.append(
                    StrategySpec(
                        f"MAC_{f}_{s}_{ex}",
                        "MA_CROSS",
                        True,
                        "D1",
                        horizon,
                        {"fast": f, "slow": s, "exit_mode": ex},
                    )
                )
        for rn in (10, 20):
            for ex in ("fixed_2.5R", "atr_trail", "time_stop"):
                specs.append(
                    StrategySpec(
                        f"ROC_n{rn}_{ex}",
                        "ROC_TREND",
                        True,
                        "D1",
                        horizon,
                        {
                            "roc_n": rn,
                            "trend_ma": 200,
                            "exit_mode": ex,
                            "max_hold_bars": 20,
                        },
                    )
                )

    elif timeframe == "H4":
        for lb in (60, 120):
            for ex in ("atr_trail", "fixed_2.5R"):
                specs.append(
                    StrategySpec(
                        f"T01_lb{lb}_{ex}",
                        "T01_TSMOM",
                        False,
                        "H4",
                        horizon,
                        {"lookback": lb, "rebalance": 30, "exit_mode": ex},
                    )
                )
        for ex in ("atr_trail", "fixed_2.5R"):
            specs.append(
                StrategySpec(
                    f"T02_{ex}",
                    "T02_MULTI_TREND",
                    False,
                    "H4",
                    horizon,
                    {"lookbacks": (30, 90, 240), "rebalance": 15, "exit_mode": ex},
                )
            )
        for en in (20, 55):
            for ex in ("channel_exit", "atr_trail", "fixed_2.5R"):
                specs.append(
                    StrategySpec(
                        f"T09_n{en}_{ex}",
                        "T09_DONCHIAN",
                        False,
                        "H4",
                        horizon,
                        {"entry_n": en, "exit_mode": ex},
                    )
                )
        for ze in (2.0, 2.5):
            for ex in ("fixed_2.5R", "time_stop"):
                specs.append(
                    StrategySpec(
                        f"R09_z{ze}_{ex}",
                        "R09_ZSCORE",
                        False,
                        "H4",
                        horizon,
                        {
                            "window": 20,
                            "z_entry": ze,
                            "exit_mode": ex,
                            "max_hold_bars": 12,
                        },
                    )
                )
        for ex in ("atr_trail", "fixed_2.5R"):
            specs.append(
                StrategySpec(
                    f"CARRY_n20_{ex}",
                    "CARRY_TILT",
                    False,
                    "H4",
                    horizon,
                    {"entry_n": 20, "exit_mode": ex},
                )
            )
        for trig in ("bb_squeeze", "nr7_breakout"):
            for ex in ("fixed_2.5R", "atr_trail", "channel_exit"):
                specs.append(
                    StrategySpec(
                        f"VSQ_{trig}_{ex}",
                        "VOL_SQUEEZE",
                        True,
                        "H4",
                        horizon,
                        {"trigger": trig, "exit_mode": ex},
                    )
                )
        for f, s in ((10, 30), (20, 50)):
            for ex in ("signal_cross", "atr_trail", "fixed_2.5R"):
                specs.append(
                    StrategySpec(
                        f"MAC_{f}_{s}_{ex}",
                        "MA_CROSS",
                        True,
                        "H4",
                        horizon,
                        {"fast": f, "slow": s, "exit_mode": ex},
                    )
                )
        for rn in (10, 20):
            for ex in ("fixed_2.5R", "atr_trail", "time_stop"):
                specs.append(
                    StrategySpec(
                        f"ROC_n{rn}_{ex}",
                        "ROC_TREND",
                        True,
                        "H4",
                        horizon,
                        {
                            "roc_n": rn,
                            "trend_ma": 200,
                            "exit_mode": ex,
                            "max_hold_bars": 24,
                        },
                    )
                )

    elif timeframe == "H1":
        for lb in (60, 120):
            specs.append(
                StrategySpec(
                    f"T01_lb{lb}_atr_trail",
                    "T01_TSMOM",
                    False,
                    "H1",
                    horizon,
                    {"lookback": lb, "rebalance": 48, "exit_mode": "atr_trail"},
                )
            )
        for en in (20, 55):
            for ex in ("channel_exit", "fixed_2.5R"):
                specs.append(
                    StrategySpec(
                        f"T09_n{en}_{ex}",
                        "T09_DONCHIAN",
                        False,
                        "H1",
                        horizon,
                        {"entry_n": en, "exit_mode": ex},
                    )
                )
        for ze in (2.0, 2.5):
            specs.append(
                StrategySpec(
                    f"R09_z{ze}_fixed_2.5R",
                    "R09_ZSCORE",
                    False,
                    "H1",
                    horizon,
                    {"window": 20, "z_entry": ze, "exit_mode": "fixed_2.5R"},
                )
            )
        # REOPENED Session ORBs (priority)
        for rs, re in ((6, 7), (7, 8)):
            for ex in ("fixed_2.5R", "time_stop", "atr_trail"):
                specs.append(
                    StrategySpec(
                        f"ORBLON_{rs}_{re}_{ex}",
                        "ORB_LONDON",
                        True,
                        "H1",
                        horizon,
                        {
                            "range_start_h": rs,
                            "range_end_h": re,
                            "entry_end_h": 12,
                            "flat_h": 17,
                            "exit_mode": ex,
                        },
                    )
                )
        for rs, re in ((12, 13), (13, 14)):
            for ex in ("fixed_2.5R", "time_stop", "atr_trail"):
                specs.append(
                    StrategySpec(
                        f"ORBNY_{rs}_{re}_{ex}",
                        "ORB_NY",
                        True,
                        "H1",
                        horizon,
                        {
                            "range_start_h": rs,
                            "range_end_h": re,
                            "entry_end_h": 17,
                            "flat_h": 20,
                            "exit_mode": ex,
                        },
                    )
                )
        for ex in ("fixed_2.5R", "time_stop", "atr_trail"):
            specs.append(
                StrategySpec(
                    f"ORBASIA_0_6_{ex}",
                    "ORB_ASIAN",
                    True,
                    "H1",
                    horizon,
                    {
                        "range_start_h": 0,
                        "range_end_h": 6,
                        "entry_end_h": 11,
                        "flat_h": 17,
                        "exit_mode": ex,
                    },
                )
            )
        # REOPENED Vol squeeze, MA cross, ROC
        for trig in ("bb_squeeze", "nr7_breakout"):
            for ex in ("fixed_2.5R", "atr_trail"):
                specs.append(
                    StrategySpec(
                        f"VSQ_{trig}_{ex}",
                        "VOL_SQUEEZE",
                        True,
                        "H1",
                        horizon,
                        {"trigger": trig, "exit_mode": ex},
                    )
                )
        for f, s in ((10, 30), (20, 50)):
            specs.append(
                StrategySpec(
                    f"MAC_{f}_{s}_atr_trail",
                    "MA_CROSS",
                    True,
                    "H1",
                    horizon,
                    {"fast": f, "slow": s, "exit_mode": "atr_trail"},
                )
            )
        for rn in (10, 20):
            specs.append(
                StrategySpec(
                    f"ROC_n{rn}_fixed_2.5R",
                    "ROC_TREND",
                    True,
                    "H1",
                    horizon,
                    {"roc_n": rn, "trend_ma": 200, "exit_mode": "fixed_2.5R"},
                )
            )

    elif timeframe == "M15":
        # Focused intraday grid on M15: priority on REOPENED Session ORBs & Vol Squeeze + Donchian + R09
        for en in (20, 40):
            specs.append(
                StrategySpec(
                    f"T09_n{en}_fixed_2.5R",
                    "T09_DONCHIAN",
                    False,
                    "M15",
                    horizon,
                    {"entry_n": en, "exit_mode": "fixed_2.5R"},
                )
            )
        specs.append(
            StrategySpec(
                "R09_z2.5_fixed_2.5R",
                "R09_ZSCORE",
                False,
                "M15",
                horizon,
                {"window": 20, "z_entry": 2.5, "exit_mode": "fixed_2.5R"},
            )
        )
        for rs, re in ((6, 7), (7, 8)):
            for ex in ("fixed_2.5R", "time_stop", "atr_trail"):
                specs.append(
                    StrategySpec(
                        f"ORBLON_{rs}_{re}_{ex}",
                        "ORB_LONDON",
                        True,
                        "M15",
                        horizon,
                        {
                            "range_start_h": rs,
                            "range_end_h": re,
                            "entry_end_h": 12,
                            "flat_h": 17,
                            "exit_mode": ex,
                        },
                    )
                )
        for rs, re in ((12, 13), (13, 14)):
            for ex in ("fixed_2.5R", "time_stop", "atr_trail"):
                specs.append(
                    StrategySpec(
                        f"ORBNY_{rs}_{re}_{ex}",
                        "ORB_NY",
                        True,
                        "M15",
                        horizon,
                        {
                            "range_start_h": rs,
                            "range_end_h": re,
                            "entry_end_h": 17,
                            "flat_h": 20,
                            "exit_mode": ex,
                        },
                    )
                )
        for ex in ("fixed_2.5R", "time_stop", "atr_trail"):
            specs.append(
                StrategySpec(
                    f"ORBASIA_0_6_{ex}",
                    "ORB_ASIAN",
                    True,
                    "M15",
                    horizon,
                    {
                        "range_start_h": 0,
                        "range_end_h": 6,
                        "entry_end_h": 11,
                        "flat_h": 17,
                        "exit_mode": ex,
                    },
                )
            )
        for trig in ("bb_squeeze", "nr7_breakout"):
            for ex in ("fixed_2.5R", "atr_trail"):
                specs.append(
                    StrategySpec(
                        f"VSQ_{trig}_{ex}",
                        "VOL_SQUEEZE",
                        True,
                        "M15",
                        horizon,
                        {"trigger": trig, "exit_mode": ex},
                    )
                )

    return specs

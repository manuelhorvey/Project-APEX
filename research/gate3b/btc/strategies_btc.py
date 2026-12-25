"""Gate 3B BTCUSD strategy library (independent implementations from pre-declared specs)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np

from apexbt import BarHistoryView, Signal, Strategy

SYM = "BTCUSD"
BPD = {"D1": 1, "H4": 6, "H1": 24, "M15": 96}


def atr(view: BarHistoryView, period: int = 14) -> float:
    n = len(view)
    if n < period + 1:
        return 0.0
    h = view.high[-(period + 1) :]
    lo = view.low[-(period + 1) :]
    c = view.close[-(period + 1) :]
    tr = np.maximum(
        h[1:] - lo[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(lo[1:] - c[:-1]))
    )
    return float(np.mean(tr))


def sma(arr: np.ndarray, n: int) -> float:
    return float(np.mean(arr[-n:]))


class Base(Strategy):
    """Common exit handling.

    exit_mode: 'native' (family exit), 'target' (ATR stop + 2.5R target), 'trail' (strategy-side
    trailing exit: flat when close retraces trail_k*ATR from best close since entry),
    'time' (flat after time_bars bars in position), 'channel' (flat on close crossing the
    opposite exit_ch-bar channel).
    The position model is the strategy's own intended position (it cannot see broker skips).
    """

    family = "base"
    reopened = False

    def __init__(
        self,
        tf: str,
        stop_atr_mult: float = 2.0,
        mode: str = "long_short",
        exit_mode: str = "native",
        trail_k: float = 3.0,
        time_bars: int = 0,
        exit_ch: int = 10,
    ) -> None:
        self.tf = tf
        self.bpd = BPD[tf]
        self.stop_atr_mult = float(stop_atr_mult)
        self.mode = mode
        self.exit_mode = exit_mode
        self.trail_k = float(trail_k)
        self.time_bars = int(time_bars)
        self.exit_ch = int(exit_ch)
        self._pos = 0
        self._held = 0
        self._best = 0.0
        self._blocked = (
            0  # direction blocked after an exit until the entry condition resets
        )

    def params(self) -> dict[str, Any]:
        return {
            "tf": self.tf,
            "stop_atr_mult": self.stop_atr_mult,
            "mode": self.mode,
            "exit_mode": self.exit_mode,
            "trail_k": self.trail_k,
            "time_bars": self.time_bars,
            "exit_ch": self.exit_ch,
        }

    # returns desired direction from entry logic (+1/-1/0) and whether native exit fires
    def desired(self, ts: datetime, v: BarHistoryView) -> int:
        raise NotImplementedError

    def min_hist(self) -> int:
        return 20

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        v = history.get(SYM)
        if v is None or len(v) < max(self.min_hist(), 16):
            return []
        want = self.desired(ts, v)
        if self.mode == "long_only" and want < 0:
            want = 0
        c = float(v.close[-1])
        a = atr(v)
        # manage exit overlays on current intended position
        if self._pos != 0:
            self._held += 1
            self._best = max(self._best, c) if self._pos > 0 else min(self._best, c)
            forced = False
            if self.exit_mode == "trail" and a > 0:
                if (self._pos > 0 and c < self._best - self.trail_k * a) or (
                    self._pos < 0 and c > self._best + self.trail_k * a
                ):
                    forced = True
            elif self.exit_mode == "time" and self._held >= self.time_bars:
                forced = True
            elif self.exit_mode == "channel" and len(v) > self.exit_ch + 1:
                if self._pos > 0 and c < float(np.min(v.low[-self.exit_ch - 1 : -1])):
                    forced = True
                if self._pos < 0 and c > float(np.max(v.high[-self.exit_ch - 1 : -1])):
                    forced = True
            if forced:
                self._blocked = self._pos
                self._pos = 0
                return [
                    Signal(
                        symbol=SYM,
                        direction=0,
                        tag=f"{self.family}_exit_{self.exit_mode}",
                    )
                ]
        if self._blocked != 0:
            if want != self._blocked:
                self._blocked = 0
            else:
                want = 0
        if want == 0:
            self._pos = 0
            return [Signal(symbol=SYM, direction=0, tag=f"{self.family}_flat")]
        # new entry, reversal, or continued hold (re-emitted so a broker-stopped position can
        # re-enter while the entry condition persists, matching the T09 rule set)
        if want != self._pos:
            self._held = 0
            self._best = c
        self._pos = want
        stop = a * self.stop_atr_mult if a > 0 else None
        tgt = stop * 2.5 if (stop is not None and self.exit_mode == "target") else None
        return [
            Signal(
                symbol=SYM,
                direction=want,
                strength=1.0,
                stop_distance=stop,
                target_distance=tgt,
                tag=self.family,
            )
        ]


# ---------------------------------------------------------------- T09 replication
class T09Replica(Strategy):
    """Independent re-implementation of the T09 4-channel Donchian ensemble rule set.

    Emits a signal every bar (as the documented rule set does), so a position stopped out by the
    broker can be re-entered while the ensemble score stays directional.
    """

    name = "T09_DONCHIAN_REPLICA"
    family = "T09"
    reopened = False

    def __init__(
        self,
        tf: str,
        channels: tuple[int, ...],
        stop_atr_mult: float = 2.0,
        mode: str = "long_short",
        exit_mode: str = "native",
        trail_k: float = 3.0,
        time_bars: int = 0,
        exit_ch: int = 10,
        gate: str = "none",
    ) -> None:
        self.tf = tf
        self.bpd = BPD[tf]
        self.channels = tuple(int(x) for x in channels)
        self.stop_atr_mult = float(stop_atr_mult)
        self.mode = mode
        self.exit_mode = exit_mode
        self.trail_k = float(trail_k)
        self.time_bars = int(time_bars)
        self.exit_ch = int(exit_ch)
        self.gate = gate  # none | sma_trend | vol_expansion  (combinations C1/C2)
        self.state = {L: 0 for L in self.channels}
        self._pos = 0
        self._held = 0
        self._best = 0.0
        self._blocked = 0

    def params(self) -> dict[str, Any]:
        return {
            "tf": self.tf,
            "channels": list(self.channels),
            "stop_atr_mult": self.stop_atr_mult,
            "mode": self.mode,
            "exit_mode": self.exit_mode,
            "trail_k": self.trail_k,
            "time_bars": self.time_bars,
            "gate": self.gate,
        }

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        v = history.get(SYM)
        if v is None:
            return []
        n = len(v)
        need = max(
            max(self.channels) + 2,
            102 * (1 if self.gate != "vol_expansion" else self.bpd) + 2,
            100 * self.bpd + 2 if self.gate == "sma_trend" else 0,
        )
        if n < need:
            return []
        hi, lo = v.high, v.low
        c = float(v.close[-1])
        for L in self.channels:
            hh = float(np.max(hi[-L - 1 : -1]))
            ll = float(np.min(lo[-L - 1 : -1]))
            mid = 0.5 * (hh + ll)
            s = self.state[L]
            if c > hh:
                s = 1
            elif c < ll:
                s = -1 if self.mode == "long_short" else 0
            elif s == 1 and c < mid:
                s = 0
            elif s == -1 and c > mid:
                s = 0
            self.state[L] = s
        score = sum(self.state.values()) / len(self.channels)
        if abs(score) < 0.25:
            d = 0
        else:
            d = 1 if score > 0 else -1
        if self.gate == "sma_trend" and d != 0:
            m = sma(v.close, 100 * self.bpd)
            if (d > 0 and c <= m) or (d < 0 and c >= m):
                d = 0
        if self.gate == "vol_expansion" and d != 0:
            a_s = atr(v, 14)
            a_l = atr(v, 100)
            if a_l <= 0 or a_s / a_l < 1.0:
                d = 0
        a = atr(v)
        # exit overlays
        if self.exit_mode != "native" and self._pos != 0:
            self._held += 1
            self._best = max(self._best, c) if self._pos > 0 else min(self._best, c)
            forced = False
            if self.exit_mode == "trail" and a > 0:
                forced = (self._pos > 0 and c < self._best - self.trail_k * a) or (
                    self._pos < 0 and c > self._best + self.trail_k * a
                )
            elif self.exit_mode == "time":
                forced = self._held >= self.time_bars
            if forced and d == self._pos:
                self._blocked = self._pos
            if forced:
                d = 0
        if self._blocked != 0:
            if d != self._blocked:
                self._blocked = 0
            elif d == self._blocked:
                d = 0
        if d != self._pos:
            self._held = 0
            self._best = c
        self._pos = d
        if d == 0:
            return [Signal(symbol=SYM, direction=0, tag="t09_flat")]
        stop = a * self.stop_atr_mult if a > 0 else None
        tgt = stop * 2.5 if (stop is not None and self.exit_mode == "target") else None
        strength = min(1.0, max(0.25, abs(score)))
        return [
            Signal(
                symbol=SYM,
                direction=d,
                strength=strength,
                stop_distance=stop,
                target_distance=tgt,
                tag="t09",
            )
        ]


# ---------------------------------------------------------------- trend baselines
class TSMOM(Base):
    name = "T01_TSMOM"
    family = "T01"

    def __init__(
        self, tf: str, lookback_bars: int, rebalance_every_bars: int, **kw: Any
    ) -> None:
        super().__init__(tf, **kw)
        self.lookback_bars = lookback_bars
        self.reb = rebalance_every_bars
        self._cnt = 0
        self._dir = 0

    def params(self) -> dict[str, Any]:
        return {
            **super().params(),
            "lookback_bars": self.lookback_bars,
            "rebalance_every_bars": self.reb,
        }

    def min_hist(self) -> int:
        return self.lookback_bars + 2

    def desired(self, ts: datetime, v: BarHistoryView) -> int:
        c = v.close
        if self._cnt % self.reb == 0:
            r = c[-1] / c[-1 - self.lookback_bars] - 1
            self._dir = 0 if r == 0 else (1 if r > 0 else -1)
        self._cnt += 1
        return self._dir


class TrendBlend(Base):
    name = "T02_TREND_BLEND"
    family = "T02"

    def __init__(self, tf: str, **kw: Any) -> None:
        super().__init__(tf, **kw)
        self.lbs = tuple(x * self.bpd for x in (21, 63, 252))
        self._cnt = 0
        self._dir = 0

    def params(self) -> dict[str, Any]:
        return {**super().params(), "lookbacks": list(self.lbs)}

    def min_hist(self) -> int:
        return max(self.lbs) + 2

    def desired(self, ts: datetime, v: BarHistoryView) -> int:
        c = v.close
        if self._cnt % self.bpd == 0:
            s = sum(np.sign(c[-1] / c[-1 - L] - 1) for L in self.lbs) / 3.0
            self._dir = 0 if abs(s) < 0.34 else (1 if s > 0 else -1)
        self._cnt += 1
        return self._dir


# ---------------------------------------------------------------- REOPENED families
class MACross(Base):
    name = "MA_CROSS"
    family = "MA_CROSS"
    reopened = True

    def __init__(self, tf: str, fast_d: int, slow_d: int, **kw: Any) -> None:
        super().__init__(tf, **kw)
        self.fast = fast_d * self.bpd
        self.slow = slow_d * self.bpd

    def params(self) -> dict[str, Any]:
        return {**super().params(), "fast": self.fast, "slow": self.slow}

    def min_hist(self) -> int:
        return self.slow + 2

    def desired(self, ts: datetime, v: BarHistoryView) -> int:
        f = sma(v.close, self.fast)
        s = sma(v.close, self.slow)
        return 1 if f > s else (-1 if f < s else 0)


class ROCTrend(Base):
    name = "ROC_TREND"
    family = "ROC_TREND"
    reopened = True

    def __init__(self, tf: str, roc_d: int, trend_d: int = 100, **kw: Any) -> None:
        super().__init__(tf, **kw)
        self.roc = roc_d * self.bpd
        self.trend = trend_d * self.bpd

    def params(self) -> dict[str, Any]:
        return {**super().params(), "roc": self.roc, "trend": self.trend}

    def min_hist(self) -> int:
        return max(self.roc, self.trend) + 2

    def desired(self, ts: datetime, v: BarHistoryView) -> int:
        c = v.close
        r = c[-1] / c[-1 - self.roc] - 1
        m = sma(c, self.trend)
        if r > 0 and c[-1] > m:
            return 1
        if r < 0 and c[-1] < m:
            return -1
        return 0


class VolExpansionBreakout(Base):
    name = "VOL_EXPANSION_BO"
    family = "VOL_EXP"
    reopened = True

    def __init__(self, tf: str, k: float, n_d: int = 20, **kw: Any) -> None:
        super().__init__(tf, **kw)
        self.k = float(k)
        self.N = n_d * self.bpd
        self._dir = 0

    def params(self) -> dict[str, Any]:
        return {**super().params(), "k": self.k, "N": self.N}

    def min_hist(self) -> int:
        return max(self.N, 102) + 2

    def desired(self, ts: datetime, v: BarHistoryView) -> int:
        c = float(v.close[-1])
        half = max(2, self.N // 2)
        # native channel exit
        if self._dir > 0 and c < float(np.min(v.low[-half - 1 : -1])):
            self._dir = 0
        elif self._dir < 0 and c > float(np.max(v.high[-half - 1 : -1])):
            self._dir = 0
        hh = float(np.max(v.high[-self.N - 1 : -1]))
        ll = float(np.min(v.low[-self.N - 1 : -1]))
        a_l = atr(v, 100)
        exp = a_l > 0 and atr(v, 14) / a_l >= self.k
        if exp and c > hh:
            self._dir = 1
        elif exp and c < ll:
            self._dir = -1
        return self._dir


class Weekend(Base):
    """Hold over the weekend: long (or short) from Saturday 00:00 UTC open to Monday 00:00 UTC."""

    name = "WEEKEND"
    family = "WEEKEND"
    reopened = True

    def __init__(self, tf: str, weekend_dir: int = 1, **kw: Any) -> None:
        super().__init__(tf, **kw)
        self.weekend_dir = weekend_dir

    def params(self) -> dict[str, Any]:
        return {**super().params(), "weekend_dir": self.weekend_dir}

    def desired(self, ts: datetime, v: BarHistoryView) -> int:
        # ts is bar OPEN time; the signal executes at next bar open. We want the position open
        # from Saturday 00:00, so signal on the bar that closes at Saturday 00:00 (Friday last bar).
        bar_minutes = {"D1": 1440, "H4": 240, "H1": 60, "M15": 15}[self.tf]
        close_t = ts.timestamp() + bar_minutes * 60
        ct = datetime.utcfromtimestamp(close_t)
        wd = ct.weekday()  # of the next bar open
        if wd in (5, 6):
            return self.weekend_dir
        return 0


class SessionBreakout(Base):
    """Asian range 00:00-07:00 UTC; breakout entries 07:00-16:00 UTC; flat from 21:00 UTC."""

    name = "SESSION_BO"
    family = "SESSION_BO"
    reopened = True

    def __init__(self, tf: str, **kw: Any) -> None:
        super().__init__(tf, **kw)
        self._day = None
        self._hi = -np.inf
        self._lo = np.inf
        self._dir = 0

    def desired(self, ts: datetime, v: BarHistoryView) -> int:
        bar_minutes = {"H1": 60, "M15": 15}[self.tf]
        close_t = datetime.utcfromtimestamp(ts.timestamp() + bar_minutes * 60)
        # close_t is the next bar open; decisions are about the position held from next open.
        day = close_t.date()
        if day != self._day:
            self._day = day
            self._hi, self._lo = -np.inf, np.inf
            self._dir = 0
        h = close_t.hour + close_t.minute / 60.0
        c = float(v.close[-1])
        if h <= 7.0:
            self._hi = max(self._hi, float(v.high[-1]))
            self._lo = min(self._lo, float(v.low[-1]))
            return 0
        if h >= 21.0 or h < 0.0:
            self._dir = 0
            return 0
        if self._dir == 0 and 7.0 < h <= 16.0 and np.isfinite(self._hi):
            if c > self._hi:
                self._dir = 1
            elif c < self._lo:
                self._dir = -1
        return self._dir


class ZReversion(Base):
    name = "R09_ZSCORE"
    family = "R09"

    def __init__(
        self, tf: str, z_entry: float, n_d: int = 20, boll: bool = False, **kw: Any
    ) -> None:
        super().__init__(tf, **kw)
        self.z_entry = float(z_entry)
        self.N = n_d * self.bpd
        self.boll = boll
        if boll:
            self.name = "BOLLINGER_REV"
            self.family = "BOLL"
        self._dir = 0

    def params(self) -> dict[str, Any]:
        return {
            **super().params(),
            "z_entry": self.z_entry,
            "N": self.N,
            "boll": self.boll,
        }

    def min_hist(self) -> int:
        return self.N + 2

    def desired(self, ts: datetime, v: BarHistoryView) -> int:
        c = v.close[-self.N :]
        m = float(np.mean(c))
        sd = float(np.std(c, ddof=1))
        if sd <= 0:
            return 0
        z = (float(c[-1]) - m) / sd
        if self._dir > 0 and z >= 0:
            self._dir = 0
        elif self._dir < 0 and z <= 0:
            self._dir = 0
        if z <= -self.z_entry:
            self._dir = 1
        elif z >= self.z_entry:
            self._dir = -1
        return self._dir


class VoteCombo(Base):
    """C3: majority vote (>=2 of 3 agree) of T09 replica direction, MA cross, ROC-trend."""

    name = "COMBO_VOTE"
    family = "COMBO_VOTE"

    def __init__(self, tf: str, channels: tuple[int, ...], **kw: Any) -> None:
        super().__init__(tf, **kw)
        self.channels = tuple(channels)
        self.t09 = T09Replica(tf, channels, mode=self.mode)
        self.ma = MACross(tf, 20, 100)
        self.roc = ROCTrend(tf, 20)

    def params(self) -> dict[str, Any]:
        return {**super().params(), "channels": list(self.channels)}

    def min_hist(self) -> int:
        return max(max(self.channels) + 2, 101 * self.bpd)

    def desired(self, ts: datetime, v: BarHistoryView) -> int:
        h = {SYM: v}
        s = self.t09.generate_signals(ts, h)
        d0 = s[0].direction if s else 0
        d1 = self.ma.desired(ts, v)
        d2 = self.roc.desired(ts, v)
        tot = d0 + d1 + d2
        longs = sum(1 for d in (d0, d1, d2) if d > 0)
        shorts = sum(1 for d in (d0, d1, d2) if d < 0)
        if longs >= 2:
            return 1
        if shorts >= 2:
            return -1
        return 0

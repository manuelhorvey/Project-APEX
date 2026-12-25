"""Strictly causal strategy library for Project APEX Gate 3B Metals (XAUUSD, XAGUSD).

Covers:
  Gate 3 candidates (holdout: PARTIALLY CONTAMINATED):
    - T01: Single-lookback TSMOM
    - T02: Multi-horizon Trend Ensemble
    - T09: Donchian Breakout / Multi-Channel Ensemble
    - R09: Z-score / Bollinger Mean Reversion
  Reopened hypotheses [REOPENED] (holdout: CLEAN):
    - SB01: Session Breakout (London open / NY open, intraday H1 & M15)
    - VS01: Volatility Squeeze / NR7 / ATR-Expansion Breakout
    - MA01: Moving-Average Crossover (EMA fast/slow)
    - MT01: Momentum (ROC) with Trend Filter
  Cross-metal filter [REOPENED / FILTER] (holdout: CLEAN):
    - GSRFilteredStrategy: strictly causal single-leg filter using aligned XAUUSD & XAGUSD
      closes (modes: 'gsr_confirm' and 'metal_agree'). Never trades two legs.

All strategies compute indicators exclusively from view.close/high/low/open[:n] up to bar t
(signals execute at bar t+1 open inside BacktestEngine).
"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

import numpy as np

from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Signal


def calc_atr14(view: BarHistoryView, period: int = 14) -> float:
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


def calc_ema_last(arr: np.ndarray, period: int) -> float:
    """Causal EMA value at the last element of arr (bounded tail for speed)."""
    n = len(arr)
    if n == 0:
        return 0.0
    tail_len = min(n, max(period * 5, 50))
    x = arr[-tail_len:]
    alpha = 2.0 / (period + 1.0)
    ema = float(x[0])
    for v in x[1:]:
        ema = alpha * float(v) + (1.0 - alpha) * ema
    return ema


class WarmupGatedStrategy(Strategy):
    """Wraps a strategy so no signals are emitted before active_from_ts."""

    def __init__(
        self,
        inner: Strategy,
        active_from_ts: datetime,
        call_during_warmup: bool = False,
    ) -> None:
        self.inner = inner
        self.active_from_ts = active_from_ts
        self.call_during_warmup = call_during_warmup

    @property
    def name(self) -> str:
        return self.inner.name

    def params(self) -> dict[str, Any]:
        return self.inner.params()

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        if ts < self.active_from_ts:
            if self.call_during_warmup:
                _ = self.inner.generate_signals(ts, history)
            return []
        return self.inner.generate_signals(ts, history)


class ExitManagedStrategy(Strategy):
    """Base class implementing the 4 pre-declared causal exit modes cleanly.

    Exit modes:
      - 'fixed_25r': stop = stop_atr_mult * ATR14, target = 2.5 * stop.
      - 'atr_trail': initial stop = stop_atr_mult * ATR14, causal trailing close exit.
      - 'channel': initial stop = stop_atr_mult * ATR14, strategy supplies channel exit flag.
      - 'time_stop': initial stop = stop_atr_mult * ATR14, exit after max_hold_bars (or mean exit).

    Tracks an internal causal shadow position state (including intrabar stop/target sync) so
    we only emit transitions (entry or flat exit) and never spam duplicate same-side orders.
    """

    def __init__(
        self,
        target_symbol: str,
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 1.5,
        target_rr: float = 2.5,
        max_hold_bars: int = 20,
        eod_exit_hour_utc: int | None = None,
    ) -> None:
        self.target_symbol = target_symbol
        self.exit_mode = exit_mode
        self.stop_atr_mult = stop_atr_mult
        self.target_rr = target_rr
        self.max_hold_bars = max_hold_bars
        self.eod_exit_hour_utc = eod_exit_hour_utc

        # Internal causal shadow state for clean signal transitions
        self._pos_dir: int = 0
        self._entry_bar_idx: int = -1
        self._peak_close: float = 0.0
        self._trough_close: float = 0.0
        self._shadow_stop: float = 0.0
        self._shadow_target: float | None = None

    def _sync_shadow_stop_target(self, view: BarHistoryView) -> None:
        """If shadow position would have been stopped/targeted on current bar, clear shadow."""
        if self._pos_dir == 0:
            return
        hi = float(view.high[-1])
        lo = float(view.low[-1])
        if self._pos_dir > 0:
            if lo <= self._shadow_stop:
                self._pos_dir = 0
            elif self._shadow_target is not None and hi >= self._shadow_target:
                self._pos_dir = 0
        else:
            if hi >= self._shadow_stop:
                self._pos_dir = 0
            elif self._shadow_target is not None and lo <= self._shadow_target:
                self._pos_dir = 0

    def _compute_raw_signal(
        self, ts: datetime, view: BarHistoryView, history: dict[str, BarHistoryView]
    ) -> tuple[int, bool]:
        """Return (desired_direction in {-1, 0, 1}, force_exit_flag)."""
        raise NotImplementedError

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        view = history.get(self.target_symbol)
        if view is None or len(view) < 20:
            return []

        bar_idx = len(view) - 1
        close = float(view.close[-1])
        atr = calc_atr14(view, 14)
        if atr <= 0.0 or not np.isfinite(atr):
            return []

        # Sync shadow state for intrabar stop/target hits on bar t
        if self._pos_dir != 0 and bar_idx > self._entry_bar_idx:
            self._sync_shadow_stop_target(view)

        raw_dir, force_exit = self._compute_raw_signal(ts, view, history)

        # Check EOD flat rule (for intraday session breakouts)
        if (
            self._pos_dir != 0
            and self.eod_exit_hour_utc is not None
            and ts.hour >= self.eod_exit_hour_utc
        ):
            self._pos_dir = 0
            return [Signal(symbol=self.target_symbol, direction=0, tag="eod_flat")]

        # Manage exits if currently in shadow position
        if self._pos_dir != 0:
            bars_held = bar_idx - self._entry_bar_idx
            exit_now = False
            exit_tag = ""

            if force_exit:
                exit_now = True
                exit_tag = "channel_or_rule_exit"
            elif self.exit_mode == "atr_trail":
                if self._pos_dir > 0:
                    self._peak_close = max(self._peak_close, close)
                    if close < self._peak_close - self.stop_atr_mult * atr:
                        exit_now = True
                        exit_tag = "atr_trail_exit"
                else:
                    self._trough_close = min(self._trough_close, close)
                    if close > self._trough_close + self.stop_atr_mult * atr:
                        exit_now = True
                        exit_tag = "atr_trail_exit"
            elif self.exit_mode == "time_stop":
                if bars_held >= self.max_hold_bars:
                    exit_now = True
                    exit_tag = "time_stop_exit"

            # Opposite signal reverses
            if raw_dir != 0 and raw_dir == -self._pos_dir:
                stop_dist = self.stop_atr_mult * atr
                target_dist = (
                    (self.target_rr * stop_dist)
                    if self.exit_mode == "fixed_25r"
                    else None
                )
                self._pos_dir = raw_dir
                self._entry_bar_idx = bar_idx
                self._peak_close = close
                self._trough_close = close
                self._shadow_stop = (
                    close - stop_dist if raw_dir > 0 else close + stop_dist
                )
                self._shadow_target = (
                    (close + target_dist if raw_dir > 0 else close - target_dist)
                    if target_dist is not None
                    else None
                )
                return [
                    Signal(
                        symbol=self.target_symbol,
                        direction=raw_dir,
                        stop_distance=stop_dist,
                        target_distance=target_dist,
                        tag=f"{self.name}_rev",
                    )
                ]

            if exit_now:
                self._pos_dir = 0
                return [Signal(symbol=self.target_symbol, direction=0, tag=exit_tag)]

            return []

        # Currently flat: open if raw_dir != 0 (and not past EOD cutoff)
        if raw_dir != 0:
            if self.eod_exit_hour_utc is not None and ts.hour >= self.eod_exit_hour_utc:
                return []
            stop_dist = self.stop_atr_mult * atr
            target_dist = (
                (self.target_rr * stop_dist) if self.exit_mode == "fixed_25r" else None
            )
            self._pos_dir = raw_dir
            self._entry_bar_idx = bar_idx
            self._peak_close = close
            self._trough_close = close
            self._shadow_stop = close - stop_dist if raw_dir > 0 else close + stop_dist
            self._shadow_target = (
                (close + target_dist if raw_dir > 0 else close - target_dist)
                if target_dist is not None
                else None
            )
            return [
                Signal(
                    symbol=self.target_symbol,
                    direction=raw_dir,
                    stop_distance=stop_dist,
                    target_distance=target_dist,
                    tag=self.name,
                )
            ]
        return []


# ---------------------------------------------------------------------------
# A. Gate 3 Candidate Families (Holdout: PARTIALLY CONTAMINATED)
# ---------------------------------------------------------------------------


class T01MetalsTSMOM(ExitManagedStrategy):
    def __init__(
        self,
        target_symbol: str,
        lookback: int = 60,
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 2.0,
    ) -> None:
        super().__init__(
            target_symbol, exit_mode=exit_mode, stop_atr_mult=stop_atr_mult
        )
        self.lookback = lookback

    @property
    def name(self) -> str:
        return "T01_TSMOM"

    def params(self) -> dict[str, Any]:
        return {
            "lookback": self.lookback,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def _compute_raw_signal(
        self, ts: datetime, view: BarHistoryView, history: dict[str, BarHistoryView]
    ) -> tuple[int, bool]:
        if len(view) <= self.lookback:
            return 0, False
        ret = float(view.close[-1] / view.close[-1 - self.lookback] - 1.0)
        d = 1 if ret > 0 else (-1 if ret < 0 else 0)
        return d, False


class T02MetalsMultiHorizon(ExitManagedStrategy):
    def __init__(
        self,
        target_symbol: str,
        lookbacks: tuple[int, int, int] = (20, 60, 252),
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 2.0,
    ) -> None:
        super().__init__(
            target_symbol, exit_mode=exit_mode, stop_atr_mult=stop_atr_mult
        )
        self.lookbacks = lookbacks

    @property
    def name(self) -> str:
        return "T02_MULTI_TREND"

    def params(self) -> dict[str, Any]:
        return {
            "lookbacks": list(self.lookbacks),
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def _compute_raw_signal(
        self, ts: datetime, view: BarHistoryView, history: dict[str, BarHistoryView]
    ) -> tuple[int, bool]:
        max_lb = max(self.lookbacks)
        if len(view) <= max_lb:
            return 0, False
        c = view.close
        score = 0
        for lb in self.lookbacks:
            r = float(c[-1] / c[-1 - lb] - 1.0)
            score += 1 if r > 0 else (-1 if r < 0 else 0)
        if score >= 2:
            return 1, False
        if score <= -2:
            return -1, False
        return 0, False


class T09MetalsDonchian(ExitManagedStrategy):
    """Single-channel or 3-channel Donchian breakout."""

    def __init__(
        self,
        target_symbol: str,
        channels: tuple[tuple[int, int], ...] = ((20, 10),),
        exit_mode: str = "channel",
        stop_atr_mult: float = 2.0,
    ) -> None:
        super().__init__(
            target_symbol, exit_mode=exit_mode, stop_atr_mult=stop_atr_mult
        )
        self.channels = channels
        self._sub_state = [0] * len(channels)

    @property
    def name(self) -> str:
        return "T09_DONCHIAN"

    def params(self) -> dict[str, Any]:
        return {
            "channels": [list(ch) for ch in self.channels],
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def _compute_raw_signal(
        self, ts: datetime, view: BarHistoryView, history: dict[str, BarHistoryView]
    ) -> tuple[int, bool]:
        max_en = max(en for en, _ in self.channels)
        if len(view) <= max_en + 1:
            return 0, False
        c = float(view.close[-1])
        hi = view.high
        lo = view.low

        votes = 0
        for i, (en, ex) in enumerate(self.channels):
            upper = float(np.max(hi[-en - 1 : -1]))
            lower = float(np.min(lo[-en - 1 : -1]))
            ex_lo = float(np.min(lo[-ex - 1 : -1]))
            ex_hi = float(np.max(hi[-ex - 1 : -1]))
            st = self._sub_state[i]
            if c > upper:
                st = 1
            elif c < lower:
                st = -1
            elif st == 1 and c < ex_lo:
                st = 0
            elif st == -1 and c > ex_hi:
                st = 0
            self._sub_state[i] = st
            votes += st

        k = len(self.channels)
        thresh = 1 if k == 1 else 2
        if votes >= thresh:
            return 1, False
        if votes <= -thresh:
            return -1, False
        # Channel exit when consensus drops to 0
        force_exit = (
            (self.exit_mode == "channel") and (self._pos_dir != 0) and (votes == 0)
        )
        return 0, force_exit


class R09MetalsReversion(ExitManagedStrategy):
    """Z-score / Bollinger band mean reversion."""

    def __init__(
        self,
        target_symbol: str,
        lookback: int = 20,
        z_entry: float = 2.0,
        exit_mode: str = "fixed_25r",
        stop_atr_mult: float = 1.5,
        max_hold_bars: int = 15,
    ) -> None:
        super().__init__(
            target_symbol,
            exit_mode=exit_mode,
            stop_atr_mult=stop_atr_mult,
            max_hold_bars=max_hold_bars,
        )
        self.lookback = lookback
        self.z_entry = z_entry

    @property
    def name(self) -> str:
        return "R09_REVERSION"

    def params(self) -> dict[str, Any]:
        return {
            "lookback": self.lookback,
            "z_entry": self.z_entry,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def _compute_raw_signal(
        self, ts: datetime, view: BarHistoryView, history: dict[str, BarHistoryView]
    ) -> tuple[int, bool]:
        if len(view) < self.lookback + 2:
            return 0, False
        w = view.close[-self.lookback :]
        mu = float(np.mean(w))
        sd = float(np.std(w, ddof=1))
        if sd <= 1e-12:
            return 0, False
        z = (float(w[-1]) - mu) / sd

        # Mean-reversion exit when exit_mode == 'time_stop' (revert to mean z=0)
        if self.exit_mode == "time_stop" and self._pos_dir != 0:
            if (self._pos_dir > 0 and z >= 0.0) or (self._pos_dir < 0 and z <= 0.0):
                return 0, True

        if z <= -self.z_entry:
            return 1, False
        if z >= self.z_entry:
            return -1, False
        return 0, False


# ---------------------------------------------------------------------------
# B. Reopened Hypotheses [REOPENED] (Holdout: CLEAN)
# ---------------------------------------------------------------------------


class SB01SessionBreakout(ExitManagedStrategy):
    """[REOPENED] Intraday London / NY session range breakout (H1 & M15 only)."""

    def __init__(
        self,
        target_symbol: str,
        session: str = "london_open",
        exit_mode: str = "fixed_25r",
        stop_atr_mult: float = 1.0,
    ) -> None:
        super().__init__(
            target_symbol,
            exit_mode=exit_mode,
            stop_atr_mult=stop_atr_mult,
            eod_exit_hour_utc=21,
        )
        self.session = session
        self._cur_day: str = ""
        self._range_hi: float = -np.inf
        self._range_lo: float = np.inf
        self._range_bars: int = 0
        self._traded_today: bool = False

    @property
    def name(self) -> str:
        return "SB01_SESSION_BO"

    def params(self) -> dict[str, Any]:
        return {
            "session": self.session,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def _compute_raw_signal(
        self, ts: datetime, view: BarHistoryView, history: dict[str, BarHistoryView]
    ) -> tuple[int, bool]:
        day_key = ts.strftime("%Y-%m-%d")
        if day_key != self._cur_day:
            self._cur_day = day_key
            self._range_hi = -np.inf
            self._range_lo = np.inf
            self._range_bars = 0
            self._traded_today = False

        hr = ts.hour
        hi = float(view.high[-1])
        lo = float(view.low[-1])
        cl = float(view.close[-1])

        if self.session == "london_open":
            range_start, range_end, trade_end = 0, 7, 15
        else:  # ny_open
            range_start, range_end, trade_end = 7, 12, 19

        if range_start <= hr < range_end:
            self._range_hi = max(self._range_hi, hi)
            self._range_lo = min(self._range_lo, lo)
            self._range_bars += 1
            return 0, False

        if (
            range_end <= hr < trade_end
            and self._range_bars >= 2
            and not self._traded_today
        ):
            if cl > self._range_hi:
                self._traded_today = True
                return 1, False
            if cl < self._range_lo:
                self._traded_today = True
                return -1, False
        return 0, False


class VS01VolSqueezeBreakout(ExitManagedStrategy):
    """[REOPENED] Volatility squeeze / NR7 / ATR-expansion breakout."""

    def __init__(
        self,
        target_symbol: str,
        squeeze_mode: str = "bb_squeeze",
        breakout_len: int = 10,
        exit_mode: str = "fixed_25r",
        stop_atr_mult: float = 1.5,
        max_hold_bars: int = 15,
    ) -> None:
        super().__init__(
            target_symbol,
            exit_mode=exit_mode,
            stop_atr_mult=stop_atr_mult,
            max_hold_bars=max_hold_bars,
        )
        self.squeeze_mode = squeeze_mode
        self.breakout_len = breakout_len
        self._bw_hist: list[float] = []
        self._last_bw_len: int = 0

    @property
    def name(self) -> str:
        return "VS01_VOL_SQUEEZE"

    def params(self) -> dict[str, Any]:
        return {
            "squeeze_mode": self.squeeze_mode,
            "breakout_len": self.breakout_len,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def _compute_raw_signal(
        self, ts: datetime, view: BarHistoryView, history: dict[str, BarHistoryView]
    ) -> tuple[int, bool]:
        n = len(view)
        if n < 125:
            return 0, False
        c = view.close
        h = view.high
        lo = view.low

        cur_c = float(c[-1])
        prev_hi = float(np.max(h[-self.breakout_len - 1 : -1]))
        prev_lo = float(np.min(lo[-self.breakout_len - 1 : -1]))
        if not (cur_c > prev_hi or cur_c < prev_lo):
            return 0, False

        if self.squeeze_mode == "bb_squeeze":
            # O(1) causal rolling BB bandwidth history
            cur_m = float(np.mean(c[-20:]))
            cur_bw = float(np.std(c[-20:])) / max(1e-9, cur_m)
            if n > self._last_bw_len:
                self._bw_hist.append(cur_bw)
                if len(self._bw_hist) > 105:
                    self._bw_hist = self._bw_hist[-105:]
                self._last_bw_len = n
            if len(self._bw_hist) < 30:
                return 0, False
            prev_bw = self._bw_hist[-2]
            q25 = float(np.percentile(self._bw_hist[:-1], 25))
            atr14 = calc_atr14(view, 14)
            bar_rng = float(h[-1] - lo[-1])
            squeezed = (prev_bw <= q25) and (bar_rng >= 1.0 * atr14)
        else:  # nr7_atr
            rngs = h[-9:-1] - lo[-9:-1]
            # Either bar t-1 or t-2 was narrowest of 7 bars
            nr7_1 = float(rngs[-1]) <= float(np.min(rngs[-7:])) + 1e-12
            nr7_2 = float(rngs[-2]) <= float(np.min(rngs[-8:-1])) + 1e-12
            atr5 = calc_atr14(view, 5)
            atr20 = calc_atr14(view, 20)
            squeezed = (nr7_1 or nr7_2) and (atr5 > atr20)

        if not squeezed:
            return 0, False
        return (1 if cur_c > prev_hi else -1), False


class MA01EMACrossover(ExitManagedStrategy):
    """[REOPENED] Moving-average crossover (fast EMA vs slow EMA)."""

    def __init__(
        self,
        target_symbol: str,
        fast_len: int = 20,
        slow_len: int = 100,
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 2.0,
    ) -> None:
        super().__init__(
            target_symbol, exit_mode=exit_mode, stop_atr_mult=stop_atr_mult
        )
        self.fast_len = fast_len
        self.slow_len = slow_len

    @property
    def name(self) -> str:
        return "MA01_EMA_CROSS"

    def params(self) -> dict[str, Any]:
        return {
            "fast_len": self.fast_len,
            "slow_len": self.slow_len,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def _compute_raw_signal(
        self, ts: datetime, view: BarHistoryView, history: dict[str, BarHistoryView]
    ) -> tuple[int, bool]:
        if len(view) < self.slow_len + 5:
            return 0, False
        f = calc_ema_last(view.close, self.fast_len)
        s = calc_ema_last(view.close, self.slow_len)
        if f > s:
            return 1, False
        if f < s:
            return -1, False
        return 0, False


class MT01ROCTrend(ExitManagedStrategy):
    """[REOPENED] Momentum (ROC) with slow EMA trend filter."""

    def __init__(
        self,
        target_symbol: str,
        roc_len: int = 10,
        trend_len: int = 100,
        exit_mode: str = "fixed_25r",
        stop_atr_mult: float = 1.5,
        max_hold_bars: int = 20,
    ) -> None:
        super().__init__(
            target_symbol,
            exit_mode=exit_mode,
            stop_atr_mult=stop_atr_mult,
            max_hold_bars=max_hold_bars,
        )
        self.roc_len = roc_len
        self.trend_len = trend_len

    @property
    def name(self) -> str:
        return "MT01_ROC_TREND"

    def params(self) -> dict[str, Any]:
        return {
            "roc_len": self.roc_len,
            "trend_len": self.trend_len,
            "exit_mode": self.exit_mode,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def _compute_raw_signal(
        self, ts: datetime, view: BarHistoryView, history: dict[str, BarHistoryView]
    ) -> tuple[int, bool]:
        if len(view) < self.trend_len + 5:
            return 0, False
        c = view.close
        roc = float(c[-1] / c[-1 - self.roc_len] - 1.0)
        trend_ema = calc_ema_last(c, self.trend_len)
        cur_c = float(c[-1])
        if cur_c > trend_ema and roc > 0.0:
            return 1, False
        if cur_c < trend_ema and roc < 0.0:
            return -1, False
        return 0, False


# ---------------------------------------------------------------------------
# C. Causal Gold–Silver Cross-Metal Filter (Single-Leg Filter Only)
# ---------------------------------------------------------------------------


class GSRFilteredStrategy(Strategy):
    """Wraps any single-metal strategy with a strictly causal Gold–Silver filter.

    Modes:
      - 'gsr_confirm': GSR = XAUUSD / XAGUSD.
          * For XAUUSD: allow long iff GSR > EMA(GSR, 20), short iff GSR < EMA(GSR, 20).
          * For XAGUSD: allow long iff GSR < EMA(GSR, 20) (silver leading), short iff GSR > EMA(GSR, 20).
      - 'metal_agree': allow long iff BOTH XAUUSD > EMA50 and XAGUSD > EMA50; short iff both below.

    Only blocks NEW entries (direction != 0); never blocks exits (direction == 0).
    Never emits orders on the non-target metal.
    """

    def __init__(
        self,
        inner: Strategy,
        target_symbol: str,
        filter_mode: str = "gsr_confirm",
        ema_len: int = 20,
    ) -> None:
        self.inner = inner
        self.target_symbol = target_symbol
        self.filter_mode = filter_mode
        self.ema_len = ema_len
        self.blocked_entries = 0

    @property
    def name(self) -> str:
        return f"{self.inner.name}__GSR_{self.filter_mode}"

    def params(self) -> dict[str, Any]:
        p = dict(self.inner.params())
        p["gsr_filter"] = self.filter_mode
        p["gsr_ema_len"] = self.ema_len
        return p

    def _allow_direction(
        self, direction: int, history: dict[str, BarHistoryView]
    ) -> bool:
        xau = history.get("XAUUSD")
        xag = history.get("XAGUSD")
        if xau is None or xag is None:
            return False
        if len(xau) < max(self.ema_len, 50) + 2 or len(xag) < max(self.ema_len, 50) + 2:
            return False

        if self.filter_mode == "gsr_confirm":
            # Align last K bars (approximate tail alignment by length; both series share HistData grid)
            k = min(len(xau), len(xag), self.ema_len * 5)
            gsr = xau.close[-k:] / np.maximum(xag.close[-k:], 1e-9)
            gsr_ema = calc_ema_last(gsr, self.ema_len)
            gsr_now = float(gsr[-1])
            if self.target_symbol == "XAUUSD":
                return (gsr_now > gsr_ema) if direction > 0 else (gsr_now < gsr_ema)
            else:  # XAGUSD
                return (gsr_now < gsr_ema) if direction > 0 else (gsr_now > gsr_ema)
        else:  # metal_agree
            xau_ema = calc_ema_last(xau.close, 50)
            xag_ema = calc_ema_last(xag.close, 50)
            xau_up = float(xau.close[-1]) > xau_ema
            xag_up = float(xag.close[-1]) > xag_ema
            if direction > 0:
                return xau_up and xag_up
            else:
                return (not xau_up) and (not xag_up)

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        # FIXED (Gate 3B audit issue 1): the inner strategy mutates its own shadow position
        # and trailing state while generating signals. Snapshot that state first so that an
        # entry the filter blocks can be rolled back; otherwise the inner strategy believes it
        # holds a phantom position (suppressing later valid entries), and a blocked reversal
        # leaves the inner strategy out of sync with the position the engine still holds.
        snapshot = copy.deepcopy(self.inner.__dict__)
        sigs = self.inner.generate_signals(ts, history)
        out: list[Signal] = []
        blocked = False
        for s in sigs:
            if s.symbol != self.target_symbol:
                continue
            if s.direction == 0:
                out.append(s)
            elif self._allow_direction(s.direction, history):
                out.append(s)
            else:
                blocked = True
        if blocked and not out:
            # Nothing from this bar reaches the engine: restore the inner state exactly.
            self.inner.__dict__.clear()
            self.inner.__dict__.update(snapshot)
            self.blocked_entries += 1
        elif blocked:
            # Mixed bar (an allowed signal alongside a blocked one): fall back to restore too.
            self.inner.__dict__.clear()
            self.inner.__dict__.update(snapshot)
            self.blocked_entries += 1
            out = [s for s in out if s.direction == 0]
        return out

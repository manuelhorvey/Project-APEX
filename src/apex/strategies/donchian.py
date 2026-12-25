"""Donchian breakout strategies ported with exact parity from research/apexlive.

Includes:
- ``T09DonchianEnsembleStrategy`` (BTC D1/H4/H1 live reference ensemble)
- ``T09ReplicaStrategy`` (BTC_T09_H4_STOP3 portfolio slot replica)
- ``XauT09DonchianStrategy`` (XAUUSD H4 T09_20_10_atr_trail)
"""

from __future__ import annotations

import math
from pathlib import Path
from types import MappingProxyType

from apex.domain import Signal, Timeframe
from apex.governance import LifecycleStatus
from apex.strategies.indicators import atr, atr_short_window, sma_closes
from apex.strategies.interfaces import StrategyContext, StrategyMetadata
from apex.strategies.registry import compute_file_sha256

__all__ = [
    "T09DonchianEnsembleStrategy",
    "T09ReplicaStrategy",
    "XauT09DonchianStrategy",
]

_BPD: dict[Timeframe, int] = {
    Timeframe.D1: 1,
    Timeframe.H4: 6,
    Timeframe.H1: 24,
    Timeframe.M15: 96,
}


def _module_code_hash() -> str:
    return compute_file_sha256(Path(__file__).resolve())


class T09DonchianEnsembleStrategy:
    """T09 4-channel Donchian breakout ensemble (Gate 3 BTC Cent survivor).

    Exact causal port of ``apexlive.registry.T09BTCDonchianEnsembleStrategy``.
    """

    def __init__(
        self,
        *,
        strategy_id: str = "T09_BTC_D1_CENT",
        timeframe: Timeframe = Timeframe.D1,
        channels: tuple[int, ...] = (10, 20, 40, 80),
        stop_atr_mult: float = 2.0,
        mode: str = "long_short",
        symbol: str = "BTCUSD",
        status: LifecycleStatus = LifecycleStatus.SHADOW,
        version: str = "1.0.0",
        code_hash: str | None = None,
    ) -> None:
        if mode not in ("long_short", "long_only"):
            msg = "mode must be 'long_short' or 'long_only'"
            raise ValueError(msg)
        if not channels or any(c <= 0 for c in channels):
            msg = "channels must be a non-empty tuple of positive integers"
            raise ValueError(msg)
        if stop_atr_mult <= 0.0:
            msg = "stop_atr_mult must be positive"
            raise ValueError(msg)
        self._channels = tuple(int(c) for c in channels)
        self._max_ch = max(self._channels)
        self._stop_atr_mult = float(stop_atr_mult)
        self._mode = mode
        self._symbol = symbol
        self._ch_state: dict[int, int] = dict.fromkeys(self._channels, 0)
        self._metadata = StrategyMetadata(
            strategy_id=strategy_id,
            name="T09_BTC_DONCHIAN_ENSEMBLE",
            version=version,
            symbols=(symbol,),
            timeframe=timeframe,
            status=status,
            code_hash=code_hash or _module_code_hash(),
            parameters=MappingProxyType(
                {
                    "channels": list(self._channels),
                    "stop_atr_mult": self._stop_atr_mult,
                    "mode": self._mode,
                    "symbol": self._symbol,
                }
            ),
        )

    @property
    def metadata(self) -> StrategyMetadata:
        """Return immutable strategy metadata including pinned code hash."""
        return self._metadata

    def reset_state(self) -> None:
        """Reset internal causal channel state."""
        self._ch_state = dict.fromkeys(self._channels, 0)

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        """Evaluate closed bars causally and emit a ``Signal`` or ``None``."""
        if context.symbol != self._symbol:
            return None
        bars = context.bars
        n = len(bars)
        if n <= self._max_ch + 1 or n < 15:
            return None

        c_now = bars[-1].close
        ts = bars[-1].timestamp

        for length in self._channels:
            window = bars[-length - 1 : -1]
            hh = max(b.high for b in window)
            ll = min(b.low for b in window)
            mid = 0.5 * (hh + ll)
            st = self._ch_state[length]
            if c_now > hh:
                st = 1
            elif c_now < ll:
                st = -1 if self._mode == "long_short" else 0
            elif (st == 1 and c_now < mid) or (st == -1 and c_now > mid):
                st = 0
            self._ch_state[length] = st

        score = sum(self._ch_state.values()) / float(len(self._channels))
        if abs(score) < 0.25:
            return Signal(
                strategy_id=self._metadata.strategy_id,
                symbol=self._symbol,
                timeframe=context.timeframe,
                timestamp=ts,
                direction=0,
                strength=1.0,
                stop_distance=None,
                tag="t09_flat",
            )

        direction = 1 if score > 0.0 else -1
        atr_val = atr_short_window(bars, 14)
        stop_dist = atr_val * self._stop_atr_mult if atr_val > 0.0 else None
        strength = min(1.0, max(0.25, abs(score)))
        return Signal(
            strategy_id=self._metadata.strategy_id,
            symbol=self._symbol,
            timeframe=context.timeframe,
            timestamp=ts,
            direction=direction,
            strength=strength,
            stop_distance=stop_dist,
            target_distance=None,
            tag=f"t09_{self._mode}_s{score:+.2f}",
        )


class T09ReplicaStrategy:
    """Exact causal port of Gate 3B ``strategies_btc.T09Replica`` (portfolio slot)."""

    def __init__(
        self,
        *,
        strategy_id: str = "BTC_T09_H4_STOP3",
        timeframe: Timeframe = Timeframe.H4,
        channels: tuple[int, ...] = (20, 40, 80, 160),
        stop_atr_mult: float = 3.0,
        mode: str = "long_short",
        exit_mode: str = "native",
        trail_k: float = 3.0,
        time_bars: int = 0,
        gate: str = "none",
        symbol: str = "BTCUSD",
        status: LifecycleStatus = LifecycleStatus.SHADOW,
        version: str = "1.0.0",
        code_hash: str | None = None,
    ) -> None:
        self._timeframe = timeframe
        self._bpd = _BPD[timeframe]
        self._channels = tuple(int(c) for c in channels)
        self._stop_atr_mult = float(stop_atr_mult)
        self._mode = mode
        self._exit_mode = exit_mode
        self._trail_k = float(trail_k)
        self._time_bars = int(time_bars)
        self._gate = gate
        self._symbol = symbol
        self._state: dict[int, int] = dict.fromkeys(self._channels, 0)
        self._pos = 0
        self._held = 0
        self._best = 0.0
        self._blocked = 0
        self._metadata = StrategyMetadata(
            strategy_id=strategy_id,
            name="T09_DONCHIAN_REPLICA",
            version=version,
            symbols=(symbol,),
            timeframe=timeframe,
            status=status,
            code_hash=code_hash or _module_code_hash(),
            parameters=MappingProxyType(
                {
                    "tf": timeframe.value,
                    "channels": list(self._channels),
                    "stop_atr_mult": self._stop_atr_mult,
                    "mode": self._mode,
                    "exit_mode": self._exit_mode,
                    "trail_k": self._trail_k,
                    "time_bars": self._time_bars,
                    "gate": self._gate,
                }
            ),
        )

    @property
    def metadata(self) -> StrategyMetadata:
        """Return immutable strategy metadata."""
        return self._metadata

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        """Evaluate closed bars causally and return a ``Signal`` or ``None``."""
        if context.symbol != self._symbol:
            return None
        bars = context.bars
        n = len(bars)
        need = max(
            max(self._channels) + 2,
            102 * (1 if self._gate != "vol_expansion" else self._bpd) + 2,
            100 * self._bpd + 2 if self._gate == "sma_trend" else 0,
        )
        if n < need:
            return None

        c = bars[-1].close
        ts = bars[-1].timestamp
        for length in self._channels:
            window = bars[-length - 1 : -1]
            hh = max(b.high for b in window)
            ll = min(b.low for b in window)
            mid = 0.5 * (hh + ll)
            s = self._state[length]
            if c > hh:
                s = 1
            elif c < ll:
                s = -1 if self._mode == "long_short" else 0
            elif (s == 1 and c < mid) or (s == -1 and c > mid):
                s = 0
            self._state[length] = s

        score = sum(self._state.values()) / float(len(self._channels))
        d = 0 if abs(score) < 0.25 else (1 if score > 0.0 else -1)

        if self._gate == "sma_trend" and d != 0:
            m = sma_closes(bars, 100 * self._bpd)
            if (d > 0 and c <= m) or (d < 0 and c >= m):
                d = 0
        if self._gate == "vol_expansion" and d != 0:
            a_s = atr(bars, 14)
            a_l = atr(bars, 100)
            if a_l <= 0.0 or a_s / a_l < 1.0:
                d = 0

        a = atr(bars, 14)
        if self._exit_mode != "native" and self._pos != 0:
            self._held += 1
            self._best = max(self._best, c) if self._pos > 0 else min(self._best, c)
            forced = False
            if self._exit_mode == "trail" and a > 0.0:
                forced = (self._pos > 0 and c < self._best - self._trail_k * a) or (
                    self._pos < 0 and c > self._best + self._trail_k * a
                )
            elif self._exit_mode == "time":
                forced = self._held >= self._time_bars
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
            return Signal(
                strategy_id=self._metadata.strategy_id,
                symbol=self._symbol,
                timeframe=context.timeframe,
                timestamp=ts,
                direction=0,
                tag="t09_flat",
            )

        stop = a * self._stop_atr_mult if a > 0.0 else None
        tgt = stop * 2.5 if (stop is not None and self._exit_mode == "target") else None
        strength = min(1.0, max(0.25, abs(score)))
        return Signal(
            strategy_id=self._metadata.strategy_id,
            symbol=self._symbol,
            timeframe=context.timeframe,
            timestamp=ts,
            direction=d,
            strength=strength,
            stop_distance=stop,
            target_distance=tgt,
            tag="t09",
        )


class XauT09DonchianStrategy:
    """XAUUSD H4 Donchian breakout with causal ATR trailing stop.

    Exact causal port of ``research/gate3b/metals/strategies.py:T09MetalsDonchian``.
    """

    def __init__(
        self,
        *,
        strategy_id: str = "P1_XAUUSD_T09_H4_CENT",
        symbol: str = "XAUUSD",
        timeframe: Timeframe = Timeframe.H4,
        channels: tuple[tuple[int, int], ...] = ((20, 10),),
        exit_mode: str = "atr_trail",
        stop_atr_mult: float = 2.0,
        target_rr: float = 2.5,
        max_hold_bars: int = 20,
        eod_exit_hour_utc: int | None = None,
        status: LifecycleStatus = LifecycleStatus.SHADOW,
        version: str = "1.0.0",
        code_hash: str | None = None,
    ) -> None:
        self._symbol = symbol
        self._channels = tuple((int(en), int(ex)) for en, ex in channels)
        self._exit_mode = exit_mode
        self._stop_atr_mult = float(stop_atr_mult)
        self._target_rr = float(target_rr)
        self._max_hold_bars = int(max_hold_bars)
        self._eod_exit_hour_utc = eod_exit_hour_utc
        self._sub_state: list[int] = [0] * len(self._channels)
        self._pos_dir: int = 0
        self._entry_bar_idx: int = -1
        self._peak_close: float = 0.0
        self._trough_close: float = 0.0
        self._shadow_stop: float = 0.0
        self._shadow_target: float | None = None
        self._metadata = StrategyMetadata(
            strategy_id=strategy_id,
            name="T09_DONCHIAN",
            version=version,
            symbols=(symbol,),
            timeframe=timeframe,
            status=status,
            code_hash=code_hash or _module_code_hash(),
            parameters=MappingProxyType(
                {
                    "channels": [list(ch) for ch in self._channels],
                    "exit_mode": self._exit_mode,
                    "stop_atr_mult": self._stop_atr_mult,
                }
            ),
        )

    @property
    def metadata(self) -> StrategyMetadata:
        """Return immutable strategy metadata."""
        return self._metadata

    def _sync_shadow_stop_target(self, hi: float, lo: float) -> None:
        if self._pos_dir == 0:
            return
        if self._pos_dir > 0:
            if lo <= self._shadow_stop or (
                self._shadow_target is not None and hi >= self._shadow_target
            ):
                self._pos_dir = 0
        else:
            if hi >= self._shadow_stop or (
                self._shadow_target is not None and lo <= self._shadow_target
            ):
                self._pos_dir = 0

    def _compute_raw_signal(self, context: StrategyContext) -> tuple[int, bool]:
        bars = context.bars
        max_en = max(en for en, _ in self._channels)
        if len(bars) <= max_en + 1:
            return 0, False
        c = bars[-1].close
        votes = 0
        for i, (en, ex) in enumerate(self._channels):
            en_win = bars[-en - 1 : -1]
            ex_win = bars[-ex - 1 : -1]
            upper = max(b.high for b in en_win)
            lower = min(b.low for b in en_win)
            ex_lo = min(b.low for b in ex_win)
            ex_hi = max(b.high for b in ex_win)
            st = self._sub_state[i]
            if c > upper:
                st = 1
            elif c < lower:
                st = -1
            elif (st == 1 and c < ex_lo) or (st == -1 and c > ex_hi):
                st = 0
            self._sub_state[i] = st
            votes += st

        k = len(self._channels)
        thresh = 1 if k == 1 else 2
        if votes >= thresh:
            return 1, False
        if votes <= -thresh:
            return -1, False
        force_exit = (
            (self._exit_mode == "channel") and (self._pos_dir != 0) and (votes == 0)
        )
        return 0, force_exit

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        """Evaluate closed bars causally and emit a transition signal or None."""
        if context.symbol != self._symbol:
            return None
        bars = context.bars
        if len(bars) < 20:
            return None

        bar_idx = len(bars) - 1
        last = bars[-1]
        ts = last.timestamp
        close = last.close
        atr_val = atr(bars, 14)
        if atr_val <= 0.0 or not math.isfinite(atr_val):
            return None

        if self._pos_dir != 0 and bar_idx > self._entry_bar_idx:
            self._sync_shadow_stop_target(last.high, last.low)

        raw_dir, force_exit = self._compute_raw_signal(context)

        if (
            self._pos_dir != 0
            and self._eod_exit_hour_utc is not None
            and ts.hour >= self._eod_exit_hour_utc
        ):
            self._pos_dir = 0
            return Signal(
                strategy_id=self._metadata.strategy_id,
                symbol=self._symbol,
                timeframe=context.timeframe,
                timestamp=ts,
                direction=0,
                tag="eod_flat",
            )

        if self._pos_dir != 0:
            bars_held = bar_idx - self._entry_bar_idx
            exit_now = False
            exit_tag = ""
            if force_exit:
                exit_now = True
                exit_tag = "channel_or_rule_exit"
            elif self._exit_mode == "atr_trail":
                if self._pos_dir > 0:
                    self._peak_close = max(self._peak_close, close)
                    if close < self._peak_close - self._stop_atr_mult * atr_val:
                        exit_now = True
                        exit_tag = "atr_trail_exit"
                else:
                    self._trough_close = min(self._trough_close, close)
                    if close > self._trough_close + self._stop_atr_mult * atr_val:
                        exit_now = True
                        exit_tag = "atr_trail_exit"
            elif self._exit_mode == "time_stop" and bars_held >= self._max_hold_bars:
                exit_now = True
                exit_tag = "time_stop_exit"

            if raw_dir != 0 and raw_dir == -self._pos_dir:
                stop_dist = self._stop_atr_mult * atr_val
                target_dist = (
                    (self._target_rr * stop_dist)
                    if self._exit_mode == "fixed_25r"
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
                return Signal(
                    strategy_id=self._metadata.strategy_id,
                    symbol=self._symbol,
                    timeframe=context.timeframe,
                    timestamp=ts,
                    direction=raw_dir,
                    stop_distance=stop_dist,
                    target_distance=target_dist,
                    tag=f"{self._metadata.name}_rev",
                )

            if exit_now:
                self._pos_dir = 0
                return Signal(
                    strategy_id=self._metadata.strategy_id,
                    symbol=self._symbol,
                    timeframe=context.timeframe,
                    timestamp=ts,
                    direction=0,
                    tag=exit_tag,
                )
            return None

        if raw_dir != 0:
            if (
                self._eod_exit_hour_utc is not None
                and ts.hour >= self._eod_exit_hour_utc
            ):
                return None
            stop_dist = self._stop_atr_mult * atr_val
            target_dist = (
                (self._target_rr * stop_dist)
                if self._exit_mode == "fixed_25r"
                else None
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
            return Signal(
                strategy_id=self._metadata.strategy_id,
                symbol=self._symbol,
                timeframe=context.timeframe,
                timestamp=ts,
                direction=raw_dir,
                stop_distance=stop_dist,
                target_distance=target_dist,
                tag=self._metadata.name,
            )
        return None

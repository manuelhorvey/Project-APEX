"""Project APEX Gate 3 Specialist A: Trend & Breakout Strategy Plug-Ins.

Implements:
- T02MultiHorizonTrendStrategy (Hurst-Ooi-Pedersen 2017 style 1m/3m/12m trend blend)
- T09BTCDonchianEnsembleStrategy (Zarattini-Pagani-Barbon style 4-channel Donchian ensemble)
- WarmupGatedStrategy (strictly causal wrapper for warmup-aware walk-forward and holdout)
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Signal


def _atr14(view: BarHistoryView, period: int = 14) -> float:
    n = len(view)
    if n < 2:
        return 0.0
    h = view.high
    lo = view.low
    c = view.close
    tr = np.maximum(
        h[1:] - lo[1:],
        np.maximum(np.abs(h[1:] - c[:-1]), np.abs(lo[1:] - c[:-1])),
    )
    window = tr[-period:] if len(tr) >= period else tr
    return float(np.mean(window)) if len(window) > 0 else 0.0


class T02MultiHorizonTrendStrategy(Strategy):
    """T02: Hurst-Ooi-Pedersen (2017) equal-weight multi-horizon trend blend.

    Computes equal-weight average of sign(r_short), sign(r_med), sign(r_long).
    Ranks signals causally by (|blend_score|, |r_med| / realized_vol) descending so
    the highest-conviction trends take priority under the 2% aggregate risk cap.
    """

    name = "T02_MULTI_HORIZON_TREND"

    def __init__(
        self,
        lookbacks: tuple[int, int, int] = (21, 63, 252),
        rebalance_every_bars: int = 21,
        stop_atr_mult: float = 2.0,
        slot_strength: float = 0.5,
        vol_lookback: int = 60,
    ) -> None:
        if len(lookbacks) != 3 or min(lookbacks) < 2:
            raise ValueError("lookbacks must be a 3-tuple of ints >= 2")
        self.lookbacks = tuple(int(x) for x in lookbacks)
        self.max_lb = max(self.lookbacks)
        self.rebalance_every_bars = int(rebalance_every_bars)
        self.stop_atr_mult = float(stop_atr_mult)
        self.slot_strength = float(slot_strength)
        self.vol_lookback = int(vol_lookback)
        self._bar_counter: int = 0

    def params(self) -> dict[str, Any]:
        return {
            "lookbacks": list(self.lookbacks),
            "rebalance_every_bars": self.rebalance_every_bars,
            "stop_atr_mult": self.stop_atr_mult,
            "slot_strength": self.slot_strength,
        }

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        cnt = self._bar_counter
        self._bar_counter = cnt + 1
        if cnt % self.rebalance_every_bars != 0:
            return []

        scored: list[tuple[float, float, str, int, float | None]] = []
        l1, l2, l3 = self.lookbacks

        for sym, view in history.items():
            n = len(view)
            if n <= self.max_lb or n < 15:
                continue
            closes = view.close
            c_now = float(closes[-1])
            if c_now <= 0.0:
                continue

            signs = []
            r_med = 0.0
            for lb in (l1, l2, l3):
                c_prev = float(closes[-1 - lb])
                if c_prev <= 0.0:
                    signs.append(0.0)
                else:
                    r = c_now / c_prev - 1.0
                    if lb == l2:
                        r_med = r
                    signs.append(1.0 if r > 0.0 else (-1.0 if r < 0.0 else 0.0))

            blend = sum(signs) / 3.0
            direction = 0 if blend == 0.0 else (1 if blend > 0.0 else -1)

            # Causal vol-normalized medium-horizon conviction tie-breaker
            vlb = min(self.vol_lookback, n - 1)
            rets = np.diff(np.log(closes[-(vlb + 1) :]))
            vol = float(np.std(rets)) if len(rets) > 1 else 1e-6
            conviction = abs(r_med) / max(vol, 1e-6)

            atr = _atr14(view, 14)
            stop_dist = atr * self.stop_atr_mult if atr > 0.0 else None

            scored.append((abs(blend), conviction, sym, direction, stop_dist))

        # Sort highest conviction first (deterministic tie-break on symbol name)
        scored.sort(key=lambda x: (-x[0], -x[1], x[2]))

        signals: list[Signal] = []
        for abs_blend, _conv, sym, direction, stop_dist in scored:
            signals.append(
                Signal(
                    symbol=sym,
                    direction=direction,
                    strength=self.slot_strength,
                    stop_distance=stop_dist,
                    target_distance=None,
                    tag=f"t02_{l1}_{l2}_{l3}_b{abs_blend:.2f}",
                )
            )
        return signals


class T09BTCDonchianEnsembleStrategy(Strategy):
    """T09: Zarattini-Pagani-Barbon style multi-channel Donchian breakout ensemble on BTCUSD.

    Tracks 4 Donchian channels causally. Each channel L enters +1 on close > prior L-bar high,
    -1 on close < prior L-bar low (if mode=='long_short'), and exits to 0 on crossing the
    prior L-bar channel midpoint (HH + LL)/2. Ensemble score = mean of channel states.
    """

    name = "T09_BTC_DONCHIAN"

    def __init__(
        self,
        channels: tuple[int, int, int, int] = (10, 20, 40, 80),
        stop_atr_mult: float = 2.5,
        mode: str = "long_short",
        symbol: str = "BTCUSD",
    ) -> None:
        if mode not in ("long_short", "long_only"):
            raise ValueError("mode must be 'long_short' or 'long_only'")
        self.channels = tuple(int(c) for c in channels)
        self.max_ch = max(self.channels)
        self.stop_atr_mult = float(stop_atr_mult)
        self.mode = mode
        self.symbol = symbol
        self._ch_state: dict[int, int] = {c: 0 for c in self.channels}

    def params(self) -> dict[str, Any]:
        return {
            "channels": list(self.channels),
            "stop_atr_mult": self.stop_atr_mult,
            "mode": self.mode,
        }

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        view = history.get(self.symbol)
        if view is None:
            return []
        n = len(view)
        if n <= self.max_ch + 1 or n < 15:
            return []

        highs = view.high
        lows = view.low
        c_now = float(view.close[-1])

        for L in self.channels:
            hh = float(np.max(highs[-L - 1 : -1]))
            ll = float(np.min(lows[-L - 1 : -1]))
            mid = 0.5 * (hh + ll)
            st = self._ch_state[L]
            if c_now > hh:
                st = 1
            elif c_now < ll:
                st = -1 if self.mode == "long_short" else 0
            elif st == 1 and c_now < mid:
                st = 0
            elif st == -1 and c_now > mid:
                st = 0
            self._ch_state[L] = st

        score = sum(self._ch_state.values()) / float(len(self.channels))
        if abs(score) < 0.25:
            return [
                Signal(
                    symbol=self.symbol,
                    direction=0,
                    strength=1.0,
                    stop_distance=None,
                    tag="t09_flat",
                )
            ]

        direction = 1 if score > 0.0 else -1
        atr = _atr14(view, 14)
        stop_dist = atr * self.stop_atr_mult if atr > 0.0 else None
        # Scale strength smoothly with ensemble agreement (0.25, 0.5, 0.75, 1.0)
        strength = min(1.0, max(0.25, abs(score)))

        return [
            Signal(
                symbol=self.symbol,
                direction=direction,
                strength=strength,
                stop_distance=stop_dist,
                target_distance=None,
                tag=f"t09_{self.mode}_s{score:+.2f}",
            )
        ]


class WarmupGatedStrategy(Strategy):
    """Strictly causal wrapper that suppresses signal emission before active_from_ts."""

    def __init__(
        self,
        inner: Strategy,
        active_from_ts: datetime,
        call_during_warmup: bool = False,
    ) -> None:
        self.inner = inner
        self.name = inner.name
        self.active_from_ts = active_from_ts
        self.call_during_warmup = call_during_warmup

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

"""BTCUSD H4 challenger strategies ported with exact parity from Gate 3B.

Includes:
- ``BtcRocTrendStrategy`` (``P2_BTCUSD_ROC_H4_CENT`` / ``ROC_EXITS``)
- ``BtcVolExpansionStrategy`` (``P3_BTCUSD_VOLEXP_H4_CENT`` / ``VOLEXP_EXITS``)
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from types import MappingProxyType

from apex.domain import Bar, Signal, Timeframe
from apex.governance import LifecycleStatus
from apex.strategies.indicators import atr, sma_closes
from apex.strategies.interfaces import StrategyContext, StrategyMetadata
from apex.strategies.registry import compute_file_sha256

__all__ = ["BtcRocTrendStrategy", "BtcVolExpansionStrategy"]

_BPD: dict[Timeframe, int] = {
    Timeframe.D1: 1,
    Timeframe.H4: 6,
    Timeframe.H1: 24,
    Timeframe.M15: 96,
}


def _module_code_hash() -> str:
    return compute_file_sha256(Path(__file__).resolve())


class _BtcExitManagedBase:
    """Shared causal exit overlay matching Gate 3B ``strategies_btc.Base``."""

    _family: str = "base"

    def __init__(
        self,
        *,
        symbol: str,
        timeframe: Timeframe,
        stop_atr_mult: float,
        mode: str,
        exit_mode: str,
        trail_k: float,
        time_bars: int,
        exit_ch: int,
    ) -> None:
        self._symbol = symbol
        self._timeframe = timeframe
        self._bpd = _BPD[timeframe]
        self._stop_atr_mult = float(stop_atr_mult)
        self._mode = mode
        self._exit_mode = exit_mode
        self._trail_k = float(trail_k)
        self._time_bars = int(time_bars)
        self._exit_ch = int(exit_ch)
        self._pos = 0
        self._held = 0
        self._best = 0.0
        self._blocked = 0

    def _min_hist(self) -> int:
        return 20

    def _desired(self, bars: Sequence[Bar]) -> int:
        raise NotImplementedError

    def _evaluate(self, strategy_id: str, context: StrategyContext) -> Signal | None:
        if context.symbol != self._symbol:
            return None
        bars = context.bars
        if len(bars) < max(self._min_hist(), 16):
            return None

        want = self._desired(bars)
        if self._mode == "long_only" and want < 0:
            want = 0

        last = bars[-1]
        c = last.close
        ts = last.timestamp
        a = atr(bars, 14)

        if self._pos != 0:
            self._held += 1
            self._best = max(self._best, c) if self._pos > 0 else min(self._best, c)
            forced = False
            if self._exit_mode == "trail" and a > 0.0:
                if (self._pos > 0 and c < self._best - self._trail_k * a) or (
                    self._pos < 0 and c > self._best + self._trail_k * a
                ):
                    forced = True
            elif self._exit_mode == "time" and self._held >= self._time_bars:
                forced = True
            elif self._exit_mode == "channel" and len(bars) > self._exit_ch + 1:
                ch_win = bars[-self._exit_ch - 1 : -1]
                if self._pos > 0 and c < min(b.low for b in ch_win):
                    forced = True
                if self._pos < 0 and c > max(b.high for b in ch_win):
                    forced = True
            if forced:
                self._blocked = self._pos
                self._pos = 0
                return Signal(
                    strategy_id=strategy_id,
                    symbol=self._symbol,
                    timeframe=context.timeframe,
                    timestamp=ts,
                    direction=0,
                    tag=f"{self._family}_exit_{self._exit_mode}",
                )

        if self._blocked != 0:
            if want != self._blocked:
                self._blocked = 0
            else:
                want = 0

        if want == 0:
            self._pos = 0
            return Signal(
                strategy_id=strategy_id,
                symbol=self._symbol,
                timeframe=context.timeframe,
                timestamp=ts,
                direction=0,
                tag=f"{self._family}_flat",
            )

        if want != self._pos:
            self._held = 0
            self._best = c
        self._pos = want
        stop = a * self._stop_atr_mult if a > 0.0 else None
        tgt = stop * 2.5 if (stop is not None and self._exit_mode == "target") else None
        return Signal(
            strategy_id=strategy_id,
            symbol=self._symbol,
            timeframe=context.timeframe,
            timestamp=ts,
            direction=want,
            strength=1.0,
            stop_distance=stop,
            target_distance=tgt,
            tag=self._family,
        )


class BtcRocTrendStrategy(_BtcExitManagedBase):
    """BTCUSD H4 rate-of-change momentum with 100-day SMA trend filter.

    Exact causal port of ``research/gate3b/btc/strategies_btc.py:ROCTrend``.
    """

    _family = "ROC_TREND"

    def __init__(
        self,
        *,
        strategy_id: str = "P2_BTCUSD_ROC_H4_CENT",
        symbol: str = "BTCUSD",
        timeframe: Timeframe = Timeframe.H4,
        roc_d: int = 20,
        trend_d: int = 100,
        stop_atr_mult: float = 2.0,
        mode: str = "long_short",
        exit_mode: str = "trail",
        trail_k: float = 2.5,
        time_bars: int = 0,
        exit_ch: int = 10,
        status: LifecycleStatus = LifecycleStatus.SHADOW,
        version: str = "1.0.0",
        code_hash: str | None = None,
    ) -> None:
        super().__init__(
            symbol=symbol,
            timeframe=timeframe,
            stop_atr_mult=stop_atr_mult,
            mode=mode,
            exit_mode=exit_mode,
            trail_k=trail_k,
            time_bars=time_bars,
            exit_ch=exit_ch,
        )
        self._roc = int(roc_d) * self._bpd
        self._trend = int(trend_d) * self._bpd
        self._metadata = StrategyMetadata(
            strategy_id=strategy_id,
            name="ROC_EXITS",
            version=version,
            symbols=(symbol,),
            timeframe=timeframe,
            status=status,
            code_hash=code_hash or _module_code_hash(),
            parameters=MappingProxyType(
                {
                    "tf": timeframe.value,
                    "roc": self._roc,
                    "trend": self._trend,
                    "stop_atr_mult": self._stop_atr_mult,
                    "mode": self._mode,
                    "exit_mode": self._exit_mode,
                    "trail_k": self._trail_k,
                }
            ),
        )

    @property
    def metadata(self) -> StrategyMetadata:
        """Return immutable strategy metadata."""
        return self._metadata

    def _min_hist(self) -> int:
        return max(self._roc, self._trend) + 2

    def _desired(self, bars: Sequence[Bar]) -> int:
        c_now = bars[-1].close
        c_prev = bars[-1 - self._roc].close
        if c_prev == 0.0:
            return 0
        r = c_now / c_prev - 1.0
        m = sma_closes(bars, self._trend)
        if r > 0.0 and c_now > m:
            return 1
        if r < 0.0 and c_now < m:
            return -1
        return 0

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        """Evaluate closed bars causally and emit a ``Signal`` or ``None``."""
        return self._evaluate(self._metadata.strategy_id, context)


class BtcVolExpansionStrategy(_BtcExitManagedBase):
    """BTCUSD H4 volatility-expansion channel breakout with time stop.

    Exact causal port of ``research/gate3b/btc/strategies_btc.py:VolExpansionBreakout``.
    """

    _family = "VOL_EXP"

    def __init__(
        self,
        *,
        strategy_id: str = "P3_BTCUSD_VOLEXP_H4_CENT",
        symbol: str = "BTCUSD",
        timeframe: Timeframe = Timeframe.H4,
        k: float = 1.0,
        n_d: int = 20,
        stop_atr_mult: float = 2.0,
        mode: str = "long_short",
        exit_mode: str = "time",
        trail_k: float = 3.0,
        time_bars: int = 120,
        exit_ch: int = 10,
        status: LifecycleStatus = LifecycleStatus.SHADOW,
        version: str = "1.0.0",
        code_hash: str | None = None,
    ) -> None:
        super().__init__(
            symbol=symbol,
            timeframe=timeframe,
            stop_atr_mult=stop_atr_mult,
            mode=mode,
            exit_mode=exit_mode,
            trail_k=trail_k,
            time_bars=time_bars,
            exit_ch=exit_ch,
        )
        self._k = float(k)
        self._n_bars = int(n_d) * self._bpd
        self._dir = 0
        self._metadata = StrategyMetadata(
            strategy_id=strategy_id,
            name="VOLEXP_EXITS",
            version=version,
            symbols=(symbol,),
            timeframe=timeframe,
            status=status,
            code_hash=code_hash or _module_code_hash(),
            parameters=MappingProxyType(
                {
                    "tf": timeframe.value,
                    "k": self._k,
                    "N": self._n_bars,
                    "stop_atr_mult": self._stop_atr_mult,
                    "mode": self._mode,
                    "exit_mode": self._exit_mode,
                    "time_bars": self._time_bars,
                }
            ),
        )

    @property
    def metadata(self) -> StrategyMetadata:
        """Return immutable strategy metadata."""
        return self._metadata

    def _min_hist(self) -> int:
        return max(self._n_bars, 102) + 2

    def _desired(self, bars: Sequence[Bar]) -> int:
        c = bars[-1].close
        half = max(2, self._n_bars // 2)
        half_win = bars[-half - 1 : -1]
        if (self._dir > 0 and c < min(b.low for b in half_win)) or (
            self._dir < 0 and c > max(b.high for b in half_win)
        ):
            self._dir = 0

        n_win = bars[-self._n_bars - 1 : -1]
        hh = max(b.high for b in n_win)
        ll = min(b.low for b in n_win)
        a_l = atr(bars, 100)
        exp = a_l > 0.0 and atr(bars, 14) / a_l >= self._k
        if exp and c > hh:
            self._dir = 1
        elif exp and c < ll:
            self._dir = -1
        return self._dir

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        """Evaluate closed bars causally and emit a ``Signal`` or ``None``."""
        return self._evaluate(self._metadata.strategy_id, context)

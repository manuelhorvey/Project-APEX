"""DST-correct FX Opening-Range Breakout strategies (London & Asian sessions).

Exact causal port of ``research/gate3b/fixes/fx-majors/strategies.py:FX_SessionORB``.
Uses ``zoneinfo.ZoneInfo`` so London session windows follow BST/GMT transitions.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from zoneinfo import ZoneInfo

from apex.domain import Signal, Timeframe
from apex.governance import LifecycleStatus
from apex.strategies.indicators import atr
from apex.strategies.interfaces import StrategyContext, StrategyMetadata
from apex.strategies.registry import compute_file_sha256

__all__ = [
    "SESSION_TZ",
    "SUMMER_UTC_OFFSET_H",
    "SessionOrbStrategy",
    "session_clock",
]

SESSION_TZ: MappingProxyType[str, ZoneInfo | None] = MappingProxyType(
    {
        "ORB_LONDON": ZoneInfo("Europe/London"),
        "ORB_NY": ZoneInfo("America/New_York"),
        "ORB_ASIAN": None,
    }
)

SUMMER_UTC_OFFSET_H: MappingProxyType[str, int] = MappingProxyType(
    {
        "ORB_LONDON": 1,
        "ORB_NY": -4,
        "ORB_ASIAN": 0,
    }
)


def session_clock(
    ts: datetime, session_name: str
) -> tuple[tuple[int, int, int], float]:
    """Return ``(local_day_key, local_hour_float)`` for a UTC bar-open timestamp."""
    aware = ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts
    tz = SESSION_TZ.get(session_name)
    local = aware.astimezone(tz) if tz is not None else aware.astimezone(UTC)
    return (local.year, local.month, local.day), local.hour + local.minute / 60.0


def _module_code_hash() -> str:
    return compute_file_sha256(Path(__file__).resolve())


class SessionOrbStrategy:
    """DST-aware Opening-Range Breakout (London / Asian / NY) on M15/H1.

    Exact causal port of ``FX_SessionORB`` with ``zoneinfo`` local-session clocks.
    """

    def __init__(
        self,
        *,
        strategy_id: str = "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
        symbol: str = "USDJPY",
        timeframe: Timeframe = Timeframe.M15,
        session_name: str = "ORB_LONDON",
        range_start_h: int = 7,
        range_end_h: int = 8,
        entry_end_h: int = 12,
        flat_h: int = 17,
        exit_mode: str = "time_stop",
        stop_atr_mult: float = 1.0,
        trail_atr_mult: float = 1.5,
        target_rr: float = 2.5,
        status: LifecycleStatus = LifecycleStatus.SHADOW,
        version: str = "1.0.0",
        code_hash: str | None = None,
    ) -> None:
        self._symbol = symbol
        self._session_name = session_name
        self._range_start_h = int(range_start_h)
        self._range_end_h = int(range_end_h)
        self._entry_end_h = int(entry_end_h)
        self._flat_h = int(flat_h)
        self._exit_mode = exit_mode
        self._stop_atr_mult = float(stop_atr_mult)
        self._trail_atr_mult = float(trail_atr_mult)
        self._target_rr = max(2.5, float(target_rr))
        off = SUMMER_UTC_OFFSET_H.get(session_name, 0)
        self._local_range_start_h = self._range_start_h + off
        self._local_range_end_h = self._range_end_h + off
        self._local_entry_end_h = self._entry_end_h + off
        self._local_flat_h = self._flat_h + off

        self._cur_day: tuple[int, int, int] | None = None
        self._range_hi: float = -math.inf
        self._range_lo: float = math.inf
        self._range_bars: int = 0
        self._traded_today: bool = False
        self._pos_dir: int = 0
        self._bars_in_pos: int = 0
        self._best_price: float | None = None
        self._stop_px: float | None = None
        self._target_px: float | None = None

        tz = SESSION_TZ.get(session_name)
        self._metadata = StrategyMetadata(
            strategy_id=strategy_id,
            name=session_name,
            version=version,
            symbols=(symbol,),
            timeframe=timeframe,
            status=status,
            code_hash=code_hash or _module_code_hash(),
            parameters=MappingProxyType(
                {
                    "session_name": session_name,
                    "session_clock": str(tz) if tz is not None else "UTC",
                    "local_range_hours": (
                        f"{self._local_range_start_h:02d}-{self._local_range_end_h:02d}"
                    ),
                    "range_start_h": self._range_start_h,
                    "range_end_h": self._range_end_h,
                    "entry_end_h": self._entry_end_h,
                    "flat_h": self._flat_h,
                    "exit_mode": self._exit_mode,
                    "stop_atr_mult": self._stop_atr_mult,
                }
            ),
        )

    @property
    def metadata(self) -> StrategyMetadata:
        """Return immutable strategy metadata."""
        return self._metadata

    def _reset_pos(self) -> None:
        self._pos_dir = 0
        self._bars_in_pos = 0
        self._best_price = None
        self._stop_px = None
        self._target_px = None

    def _sync_stop_target(self, hi: float, lo: float) -> None:
        if self._pos_dir == 0:
            return
        if self._pos_dir == 1:
            if (self._stop_px is not None and lo <= self._stop_px) or (
                self._target_px is not None and hi >= self._target_px
            ):
                self._reset_pos()
        else:
            if (self._stop_px is not None and hi >= self._stop_px) or (
                self._target_px is not None and lo <= self._target_px
            ):
                self._reset_pos()

    def _check_managed_exit(
        self, hi: float, lo: float, close: float, atr_val: float
    ) -> bool:
        self._sync_stop_target(hi, lo)
        if self._pos_dir == 0:
            return False
        self._bars_in_pos += 1
        if self._exit_mode == "atr_trail":
            if self._pos_dir == 1:
                bp = max(self._best_price if self._best_price is not None else hi, hi)
                self._best_price = bp
                if close <= bp - self._trail_atr_mult * atr_val:
                    self._reset_pos()
                    return True
            else:
                bp = min(self._best_price if self._best_price is not None else lo, lo)
                self._best_price = bp
                if close >= bp + self._trail_atr_mult * atr_val:
                    self._reset_pos()
                    return True
        return False

    def _open_signal(
        self,
        context: StrategyContext,
        direction: int,
        close_px: float,
        stop_dist: float,
    ) -> Signal:
        self._pos_dir = direction
        self._bars_in_pos = 0
        self._best_price = close_px
        target_dist = (
            stop_dist * self._target_rr if self._exit_mode == "fixed_2.5R" else None
        )
        if direction == 1:
            self._stop_px = close_px - stop_dist
            self._target_px = (
                close_px + target_dist if target_dist is not None else None
            )
        else:
            self._stop_px = close_px + stop_dist
            self._target_px = (
                close_px - target_dist if target_dist is not None else None
            )
        return Signal(
            strategy_id=self._metadata.strategy_id,
            symbol=self._symbol,
            timeframe=context.timeframe,
            timestamp=context.bars[-1].timestamp,
            direction=direction,
            stop_distance=stop_dist,
            target_distance=target_dist,
            tag=self._session_name,
        )

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        """Evaluate closed bars causally on the session local clock."""
        if context.symbol != self._symbol:
            return None
        bars = context.bars
        if len(bars) < 20:
            return None

        last = bars[-1]
        ts = last.timestamp
        day_key, hr = session_clock(ts, self._session_name)

        self._sync_stop_target(last.high, last.low)
        eod_signal: Signal | None = None
        if self._cur_day != day_key:
            self._cur_day = day_key
            self._range_hi = -math.inf
            self._range_lo = math.inf
            self._range_bars = 0
            self._traded_today = False
            if self._pos_dir != 0:
                self._reset_pos()
                eod_signal = Signal(
                    strategy_id=self._metadata.strategy_id,
                    symbol=self._symbol,
                    timeframe=context.timeframe,
                    timestamp=ts,
                    direction=0,
                    tag="eod_reset",
                )

        if self._local_range_start_h <= hr < self._local_range_end_h:
            self._range_hi = max(self._range_hi, last.high)
            self._range_lo = min(self._range_lo, last.low)
            self._range_bars += 1
            return eod_signal

        atr_val = atr(bars, 14)
        if atr_val <= 0.0:
            return eod_signal

        if self._pos_dir != 0:
            if hr >= self._local_flat_h and self._exit_mode in (
                "time_stop",
                "atr_trail",
            ):
                self._reset_pos()
                return Signal(
                    strategy_id=self._metadata.strategy_id,
                    symbol=self._symbol,
                    timeframe=context.timeframe,
                    timestamp=ts,
                    direction=0,
                    tag="session_flat",
                )
            if self._exit_mode == "atr_trail" and self._check_managed_exit(
                last.high, last.low, last.close, atr_val
            ):
                return Signal(
                    strategy_id=self._metadata.strategy_id,
                    symbol=self._symbol,
                    timeframe=context.timeframe,
                    timestamp=ts,
                    direction=0,
                    tag="orb_trail",
                )

        if (
            self._local_range_end_h <= hr < self._local_entry_end_h
            and not self._traded_today
            and self._range_bars >= 1
            and self._pos_dir == 0
        ):
            r_width = self._range_hi - self._range_lo
            if r_width <= 0.0:
                return eod_signal
            stop_dist = max(r_width, self._stop_atr_mult * atr_val)
            if last.close > self._range_hi:
                self._traded_today = True
                return self._open_signal(context, 1, last.close, stop_dist)
            if last.close < self._range_lo:
                self._traded_today = True
                return self._open_signal(context, -1, last.close, stop_dist)
        return eod_signal

"""Daily and rolling multi-day equity drawdown circuit breakers.

Ported from `research/gate3/harness/src/apexbt/risk.py` with exact numerical
parity, pure stdlib implementation, and full serialization support for durable
restart recovery.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

from apex.risk.reasons import RiskReasonCode

RollingDrawdownAction = Literal["soft", "hard"]

__all__ = [
    "DailyDrawdownTracker",
    "RollingDrawdownAction",
    "RollingDrawdownBreaker",
    "RollingDrawdownWindow",
    "compute_atr",
    "compute_ewma_vol_scale",
    "rolling_reason_code",
    "rolling_throttle_reason_code",
    "trading_day_key",
]


def _ensure_aware_utc(ts: datetime) -> datetime:
    """Validate that a timestamp is timezone-aware and normalize to UTC."""
    if ts.tzinfo is None:
        msg = "Timestamp must be timezone-aware (UTC)"
        raise ValueError(msg)
    return ts.astimezone(UTC)


def compute_atr(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    period: int = 14,
) -> float:
    """Causal simple-mean ATR over the last `period` bars (matches apexbt.risk)."""
    n = len(closes)
    if n != len(highs) or n != len(lows):
        msg = "highs, lows, and closes must have equal length"
        raise ValueError(msg)
    if n < 2 or period <= 0:
        return 0.0
    trs: list[float] = []
    for i in range(1, n):
        prev_c = closes[i - 1]
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - prev_c),
            abs(lows[i] - prev_c),
        )
        trs.append(float(tr))
    window = trs[-period:] if len(trs) >= period else trs
    if not window:
        return 0.0
    return sum(window) / len(window)


def compute_ewma_vol_scale(
    closes: Sequence[float],
    *,
    enabled: bool = False,
    target_annual_vol: float = 0.10,
    ewma_halflife_bars: int = 20,
    bars_per_year: float = 252.0,
    min_scale: float = 0.0,
    max_scale: float = 1.0,
) -> float:
    """Causal EWMA volatility-scaling multiplier in [min_scale, max_scale]."""
    if not enabled or len(closes) < 3:
        return 1.0
    log_rets: list[float] = []
    for i in range(1, len(closes)):
        if closes[i - 1] <= 0.0 or closes[i] <= 0.0:
            return 0.0
        log_rets.append(math.log(closes[i] / closes[i - 1]))
    lam = math.exp(-math.log(2.0) / max(1, ewma_halflife_bars))
    var = log_rets[0] ** 2
    for r in log_rets[1:]:
        var = lam * var + (1.0 - lam) * (r * r)
    ann_vol = math.sqrt(max(var, 1e-16) * bars_per_year)
    if ann_vol <= 0.0:
        return max_scale
    raw_scale = target_annual_vol / ann_vol
    return float(min(max_scale, max(min_scale, raw_scale)))


def trading_day_key(ts: datetime, reset_hour_utc: int = 22) -> str:
    """Return server trading-day key (YYYY-MM-DD) given rollover hour in UTC."""
    utc_ts = _ensure_aware_utc(ts)
    shifted = utc_ts - timedelta(hours=reset_hour_utc)
    return shifted.strftime("%Y-%m-%d")


@dataclass(frozen=True, slots=True)
class RollingDrawdownWindow:
    """One rolling drawdown limit: act when equity falls `limit_pct` below window peak.

    `limit_pct` is expressed as a decimal fraction (e.g. 0.06 for 6.0%).
    """

    days: int
    limit_pct: float

    def __post_init__(self) -> None:
        if self.days <= 0:
            msg = f"Rolling drawdown window days must be > 0, got {self.days}"
            raise ValueError(msg)
        if not 0.0 < self.limit_pct < 1.0:
            msg = f"Rolling drawdown limit_pct must be in (0, 1), got {self.limit_pct}"
            raise ValueError(msg)


def rolling_reason_code(window: RollingDrawdownWindow) -> RiskReasonCode:
    """Map a rolling drawdown window to its hard-halt `RiskReasonCode`."""
    if window.days == 5:
        return RiskReasonCode.ROLLING_5D_DD_HALT
    if window.days == 20:
        return RiskReasonCode.ROLLING_20D_DD_HALT
    return RiskReasonCode.ROLLING_DD_HALT


def rolling_throttle_reason_code(window: RollingDrawdownWindow) -> RiskReasonCode:
    """Map a rolling drawdown window to its soft-scale `RiskReasonCode`."""
    if window.days == 5:
        return RiskReasonCode.ROLLING_5D_DD_THROTTLE
    if window.days == 20:
        return RiskReasonCode.ROLLING_20D_DD_THROTTLE
    return RiskReasonCode.ROLLING_DD_THROTTLE


@dataclass(slots=True)
class DailyDrawdownTracker:
    """Tracks equity-based daily drawdown and enforces the 2.5% halt with daily reset.

    `halt_pct` is expressed as a decimal fraction (e.g. 0.025 for 2.5%).
    """

    halt_pct: float = 0.025
    reset_hour_utc: int = 22
    current_day: str | None = None
    day_start_equity: float = 0.0
    halted: bool = False
    last_dd_pct: float = 0.0

    def update(self, ts: datetime, equity_usd: float) -> tuple[float, bool]:
        """Update tracker at timestamp `ts`; return `(daily_dd_fraction, halted)`."""
        day = trading_day_key(ts, self.reset_hour_utc)
        if self.current_day != day:
            self.current_day = day
            self.day_start_equity = max(float(equity_usd), 0.0)
            self.halted = False

        if self.day_start_equity <= 0.0:
            self.last_dd_pct = 0.0
            self.halted = True
            return 0.0, True

        dd_frac = max(
            0.0,
            (self.day_start_equity - float(equity_usd)) / self.day_start_equity,
        )
        self.last_dd_pct = dd_frac
        if dd_frac >= self.halt_pct:
            self.halted = True
        return dd_frac, self.halted

    def to_dict(self) -> dict[str, object]:
        """Serialize tracker state for atomic persistence."""
        return {
            "halt_pct": self.halt_pct,
            "reset_hour_utc": self.reset_hour_utc,
            "current_day": self.current_day,
            "day_start_equity": self.day_start_equity,
            "halted": self.halted,
            "last_dd_pct": self.last_dd_pct,
        }

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, object],
        *,
        halt_pct: float,
        reset_hour_utc: int,
    ) -> DailyDrawdownTracker:
        """Restore tracker state from a serialized dictionary."""
        raw_day = data.get("current_day")
        current_day = str(raw_day) if raw_day is not None else None
        raw_start = data.get("day_start_equity", 0.0)
        raw_halted = data.get("halted", False)
        raw_dd = data.get("last_dd_pct", 0.0)
        if not isinstance(raw_start, (int, float)) or not isinstance(
            raw_dd, (int, float)
        ):
            msg = "Corrupted daily drawdown tracker numeric fields"
            raise ValueError(msg)
        return cls(
            halt_pct=halt_pct,
            reset_hour_utc=reset_hour_utc,
            current_day=current_day,
            day_start_equity=float(raw_start),
            halted=bool(raw_halted),
            last_dd_pct=float(raw_dd),
        )


@dataclass(slots=True)
class RollingDrawdownBreaker:
    """Rolling multi-day equity drawdown circuit breaker.

    Tracks peak mark-to-market equity observed within each trailing `days`
    calendar-day window (inclusive). The default action is a hard halt, which
    blocks new entries until equity recovers or the prior peak rolls out of
    the window. The low-level soft-scaling mode is retained only for explicit
    isolated calculations; production configuration and IndependentRiskAuthority
    reject it. Soft scaling never stacks: one or both windows apply the same
    configured multiplier.
    """

    windows: tuple[RollingDrawdownWindow, ...] = (
        RollingDrawdownWindow(days=5, limit_pct=0.04),
        RollingDrawdownWindow(days=20, limit_pct=0.06),
    )
    enabled: bool = True
    action: RollingDrawdownAction = "hard"
    soft_risk_multiplier: float = 0.5
    _history: deque[tuple[datetime, float]] = field(default_factory=deque)
    breached: tuple[RollingDrawdownWindow, ...] = ()
    drawdowns: dict[int, float] = field(default_factory=dict)
    peaks: dict[int, float] = field(default_factory=dict)
    risk_multiplier: float = 1.0
    binding_window: RollingDrawdownWindow | None = None

    def __post_init__(self) -> None:
        if str(self.action) not in ("soft", "hard"):
            msg = (
                f"Rolling drawdown action must be 'soft' or 'hard', got {self.action!r}"
            )
            raise ValueError(msg)
        if not 0.0 < self.soft_risk_multiplier <= 1.0:
            msg = (
                "Rolling drawdown soft_risk_multiplier must be in (0, 1], "
                f"got {self.soft_risk_multiplier}"
            )
            raise ValueError(msg)

    def update(
        self,
        ts: datetime,
        equity_usd: float,
    ) -> tuple[bool, RollingDrawdownWindow | None]:
        """Record equity at `ts`; return `(halted, binding_window)`.

        `halted` is True only in hard-halt mode. In soft mode a breach leaves
        `halted` False, sets `risk_multiplier` to `soft_risk_multiplier`, and
        still returns the binding window so callers can record telemetry.
        """
        utc_ts = _ensure_aware_utc(ts)
        if not self.enabled or not self.windows:
            self.breached = ()
            self.risk_multiplier = 1.0
            self.binding_window = None
            return False, None

        eq_val = float(equity_usd)
        hist = self._history
        hist.append((utc_ts, eq_val))
        max_days = max(w.days for w in self.windows)
        cutoff = utc_ts - timedelta(days=max_days)
        while hist and hist[0][0] < cutoff:
            hist.popleft()

        breached: list[RollingDrawdownWindow] = []
        for w in self.windows:
            start = utc_ts - timedelta(days=w.days)
            peak = eq_val
            for t, eq in reversed(hist):
                if t < start:
                    break
                if eq > peak:
                    peak = eq
            self.peaks[w.days] = peak
            dd = max(0.0, (peak - eq_val) / peak) if peak > 0.0 else 1.0
            self.drawdowns[w.days] = dd
            if dd >= w.limit_pct:
                breached.append(w)

        self.breached = tuple(breached)
        if not breached:
            self.risk_multiplier = 1.0
            self.binding_window = None
            return False, None
        binding = max(breached, key=lambda w: w.days)
        self.binding_window = binding
        if self.action == "hard":
            self.risk_multiplier = 0.0
            return True, binding
        self.risk_multiplier = float(self.soft_risk_multiplier)
        return False, binding

    @property
    def halted(self) -> bool:
        """Return True if hard-halt mode is active and any window is breached."""
        return self.action == "hard" and bool(self.breached)

    @property
    def throttled(self) -> bool:
        """Return True if soft-scaling is active and any window is breached."""
        return self.action == "soft" and bool(self.breached)

    def peak_for_days(self, days: int, fallback: float = 0.0) -> float:
        """Return the last computed peak equity for `days`, or `fallback`."""
        return self.peaks.get(days, fallback)

    def history_snapshot(self) -> list[tuple[str, float]]:
        """Serialize trailing equity history as ISO-8601 UTC timestamp pairs."""
        return [(t.isoformat(), eq) for t, eq in self._history]

    def load_history(self, entries: Sequence[Sequence[object]]) -> None:
        """Restore trailing equity history from serialized `[iso_ts, equity]` pairs."""
        restored: deque[tuple[datetime, float]] = deque()
        for item in entries:
            if len(item) != 2:
                msg = "Invalid rolling drawdown history entry length"
                raise ValueError(msg)
            raw_ts, raw_eq = item[0], item[1]
            if not isinstance(raw_ts, str) or not isinstance(raw_eq, (int, float)):
                msg = "Invalid rolling drawdown history entry types"
                raise ValueError(msg)
            parsed_ts = _ensure_aware_utc(datetime.fromisoformat(raw_ts))
            restored.append((parsed_ts, float(raw_eq)))
        self._history = restored

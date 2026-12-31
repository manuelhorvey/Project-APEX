"""Per-strategy kill switch and Section 9 operational circuit breakers."""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from apex.risk import KillSwitch
from apex.scalping.types import CircuitBreakerStatus, StrategyHealthRecord

__all__ = [
    "CircuitBreakerMonitor",
    "StrategyKillSwitch",
    "StrategyKillSwitchConfig",
]


@dataclass(frozen=True, slots=True)
class StrategyKillSwitchConfig:
    """Automatic suspension rules for deteriorating scalping strategies."""

    max_consecutive_losses: int = 4
    rolling_window: int = 12
    min_trades_for_expectancy_check: int = 8
    min_rolling_expectancy_usd: float = 0.0
    max_strategy_drawdown_usd: float = 25.0


class StrategyKillSwitch:
    """Tracks per-strategy live/shadow outcomes and suspends decaying strategies."""

    def __init__(
        self,
        config: StrategyKillSwitchConfig | None = None,
        *,
        risk_kill_switch: KillSwitch | None = None,
    ) -> None:
        self._cfg = config if config is not None else StrategyKillSwitchConfig()
        self._risk_ks = risk_kill_switch
        self._pnls: dict[str, deque[float]] = {}
        self._total_trades: dict[str, int] = {}
        self._wins: dict[str, int] = {}
        self._net_pnl: dict[str, float] = {}
        self._peak_pnl: dict[str, float] = {}
        self._max_dd: dict[str, float] = {}
        self._consec_losses: dict[str, int] = {}
        self._suspended: dict[str, str] = {}

    def record_trade(
        self, strategy_id: str, net_pnl_usd: float
    ) -> StrategyHealthRecord:
        """Record a closed trade outcome and trip per-strategy suspension if needed."""
        window = self._pnls.setdefault(
            strategy_id, deque(maxlen=self._cfg.rolling_window)
        )
        window.append(net_pnl_usd)
        self._total_trades[strategy_id] = self._total_trades.get(strategy_id, 0) + 1
        if net_pnl_usd > 0.0:
            self._wins[strategy_id] = self._wins.get(strategy_id, 0) + 1
            self._consec_losses[strategy_id] = 0
        else:
            self._consec_losses[strategy_id] = (
                self._consec_losses.get(strategy_id, 0) + 1
            )

        cum = self._net_pnl.get(strategy_id, 0.0) + net_pnl_usd
        self._net_pnl[strategy_id] = cum
        peak = max(self._peak_pnl.get(strategy_id, 0.0), cum)
        self._peak_pnl[strategy_id] = peak
        dd = max(self._max_dd.get(strategy_id, 0.0), peak - cum)
        self._max_dd[strategy_id] = dd

        rolling_exp = sum(window) / len(window)
        reason = self._suspended.get(strategy_id, "")
        if not reason:
            if self._consec_losses[strategy_id] >= self._cfg.max_consecutive_losses:
                reason = (
                    f"CONSECUTIVE_LOSSES_LIMIT({self._consec_losses[strategy_id]}"
                    f">={self._cfg.max_consecutive_losses})"
                )
            elif dd >= self._cfg.max_strategy_drawdown_usd:
                reason = (
                    f"STRATEGY_DRAWDOWN_LIMIT({dd:.2f}"
                    f">={self._cfg.max_strategy_drawdown_usd:.2f})"
                )
            elif (
                len(window) >= self._cfg.min_trades_for_expectancy_check
                and rolling_exp < self._cfg.min_rolling_expectancy_usd
            ):
                reason = (
                    f"NEGATIVE_ROLLING_EXPECTANCY({rolling_exp:.4f}"
                    f"<{self._cfg.min_rolling_expectancy_usd:.4f})"
                )

            if reason:
                self._suspended[strategy_id] = reason
                if self._risk_ks is not None:
                    self._risk_ks.suspend_strategy(strategy_id, reason)

        return self.health(strategy_id)

    def is_suspended(self, strategy_id: str) -> bool:
        """Return True if strategy_id is suspended locally or in risk kill switch."""
        if strategy_id in self._suspended:
            return True
        if self._risk_ks is not None:
            return strategy_id in self._risk_ks.status().suspended_strategies
        return False

    def suspension_reason(self, strategy_id: str) -> str:
        """Return the suspension reason for strategy_id, or empty string."""
        return self._suspended.get(strategy_id, "")

    def health(self, strategy_id: str) -> StrategyHealthRecord:
        """Return current health snapshot for strategy_id."""
        window = self._pnls.get(strategy_id)
        rolling_exp = (sum(window) / len(window)) if window else 0.0
        return StrategyHealthRecord(
            strategy_id=strategy_id,
            trades=self._total_trades.get(strategy_id, 0),
            wins=self._wins.get(strategy_id, 0),
            net_pnl_usd=round(self._net_pnl.get(strategy_id, 0.0), 4),
            consecutive_losses=self._consec_losses.get(strategy_id, 0),
            rolling_expectancy_usd=round(rolling_exp, 4),
            max_drawdown_usd=round(self._max_dd.get(strategy_id, 0.0), 4),
            suspended=self.is_suspended(strategy_id),
            suspension_reason=self._suspended.get(strategy_id, ""),
        )

    def all_health(self) -> Mapping[str, StrategyHealthRecord]:
        """Return health records for all tracked strategies."""
        ids = set(self._total_trades) | set(self._suspended)
        return {sid: self.health(sid) for sid in sorted(ids)}


class CircuitBreakerMonitor:
    """Evaluates Section 9 operational circuit breakers before permitting entries."""

    def evaluate(
        self,
        *,
        mt5_connected: bool,
        feed_stale: bool,
        spread_abnormal: bool,
        latency_excessive: bool,
        reconciliation_discrepancy: bool,
        position_sizing_unverified: bool,
        protective_stops_unconfirmed: bool,
        daily_risk_limit_reached: bool,
        abnormal_drawdown: bool,
        agent_infrastructure_healthy: bool,
        now: datetime | None = None,
    ) -> CircuitBreakerStatus:
        """Return active=True with all triggered reasons whenever any guard trips."""
        ts = now.astimezone(UTC) if now is not None else datetime.now(UTC)
        reasons: list[str] = []
        if not mt5_connected:
            reasons.append("CB_MT5_DISCONNECTED")
        if feed_stale:
            reasons.append("CB_STALE_FEED")
        if spread_abnormal:
            reasons.append("CB_SPREAD_EXPANSION")
        if latency_excessive:
            reasons.append("CB_EXCESSIVE_LATENCY")
        if reconciliation_discrepancy:
            reasons.append("CB_RECONCILIATION_DISCREPANCY")
        if position_sizing_unverified:
            reasons.append("CB_POSITION_SIZING_UNVERIFIED")
        if protective_stops_unconfirmed:
            reasons.append("CB_PROTECTIVE_STOP_UNCONFIRMED")
        if daily_risk_limit_reached:
            reasons.append("CB_DAILY_RISK_LIMIT_REACHED")
        if abnormal_drawdown:
            reasons.append("CB_ABNORMAL_DRAWDOWN")
        if not agent_infrastructure_healthy:
            reasons.append("CB_AGENT_INFRASTRUCTURE_FAILURE")
        return CircuitBreakerStatus(
            active=len(reasons) > 0,
            reasons=tuple(reasons),
            checked_at=ts,
        )

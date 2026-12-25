"""Forecast-band drift monitoring with the pre-registered alarm/disable rules.

Ports research/live/src/apexlive/monitor.py and monitor_candidates.py and applies
the rules pre-registered in research/live/forecasts/shadow_candidates_p1_p3_forecast.md
("Alarm and Disable Conditions") and T09_btc_cent_forecast.md ("Alarm Rules"):

- Horizon: 30d bands while < 45 days elapsed, 60d from 45 to < 75, 90d from 75.
- DRAWDOWN_BREACH (CRITICAL): realised max DD since start > horizon max_dd p95
  -> disable new entries pending review.
- RETURN_DEGRADATION (WARN): after >= 30 days, return < horizon return p05 -> flag;
  if still below p05 at the 60d/90d horizon check (RETURN_DEGRADATION_PERSISTENT)
  -> disable pending review.
- TRADE_FREQ_ANOMALY (WARN): after >= 30 days, closed trades outside [p05, p95]
  -> flag; disable if caused by an implementation or feed difference.
- WIN_RATE_ANOMALY (INFO): after >= 30 days and >= 10 trades, win rate outside
  [p05, p95] -> record only.
- ROLLING_DD_BREAKER / OWNER_DAILY_LIMIT (RISK): reported only; enforcement
  belongs to the independent risk authority.
- FEED_STALENESS (CRITICAL): no closed bar within 2.5x the bar duration (unless a
  weekend/holiday closure explains it) -> suspend decisions for the feed.
- LEDGER_INVALID (CRITICAL): hash-chain verification fails -> stop and disable.

Suspensions are requested through the narrow SuspensionSink protocol; this module
never imports risk-engine internals.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from apex.monitoring.interfaces import ForecastBand
from apex.monitoring.ledger import read_ledger_records, verify_ledger_file
from apex.observability import (
    AlertDispatcher,
    AlertEvent,
    AlertSeverity,
    MetricsRegistry,
    get_logger,
)

__all__ = [
    "CRYPTO_24_7_SYMBOLS",
    "TIMEFRAME_SECONDS",
    "AlarmSeverity",
    "DriftAction",
    "DriftAlarm",
    "DriftReport",
    "ForecastBandDriftMonitor",
    "MetricComparison",
    "ObservedPerformance",
    "SuspensionSink",
    "apply_drift_actions",
    "fx_market_closed",
    "load_forecast_bands",
    "observed_from_ledger",
    "select_horizon",
]

_logger = get_logger("apex.monitoring.drift")

TIMEFRAME_SECONDS: Mapping[str, int] = {
    "M15": 15 * 60,
    "H1": 60 * 60,
    "H4": 4 * 60 * 60,
    "D1": 24 * 60 * 60,
}
CRYPTO_24_7_SYMBOLS = frozenset({"BTCUSD", "ETHUSD", "BTCUSDT", "ETHUSDT"})

ACTIONS: Mapping[str, str] = {
    "DRAWDOWN_BREACH": (
        "Disable new entries for this candidate/portfolio pending review."
    ),
    "RETURN_DEGRADATION": (
        "Flag. If still below p05 at the next horizon check (60d/90d), disable "
        "pending review."
    ),
    "RETURN_DEGRADATION_PERSISTENT": "Disable the candidate pending review.",
    "TRADE_FREQ_ANOMALY": (
        "Flag and check the live implementation matches the registered code/params; "
        "disable if the mismatch is caused by an implementation or feed difference."
    ),
    "WIN_RATE_ANOMALY": "Record only; not a disable trigger on its own.",
    "ROLLING_DD_BREAKER": "Halt new entries until the rolling drawdown recovers.",
    "OWNER_DAILY_LIMIT": (
        "Halt new entries for the rest of the trading day (owner limit)."
    ),
    "FEED_STALENESS": "Suspend decisions for the affected feed until it recovers.",
    "LEDGER_INVALID": "Stop the shadow run for that ledger and investigate.",
}

DISABLE_CODES = frozenset(
    {"DRAWDOWN_BREACH", "RETURN_DEGRADATION_PERSISTENT", "LEDGER_INVALID"}
)


class AlarmSeverity(StrEnum):
    """Severity levels used by the pre-registered alarm table."""

    INFO = "INFO"
    WARN = "WARN"
    RISK = "RISK"
    CRITICAL = "CRITICAL"


class DriftAction(StrEnum):
    """Recommended operational action for a strategy."""

    NONE = "NONE"
    FLAG = "FLAG"
    SUSPEND = "SUSPEND"
    DISABLE = "DISABLE"


class SuspensionSink(Protocol):
    """Narrow interface for requesting per-strategy suspension of new entries.

    Implemented by adapters over the risk authority's kill switch; monitoring
    depends only on this protocol.
    """

    def suspend_strategy(self, strategy_id: str, reason: str) -> None:
        """Suspend new entries for strategy_id (idempotent)."""
        ...


@dataclass(frozen=True, slots=True)
class ObservedPerformance:
    """Realised live/shadow performance of one strategy since its start."""

    strategy_id: str
    elapsed_days: float
    return_pct: float
    max_dd_pct: float
    trade_count: int
    win_rate_pct: float | None
    ledger_valid: bool = True
    ledger_error: str | None = None
    decision_count: int = 0
    latest_bar_age_seconds: float | None = None
    market_closed: bool = False
    rolling_5d_dd_pct: float = 0.0
    rolling_20d_dd_pct: float = 0.0
    daily_dd_pct: float = 0.0
    implementation_mismatch: bool = False


@dataclass(frozen=True, slots=True)
class DriftAlarm:
    """One alarm raised by the drift monitor."""

    code: str
    severity: AlarmSeverity
    message: str
    action: str = ""


@dataclass(frozen=True, slots=True)
class MetricComparison:
    """Observed metric against its forecast band."""

    metric: str
    actual: float
    p05: float
    p50: float
    p95: float
    status: str


@dataclass(frozen=True, slots=True)
class DriftReport:
    """Drift evaluation for one strategy."""

    strategy_id: str
    horizon: str
    elapsed_days: float
    alarms: tuple[DriftAlarm, ...]
    recommended_action: DriftAction
    comparisons: tuple[MetricComparison, ...] = field(default=())


def select_horizon(elapsed_days: float) -> str:
    """Pre-registered horizon selection: 30d (<45d), 60d (<75d), else 90d."""
    if elapsed_days < 45.0:
        return "30d"
    if elapsed_days < 75.0:
        return "60d"
    return "90d"


def fx_market_closed(
    last_close: datetime,
    now: datetime,
    *,
    symbol: str = "",
    feed_alive: bool | None = None,
) -> bool:
    """Port of apexlive.monitor._fx_market_closed (weekend/holiday closure only)."""
    if symbol.upper() in CRYPTO_24_7_SYMBOLS:
        return False
    if feed_alive is False:
        return False
    wd = now.weekday()
    if wd == 5 or (wd == 6 and now.hour < 23) or (wd == 4 and now.hour >= 22):
        return (
            now - last_close
        ).total_seconds() < 3.2 * 86400 and last_close.weekday() in (
            3,
            4,
        )
    holiday_today = (now.month, now.day) in ((12, 25), (1, 1))
    holiday_last = (last_close.month, last_close.day) in (
        (12, 24),
        (12, 25),
        (12, 31),
        (1, 1),
    )
    recent = (now - last_close).total_seconds() < 2.5 * 86400
    return (
        recent
        and holiday_last
        and (holiday_today or (now.month, now.day) in ((12, 26), (1, 2)))
    )


def load_forecast_bands(
    paths: Sequence[Path],
) -> dict[str, dict[str, dict[str, dict[str, float]]]]:
    """Load pre-registered forecast JSONs: {config_id: {horizon: {metric: band}}}."""
    out: dict[str, dict[str, dict[str, dict[str, float]]]] = {}
    for p in paths:
        data = json.loads(Path(p).read_text(encoding="utf-8"))
        for cid, cfg in data.get("configs", {}).items():
            horizons = cfg.get("horizons", {})
            out[str(cid)] = {
                str(h): {
                    str(m): {str(k): float(v) for k, v in band.items()}
                    for m, band in metrics.items()
                }
                for h, metrics in horizons.items()
            }
    return out


def _parse_utc(value: object) -> datetime:
    return datetime.fromisoformat(str(value)).astimezone(UTC)


def observed_from_ledger(
    ledger_path: Path,
    strategy_id: str,
    *,
    initial_equity_usd: float = 500.0,
    timeframe: str = "H4",
    now_utc: datetime | None = None,
    feed_alive: bool | None = None,
) -> ObservedPerformance:
    """Compute realised metrics from a shadow ledger as apexlive.monitor does."""
    now = (now_utc or datetime.now(UTC)).astimezone(UTC)
    ver = verify_ledger_file(ledger_path)
    if not ver.valid:
        return ObservedPerformance(
            strategy_id=strategy_id,
            elapsed_days=0.0,
            return_pct=0.0,
            max_dd_pct=0.0,
            trade_count=0,
            win_rate_pct=None,
            ledger_valid=False,
            ledger_error=ver.error,
            decision_count=ver.decision_count,
        )
    records = read_ledger_records(ledger_path)
    decisions = [r for r in records if r.get("record_type") == "decision"]
    if not decisions:
        return ObservedPerformance(
            strategy_id=strategy_id,
            elapsed_days=0.0,
            return_pct=0.0,
            max_dd_pct=0.0,
            trade_count=0,
            win_rate_pct=None,
            decision_count=0,
        )
    first_bar = _parse_utc(decisions[0]["bar_open_time_utc"])
    last_close = _parse_utc(decisions[-1]["bar_close_time_utc"])
    elapsed_days = max(0.0, (last_close - first_bar).total_seconds() / 86400.0)
    age_s = max(0.0, (now - last_close).total_seconds())

    peak = initial_equity_usd
    max_dd = 0.0
    trades = 0
    wins = 0
    for d in decisions:
        eq = float(d["equity_usd"])
        peak = max(peak, eq)
        if peak > 0.0:
            max_dd = max(max_dd, (peak - eq) / peak * 100.0)
        for tr in d.get("closed_trades", []):
            trades += 1
            if float(tr.get("net_pnl_usd", 0.0)) > 0.0:
                wins += 1
    latest = decisions[-1]
    latest_eq = float(latest["equity_usd"])
    ret = (
        (latest_eq / initial_equity_usd - 1.0) * 100.0
        if initial_equity_usd > 0
        else 0.0
    )
    symbol = str(records[0].get("symbol", "")).upper() if records else ""
    threshold = 2.5 * TIMEFRAME_SECONDS.get(timeframe.upper(), 4 * 3600)
    closed = age_s > threshold and fx_market_closed(
        last_close, now, symbol=symbol, feed_alive=feed_alive
    )
    return ObservedPerformance(
        strategy_id=strategy_id,
        elapsed_days=elapsed_days,
        return_pct=ret,
        max_dd_pct=max_dd,
        trade_count=trades,
        win_rate_pct=(wins / trades * 100.0) if trades else None,
        decision_count=len(decisions),
        latest_bar_age_seconds=age_s if age_s > threshold else None,
        market_closed=closed,
        rolling_5d_dd_pct=float(latest.get("rolling_5d_dd_pct", 0.0)),
        rolling_20d_dd_pct=float(latest.get("rolling_20d_dd_pct", 0.0)),
        daily_dd_pct=float(latest.get("daily_dd_pct", 0.0)),
    )


def _compare(
    metric: str,
    actual: float,
    band: Mapping[str, float],
    *,
    require_min_days: bool,
    elapsed_days: float,
) -> MetricComparison:
    p05, p95 = float(band["p05"]), float(band["p95"])
    if require_min_days and elapsed_days < 30.0:
        status = "EARLY_WINDOW"
    elif actual < p05:
        status = "BELOW_P05"
    elif actual > p95:
        status = "ABOVE_P95"
    else:
        status = "INSIDE"
    return MetricComparison(
        metric=metric,
        actual=round(actual, 4),
        p05=p05,
        p50=float(band["p50"]),
        p95=p95,
        status=status,
    )


class ForecastBandDriftMonitor:
    """DriftMonitor implementation applying the pre-registered alarm/disable rules."""

    def __init__(
        self,
        bands: Mapping[str, Mapping[str, Mapping[str, Mapping[str, float]]]],
        *,
        breaker_windows: Mapping[str, Sequence[tuple[int, float]]] | None = None,
        metrics: MetricsRegistry | None = None,
        alerts: AlertDispatcher | None = None,
    ) -> None:
        self._bands = bands
        self._breakers = dict(
            breaker_windows
            if breaker_windows is not None
            else {
                "PORTFOLIO_EQW_M6": ((5, 0.04), (20, 0.06)),
                "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20": ((20, 0.06),),
            }
        )
        self._metrics = metrics
        self._alerts = alerts

    def evaluate(self, band: ForecastBand, observed_value: float) -> bool:
        """Return True if observed_value lies within [lower_bound, upper_bound]."""
        return band.lower_bound <= observed_value <= band.upper_bound

    def bands_for(
        self, strategy_id: str, horizon: str
    ) -> Mapping[str, Mapping[str, float]]:
        """Return the metric bands for a strategy at a horizon."""
        return self._bands[strategy_id][horizon]

    def assess(self, obs: ObservedPerformance) -> DriftReport:
        """Evaluate one strategy's realised performance against its forecast bands."""
        alarms: list[DriftAlarm] = []

        def add(code: str, sev: AlarmSeverity, msg: str) -> None:
            alarms.append(DriftAlarm(code, sev, msg, ACTIONS.get(code, "")))

        if not obs.ledger_valid:
            add(
                "LEDGER_INVALID",
                AlarmSeverity.CRITICAL,
                f"Hash-chain verification failed: {obs.ledger_error}",
            )
            return self._finish(obs, "30d", alarms, ())

        horizon = select_horizon(obs.elapsed_days)
        hb = self._bands[obs.strategy_id][horizon]
        comparisons: list[MetricComparison] = [
            _compare(
                "return_pct",
                obs.return_pct,
                hb["return_pct"],
                require_min_days=True,
                elapsed_days=obs.elapsed_days,
            ),
            _compare(
                "max_dd_pct",
                obs.max_dd_pct,
                hb["max_dd_pct"],
                require_min_days=False,
                elapsed_days=obs.elapsed_days,
            ),
            _compare(
                "trade_count",
                float(obs.trade_count),
                hb["trade_count"],
                require_min_days=True,
                elapsed_days=obs.elapsed_days,
            ),
        ]
        if obs.win_rate_pct is not None:
            comparisons.append(
                _compare(
                    "win_rate_pct",
                    obs.win_rate_pct,
                    hb["win_rate_pct"],
                    require_min_days=True,
                    elapsed_days=obs.elapsed_days,
                )
            )

        if obs.decision_count == 0:
            alarms.append(
                DriftAlarm(
                    "NO_DECISIONS_YET",
                    AlarmSeverity.WARN,
                    "Ledger has header only; no closed-bar decisions logged yet.",
                )
            )
        if obs.latest_bar_age_seconds is not None:
            if obs.market_closed:
                alarms.append(
                    DriftAlarm(
                        "MARKET_CLOSED",
                        AlarmSeverity.WARN,
                        "Latest bar is stale, but the FX/metals market is closed.",
                    )
                )
            else:
                add(
                    "FEED_STALENESS",
                    AlarmSeverity.CRITICAL,
                    f"Latest closed bar {obs.latest_bar_age_seconds / 3600.0:.1f}h old",
                )

        dd_p95 = float(hb["max_dd_pct"]["p95"])
        if obs.max_dd_pct > dd_p95:
            add(
                "DRAWDOWN_BREACH",
                AlarmSeverity.CRITICAL,
                f"Realized max DD {obs.max_dd_pct:.2f}% exceeds {horizon} p95 "
                f"({dd_p95:.2f}%).",
            )

        return_degraded = False
        if obs.elapsed_days >= 30.0:
            ret_p05 = float(hb["return_pct"]["p05"])
            if obs.return_pct < ret_p05:
                return_degraded = True
                add(
                    "RETURN_DEGRADATION",
                    AlarmSeverity.WARN,
                    f"Realized return {obs.return_pct:.2f}% is below {horizon} p05 "
                    f"({ret_p05:.2f}%).",
                )
            tc_p05 = float(hb["trade_count"]["p05"])
            tc_p95 = float(hb["trade_count"]["p95"])
            if obs.trade_count < tc_p05 or obs.trade_count > tc_p95:
                add(
                    "TRADE_FREQ_ANOMALY",
                    AlarmSeverity.WARN,
                    f"Realized trades ({obs.trade_count}) outside {horizon} "
                    f"[{tc_p05:.1f}, {tc_p95:.1f}].",
                )
        if (
            obs.elapsed_days >= 30.0
            and obs.trade_count >= 10
            and obs.win_rate_pct is not None
            and "win_rate_pct" in hb
        ):
            wr = hb["win_rate_pct"]
            if obs.win_rate_pct < wr["p05"] or obs.win_rate_pct > wr["p95"]:
                add(
                    "WIN_RATE_ANOMALY",
                    AlarmSeverity.INFO,
                    f"Win rate {obs.win_rate_pct:.1f}% outside {horizon} "
                    f"[{wr['p05']:.1f}, {wr['p95']:.1f}].",
                )
        for days, lim in self._breakers.get(obs.strategy_id, ()):
            dd = obs.rolling_5d_dd_pct if days == 5 else obs.rolling_20d_dd_pct
            if dd >= lim:
                add(
                    "ROLLING_DD_BREAKER",
                    AlarmSeverity.RISK,
                    f"Rolling {days}d drawdown {dd:.2%} >= {lim:.0%}.",
                )
        if obs.daily_dd_pct >= 0.025:
            add(
                "OWNER_DAILY_LIMIT",
                AlarmSeverity.RISK,
                f"Daily drawdown {obs.daily_dd_pct:.2%} >= 2.5%.",
            )
        if return_degraded and horizon in ("60d", "90d"):
            add(
                "RETURN_DEGRADATION_PERSISTENT",
                AlarmSeverity.CRITICAL,
                f"Return still below p05 at {horizon} check: disable pending review.",
            )
        return self._finish(obs, horizon, alarms, tuple(comparisons))

    def _finish(
        self,
        obs: ObservedPerformance,
        horizon: str,
        alarms: list[DriftAlarm],
        comparisons: tuple[MetricComparison, ...],
    ) -> DriftReport:
        codes = {a.code for a in alarms}
        if codes & DISABLE_CODES or (
            "TRADE_FREQ_ANOMALY" in codes and obs.implementation_mismatch
        ):
            action = DriftAction.DISABLE
        elif "FEED_STALENESS" in codes:
            action = DriftAction.SUSPEND
        elif codes - {"MARKET_CLOSED", "NO_DECISIONS_YET"}:
            action = DriftAction.FLAG
        else:
            action = DriftAction.NONE
        if self._metrics is not None:
            self._metrics.inc(f"apex_drift_action_{action.value.lower()}_total")
        if self._alerts is not None and action in (
            DriftAction.DISABLE,
            DriftAction.SUSPEND,
        ):
            self._alerts.emit(
                AlertEvent(
                    code=f"DRIFT_{action.value}",
                    severity=AlertSeverity.CRITICAL,
                    message=f"{obs.strategy_id}: {sorted(codes)}",
                    source="apex.monitoring.drift",
                )
            )
        if action is not DriftAction.NONE:
            _logger.warning(
                "Drift %s for %s: %s", action.value, obs.strategy_id, sorted(codes)
            )
        return DriftReport(
            strategy_id=obs.strategy_id,
            horizon=horizon,
            elapsed_days=round(obs.elapsed_days, 3),
            alarms=tuple(alarms),
            recommended_action=action,
            comparisons=comparisons,
        )


def apply_drift_actions(
    reports: Sequence[DriftReport],
    sink: SuspensionSink,
) -> list[str]:
    """Request suspension for every strategy whose report recommends SUSPEND/DISABLE.

    Returns the strategy ids for which a suspension was requested. Resumption is
    never automatic: it requires an explicit manual operator action.
    """
    suspended: list[str] = []
    for rep in reports:
        if rep.recommended_action in (DriftAction.SUSPEND, DriftAction.DISABLE):
            codes = ",".join(sorted({a.code for a in rep.alarms}))
            sink.suspend_strategy(
                rep.strategy_id,
                (
                    f"drift monitor {rep.recommended_action.value} "
                    f"at {rep.horizon}: {codes}"
                ),
            )
            suspended.append(rep.strategy_id)
    return suspended


def forecast_band_from_mapping(
    strategy_id: str, horizon_days: int, metric: str, band: Mapping[str, Any]
) -> ForecastBand:
    """Build a ForecastBand (p05..p95) from a forecast JSON band mapping."""
    return ForecastBand(
        strategy_id=strategy_id,
        horizon_days=horizon_days,
        metric_name=metric,
        lower_bound=float(band["p05"]),
        upper_bound=float(band["p95"]),
    )

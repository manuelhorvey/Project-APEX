"""Health checks and service supervision (heartbeat, feeds, MT5 bridge read probe).

The supervisor only observes and recommends. It never places orders and never
talks to the MT5 bridge except through an injected read-only probe hook.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from apex.monitoring.interfaces import HealthCheckResult, HealthStatus
from apex.observability import (
    AlertDispatcher,
    AlertEvent,
    AlertSeverity,
    MetricsRegistry,
    get_logger,
)

__all__ = [
    "BridgeReadProbe",
    "FeedLivenessCheck",
    "HealthCheck",
    "HeartbeatCheck",
    "ShadowServiceSupervisor",
    "bridge_probe_check",
]

_logger = get_logger("apex.monitoring.supervisor")


class HealthCheck(Protocol):
    """A single health check producing a HealthCheckResult."""

    def __call__(self, now: datetime) -> HealthCheckResult:
        """Run the check at time now."""
        ...


class BridgeReadProbe(Protocol):
    """Read-only probe of the MT5 bridge (e.g. account_info / symbols read).

    Returns True when the bridge answers a read request within its timeout.
    Implementations must never call order functions.
    """

    def __call__(self) -> bool:
        """Return True if the bridge answered the read probe."""
        ...


def _parse_ts(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        ts = datetime.fromisoformat(value)
    except ValueError:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return ts.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class HeartbeatCheck:
    """Heartbeat staleness check against heartbeat.json."""

    path: Path
    stale_after_seconds: float = 600.0
    component: str = "shadow_heartbeat"

    def __call__(self, now: datetime) -> HealthCheckResult:
        """Check heartbeat freshness; missing or unreadable heartbeat is UNHEALTHY."""
        p = Path(self.path)
        if not p.exists():
            return HealthCheckResult(
                self.component, HealthStatus.UNHEALTHY, now, "heartbeat missing"
            )
        try:
            hb = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return HealthCheckResult(
                self.component,
                HealthStatus.UNHEALTHY,
                now,
                f"heartbeat unreadable: {exc}",
            )
        if not isinstance(hb, dict):
            return HealthCheckResult(
                self.component, HealthStatus.UNHEALTHY, now, "heartbeat not an object"
            )
        ts = _parse_ts(hb.get("updated_at_utc") or hb.get("timestamp_utc"))
        if ts is None:
            return HealthCheckResult(
                self.component,
                HealthStatus.UNHEALTHY,
                now,
                "heartbeat has no timestamp",
            )
        age = (now - ts).total_seconds()
        if age > self.stale_after_seconds:
            return HealthCheckResult(
                self.component,
                HealthStatus.UNHEALTHY,
                now,
                f"heartbeat stale: {age:.0f}s > {self.stale_after_seconds:.0f}s",
            )
        if age < -60.0:
            return HealthCheckResult(
                self.component,
                HealthStatus.DEGRADED,
                now,
                f"heartbeat timestamp is {-age:.0f}s in the future",
            )
        return HealthCheckResult(
            self.component, HealthStatus.HEALTHY, now, f"heartbeat age {age:.0f}s"
        )


@dataclass(frozen=True, slots=True)
class FeedLivenessCheck:
    """Feed liveness from heartbeat.json feed_health entries."""

    path: Path
    feeds: tuple[str, ...] = ("binance", "mt5")
    max_check_age_seconds: float = 900.0
    component: str = "feeds"

    def __call__(self, now: datetime) -> HealthCheckResult:
        """Report UNHEALTHY if any configured feed is not ok or its check is stale."""
        try:
            hb = json.loads(Path(self.path).read_text(encoding="utf-8"))
            health = hb.get("feed_health") or {}
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            return HealthCheckResult(
                self.component,
                HealthStatus.UNHEALTHY,
                now,
                f"feed health unreadable: {exc}",
            )
        problems: list[str] = []
        for feed in self.feeds:
            entry = health.get(feed) if isinstance(health, Mapping) else None
            if not isinstance(entry, Mapping):
                problems.append(f"{feed}: no health entry")
                continue
            if not bool(entry.get("ok", False)):
                problems.append(f"{feed}: not ok ({entry.get('detail', '')})")
                continue
            checked = _parse_ts(entry.get("checked_at_utc"))
            if checked is None:
                problems.append(f"{feed}: no checked_at_utc")
            elif (now - checked).total_seconds() > self.max_check_age_seconds:
                problems.append(f"{feed}: health check stale")
        if problems:
            return HealthCheckResult(
                self.component, HealthStatus.UNHEALTHY, now, "; ".join(problems)
            )
        return HealthCheckResult(
            self.component,
            HealthStatus.HEALTHY,
            now,
            f"feeds ok: {', '.join(self.feeds)}",
        )


def bridge_probe_check(
    probe: BridgeReadProbe, *, component: str = "mt5_bridge"
) -> HealthCheck:
    """Wrap a read-only bridge probe; probe exception or False means UNHEALTHY."""

    def check(now: datetime) -> HealthCheckResult:
        try:
            ok = bool(probe())
        except Exception as exc:
            return HealthCheckResult(
                component, HealthStatus.UNHEALTHY, now, f"bridge probe error: {exc}"
            )
        if not ok:
            return HealthCheckResult(
                component,
                HealthStatus.UNHEALTHY,
                now,
                "bridge HUNG (listening but read probe failed)",
            )
        return HealthCheckResult(
            component, HealthStatus.HEALTHY, now, "bridge read probe OK"
        )

    return check


class ShadowServiceSupervisor:
    """Runs registered health checks and recommends controlled restarts."""

    def __init__(
        self,
        checks: Sequence[HealthCheck],
        *,
        restart: Callable[[str], bool] | None = None,
        metrics: MetricsRegistry | None = None,
        alerts: AlertDispatcher | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._checks = tuple(checks)
        self._restart = restart
        self._metrics = metrics
        self._alerts = alerts
        self._clock = clock or (lambda: datetime.now(UTC))

    def check_health(self) -> tuple[HealthCheckResult, ...]:
        """Run all checks; a check raising is reported UNHEALTHY (fail closed)."""
        now = self._clock()
        results: list[HealthCheckResult] = []
        for idx, chk in enumerate(self._checks):
            try:
                res = chk(now)
            except Exception as exc:
                res = HealthCheckResult(
                    f"check_{idx}", HealthStatus.UNHEALTHY, now, f"check raised: {exc}"
                )
            results.append(res)
            if self._metrics is not None:
                self._metrics.set_gauge(
                    f"apex_health_{res.component}",
                    {"HEALTHY": 1.0, "DEGRADED": 0.5, "UNHEALTHY": 0.0}[
                        res.status.value
                    ],
                )
            if res.status is HealthStatus.UNHEALTHY:
                _logger.error("Health %s UNHEALTHY: %s", res.component, res.detail)
                if self._alerts is not None:
                    self._alerts.emit(
                        AlertEvent(
                            code=f"HEALTH_{res.component.upper()}",
                            severity=AlertSeverity.CRITICAL,
                            message=res.detail,
                            source="apex.monitoring.supervisor",
                        )
                    )
        return tuple(results)

    def unhealthy_components(self) -> tuple[str, ...]:
        """Components currently UNHEALTHY."""
        return tuple(
            r.component
            for r in self.check_health()
            if r.status is HealthStatus.UNHEALTHY
        )

    def recover_unhealthy(self) -> dict[str, bool]:
        """Invoke the injected restart hook for each UNHEALTHY component."""
        outcome: dict[str, bool] = {}
        for comp in self.unhealthy_components():
            if self._restart is None:
                outcome[comp] = False
                continue
            try:
                outcome[comp] = bool(self._restart(comp))
            except Exception as exc:
                _logger.error("Restart of %s failed: %s", comp, exc)
                outcome[comp] = False
        return outcome

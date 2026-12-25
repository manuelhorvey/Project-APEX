"""Typed alert events and hook dispatch for operational monitoring."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Protocol

from apex.observability.correlation import get_correlation_id
from apex.observability.logging import get_logger

__all__ = [
    "AlertDispatcher",
    "AlertEvent",
    "AlertHook",
    "AlertSeverity",
    "LoggingAlertHook",
]


class AlertSeverity(StrEnum):
    """Severity level for operational alerts."""

    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True, slots=True)
class AlertEvent:
    """Structured alert emitted when a notable condition or failure occurs."""

    code: str
    severity: AlertSeverity
    message: str
    source: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(tz=UTC))
    correlation_id: str = field(default_factory=get_correlation_id)
    context: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({}))


class AlertHook(Protocol):
    """Protocol implemented by alert sinks (log, webhook, pager, etc.)."""

    def send(self, event: AlertEvent) -> None:
        """Deliver an alert event to the underlying sink."""
        ...


class LoggingAlertHook:
    """Default alert hook that logs structured alerts via `apex.observability`."""

    def __init__(self) -> None:
        self._logger = get_logger("apex.alerts")

    def send(self, event: AlertEvent) -> None:
        level_map = {
            AlertSeverity.INFO: 20,
            AlertSeverity.WARNING: 30,
            AlertSeverity.CRITICAL: 50,
        }
        self._logger.log(
            level_map[event.severity],
            "[%s] %s: %s",
            event.code,
            event.source,
            event.message,
            extra={"extra_fields": dict(event.context)},
        )


class AlertDispatcher:
    """Fan-out dispatcher delivering alert events to registered hooks."""

    def __init__(self, hooks: list[AlertHook] | None = None) -> None:
        self._hooks: list[AlertHook] = list(hooks) if hooks is not None else []

    def register(self, hook: AlertHook) -> None:
        """Register an additional alert hook."""
        self._hooks.append(hook)

    def emit(self, event: AlertEvent) -> int:
        """Dispatch `event` to all registered hooks; returns count delivered."""
        delivered = 0
        for hook in self._hooks:
            hook.send(event)
            delivered += 1
        return delivered

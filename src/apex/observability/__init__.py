"""Structured JSON logging, correlation IDs, metrics, and alert hooks."""

from __future__ import annotations

from apex.observability.alerts import (
    AlertDispatcher,
    AlertEvent,
    AlertHook,
    AlertSeverity,
    LoggingAlertHook,
)
from apex.observability.correlation import (
    correlation_context,
    get_correlation_id,
    set_correlation_id,
)
from apex.observability.logging import (
    REDACTED,
    SENSITIVE_KEY_FRAGMENTS,
    JsonFormatter,
    configure_logging,
    get_logger,
    redact_mapping,
)
from apex.observability.metrics import MetricsRegistry, MetricsSnapshot

__all__ = [
    "REDACTED",
    "SENSITIVE_KEY_FRAGMENTS",
    "AlertDispatcher",
    "AlertEvent",
    "AlertHook",
    "AlertSeverity",
    "JsonFormatter",
    "LoggingAlertHook",
    "MetricsRegistry",
    "MetricsSnapshot",
    "configure_logging",
    "correlation_context",
    "get_correlation_id",
    "get_logger",
    "redact_mapping",
    "set_correlation_id",
]

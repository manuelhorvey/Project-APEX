"""Structured JSON logging with automatic secret redaction."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any

from apex.observability.correlation import get_correlation_id

__all__ = [
    "REDACTED",
    "SENSITIVE_KEY_FRAGMENTS",
    "JsonFormatter",
    "configure_logging",
    "get_logger",
    "redact_mapping",
]

REDACTED = "[REDACTED]"
SENSITIVE_KEY_FRAGMENTS: tuple[str, ...] = (
    "password",
    "secret",
    "token",
    "api_key",
    "authorization",
)


def redact_mapping(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of `payload` with sensitive keys recursively redacted."""
    clean: dict[str, Any] = {}
    for key, value in payload.items():
        lowered = key.lower()
        if any(fragment in lowered for fragment in SENSITIVE_KEY_FRAGMENTS):
            clean[key] = REDACTED
        elif isinstance(value, dict):
            clean[key] = redact_mapping(value)
        else:
            clean[key] = value
    return clean


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON with correlation ID and redaction."""

    def __init__(self, service_name: str = "apex") -> None:
        super().__init__()
        self._service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "service": self._service_name,
            "logger": record.name,
            "message": record.getMessage(),
        }
        cid = get_correlation_id()
        if cid:
            entry["correlation_id"] = cid

        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            entry["fields"] = redact_mapping(extra)

        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)

        return json.dumps(entry, default=str, separators=(",", ":"))


def configure_logging(
    level: str = "INFO",
    *,
    json_logs: bool = True,
    service_name: str = "apex",
) -> logging.Logger:
    """Configure and return the root `apex` package logger."""
    logger = logging.getLogger("apex")
    logger.setLevel(level.upper())
    logger.handlers.clear()

    handler = logging.StreamHandler()
    if json_logs:
        handler.setFormatter(JsonFormatter(service_name=service_name))
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
        )
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def get_logger(name: str) -> logging.Logger:
    """Return a child logger scoped under the `apex` namespace."""
    if name == "apex" or name.startswith("apex."):
        return logging.getLogger(name)
    return logging.getLogger(f"apex.{name}")

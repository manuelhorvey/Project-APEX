"""Durable JSONL alert sink and status snapshot helpers for the demo runner."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any

from apex.observability import AlertDispatcher, AlertEvent, AlertSeverity

__all__ = [
    "DemoAlertSink",
    "atomic_write_json",
]


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Atomically write a JSON object to path using temp-file + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


class DemoAlertSink:
    """Appends structured operational alerts to a JSONL file and optional dispatcher."""

    def __init__(
        self,
        path: Path,
        *,
        dispatcher: AlertDispatcher | None = None,
    ) -> None:
        self._path = path
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._dispatcher = dispatcher

    @property
    def path(self) -> Path:
        """Return the durable alerts JSONL path."""
        return self._path

    def emit(
        self,
        *,
        category: str,
        severity: AlertSeverity,
        title: str,
        message: str,
        timestamp: datetime | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Persist one alert record and forward to the configured AlertDispatcher."""
        ts = (timestamp if timestamp is not None else datetime.now(UTC)).astimezone(UTC)
        record: dict[str, Any] = {
            "timestamp_utc": ts.isoformat(),
            "category": category,
            "severity": severity.value,
            "title": title,
            "message": message,
            "details": dict(details) if details is not None else {},
        }
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True, default=str) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        if self._dispatcher is not None:
            self._dispatcher.emit(
                AlertEvent(
                    code=category.upper(),
                    severity=severity,
                    message=f"{title}: {message}",
                    source="apex.runtime.demo_runner",
                    timestamp=ts,
                    context=MappingProxyType(dict(details or {})),
                )
            )
        return record

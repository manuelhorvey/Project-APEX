"""In-process metrics registry for counters, gauges, and histograms."""

from __future__ import annotations

from collections import defaultdict
from threading import Lock

__all__ = ["MetricsRegistry", "MetricsSnapshot"]


class MetricsSnapshot(dict[str, object]):
    """Serializable snapshot of all recorded metrics."""


class MetricsRegistry:
    """Thread-safe in-process registry for counters, gauges, and histograms."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._counters: dict[str, float] = defaultdict(float)
        self._gauges: dict[str, float] = {}
        self._histograms: dict[str, list[float]] = defaultdict(list)

    def inc(self, name: str, amount: float = 1.0) -> float:
        """Increment a monotonic counter and return its new value."""
        if amount < 0:
            msg = "Counter increment must be non-negative"
            raise ValueError(msg)
        with self._lock:
            self._counters[name] += amount
            return self._counters[name]

    def set_gauge(self, name: str, value: float) -> None:
        """Set a gauge to an absolute value."""
        with self._lock:
            self._gauges[name] = value

    def observe(self, name: str, value: float) -> None:
        """Record an observation in a named histogram."""
        with self._lock:
            self._histograms[name].append(value)

    def snapshot(self) -> MetricsSnapshot:
        """Return an immutable point-in-time snapshot of all metrics."""
        with self._lock:
            return MetricsSnapshot(
                counters=dict(self._counters),
                gauges=dict(self._gauges),
                histograms={k: list(v) for k, v in self._histograms.items()},
            )

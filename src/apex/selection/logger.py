"""Zero-authority challenger loggers (in-memory and append-only JSONL)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from apex.domain import GovernanceError
from apex.observability import MetricsRegistry, get_logger
from apex.selection.interfaces import ChallengerLogger, SelectionWeights

__all__ = [
    "InMemoryChallengerLogger",
    "JsonlChallengerLogger",
    "quarter_key",
]

LOGGER = get_logger("apex.selection.logger")


def quarter_key(ts: datetime) -> tuple[int, int]:
    """Return ``(year, quarter)`` in UTC for quarterly challenger logging."""
    utc = ts.astimezone(UTC)
    return utc.year, (utc.month - 1) // 3 + 1


def _enforce_zero_authority(weights: SelectionWeights) -> None:
    if weights.has_authority:
        msg = (
            f"ChallengerLogger refuses SelectionWeights with has_authority=True "
            f"(selector_id={weights.selector_id!r})"
        )
        raise GovernanceError(msg)


@dataclass(slots=True)
class InMemoryChallengerLogger(ChallengerLogger):
    """In-memory ``ChallengerLogger`` enforcing ``has_authority=False``."""

    metrics: MetricsRegistry | None = None
    _records: list[SelectionWeights] = field(default_factory=list, init=False)
    _logged_quarters: set[tuple[str, int, int]] = field(default_factory=set, init=False)

    @property
    def records(self) -> tuple[SelectionWeights, ...]:
        """Return all recorded challenger snapshots in append order."""
        return tuple(self._records)

    def record(self, weights: SelectionWeights) -> None:
        """Record a zero-authority challenger snapshot or raise ``GovernanceError``."""
        _enforce_zero_authority(weights)
        self._records.append(weights)
        yr, qtr = quarter_key(weights.timestamp)
        self._logged_quarters.add((weights.selector_id, yr, qtr))
        if self.metrics is not None:
            self.metrics.inc("apex.selection.challenger_records")
        LOGGER.info(
            "Recorded challenger selection snapshot",
            extra={
                "selector_id": weights.selector_id,
                "capital_authority": "none",
                "weights_count": len(weights.weights),
            },
        )

    def maybe_record_quarter(self, weights: SelectionWeights) -> bool:
        """Record ``weights`` at most once per ``(selector_id, year, quarter)``."""
        _enforce_zero_authority(weights)
        yr, qtr = quarter_key(weights.timestamp)
        key = (weights.selector_id, yr, qtr)
        if key in self._logged_quarters:
            return False
        self.record(weights)
        return True


@dataclass(slots=True)
class JsonlChallengerLogger(ChallengerLogger):
    """Append-only JSONL ``ChallengerLogger`` enforcing ``has_authority=False``."""

    path: Path
    metrics: MetricsRegistry | None = None

    def record(self, weights: SelectionWeights) -> None:
        """Append one zero-authority challenger JSON record to ``self.path``."""
        _enforce_zero_authority(weights)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        yr, qtr = quarter_key(weights.timestamp)
        payload = {
            "selector_id": weights.selector_id,
            "timestamp_utc": weights.timestamp.astimezone(UTC).isoformat(),
            "quarter": [yr, qtr],
            "capital_authority": "none",
            "has_authority": False,
            "weights": {
                k: round(float(v), 6) for k, v in sorted(weights.weights.items())
            },
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, sort_keys=True) + "\n")
        if self.metrics is not None:
            self.metrics.inc("apex.selection.challenger_records")
        LOGGER.info(
            "Appended challenger snapshot to JSONL",
            extra={
                "selector_id": weights.selector_id,
                "path": str(self.path),
            },
        )

    def read_records(self) -> list[dict[str, object]]:
        """Read all persisted JSONL challenger records."""
        if not self.path.is_file():
            return []
        out: list[dict[str, object]] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                parsed = json.loads(line)
                if isinstance(parsed, dict):
                    out.append(parsed)
        return out

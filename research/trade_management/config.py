"""Runtime configuration for one 162-run study execution."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from research.trade_management.hashes import sha256_json

OOS_START_DEFAULT = datetime(2025, 1, 1, tzinfo=UTC)
MIN_GATE_TRADES = 30
INITIAL_EQUITY = 10_000.0
RISK_FRACTION = 0.01
DEFAULT_LOTS = 0.10
FIXED_TRAIL_STOP_MULT = 1.0
STUDY_HARNESS_VERSION = "1.1.0"


@dataclass(frozen=True, slots=True)
class StudyConfig:
    """CLI-selected execution options recorded in every checkpoint."""

    mode: str = "synthetic"
    data_dir: Path | None = None
    fixture_path: Path | None = None
    start_date: datetime | None = None
    end_date: datetime | None = None
    trim_to_true_resolution: bool = True
    contract_specs_path: Path | None = None
    cost_profile: str = "realistic"
    oos_start: datetime = OOS_START_DEFAULT

    def to_payload(self) -> dict[str, Any]:
        """Return a JSON-serialisable configuration snapshot."""
        return {
            "mode": self.mode,
            "data_dir": None if self.data_dir is None else str(self.data_dir),
            "fixture_path": (
                None if self.fixture_path is None else str(self.fixture_path)
            ),
            "start_date": (
                None if self.start_date is None else self.start_date.isoformat()
            ),
            "end_date": None if self.end_date is None else self.end_date.isoformat(),
            "trim_to_true_resolution": self.trim_to_true_resolution,
            "contract_specs_path": (
                None
                if self.contract_specs_path is None
                else str(self.contract_specs_path)
            ),
            "cost_profile": self.cost_profile,
            "oos_start": self.oos_start.isoformat(),
            "min_gate_trades": MIN_GATE_TRADES,
            "initial_equity": INITIAL_EQUITY,
            "risk_fraction": RISK_FRACTION,
            "default_lots": DEFAULT_LOTS,
            "fixed_trail_stop_mult": FIXED_TRAIL_STOP_MULT,
            "harness_version": STUDY_HARNESS_VERSION,
        }

    def sha256(self) -> str:
        """Return the SHA-256 digest of the configuration snapshot."""
        return sha256_json(self.to_payload())


def parse_cli_datetime(value: str | None) -> datetime | None:
    """Parse an ISO date or datetime into timezone-aware UTC."""
    if value is None or value == "":
        return None
    text = value.strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        parsed = datetime.fromisoformat(text).replace(tzinfo=UTC)
        return parsed
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)

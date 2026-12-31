"""Versioned, SHA-256-verified evidence registry for QuantitativeValidationAgent."""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from apex.scalping.types import StrategyEvidence

__all__ = [
    "DEFAULT_EVIDENCE_REGISTRY_PATH",
    "SUPPORTED_REGISTRY_SCHEMA_VERSION",
    "EvidenceRegistry",
    "EvidenceRegistryError",
    "compute_registry_sha256",
    "load_evidence_registry",
]

SUPPORTED_REGISTRY_SCHEMA_VERSION = "1.0.0"
DEFAULT_EVIDENCE_REGISTRY_PATH = Path("research/scalping/evidence_registry.json")

MIN_OOS_TRADES = 30
MIN_DSR = 0.95
MAX_PBO = 0.50
MIN_LOT_FEASIBILITY_PCT = 50.0


class EvidenceRegistryError(ValueError):
    """Raised when an evidence registry file is missing, malformed, or tampered."""


@dataclass(frozen=True, slots=True)
class EvidenceRegistry:
    """Immutable, hash-verified snapshot of walk-forward approved scalping pairs."""

    schema_version: str
    generated_at_utc: str
    results_sha256: str
    registry_sha256: str
    n_trials_study: int
    n_trials_cumulative: int
    total_pairs_evaluated: int
    evidence_by_key: Mapping[tuple[str, str], StrategyEvidence]

    def get(self, strategy_id: str, symbol: str) -> StrategyEvidence | None:
        """Return verified StrategyEvidence for (strategy_id, symbol), or None."""
        return self.evidence_by_key.get((strategy_id, symbol))

    def is_approved(self, strategy_id: str, symbol: str) -> bool:
        """Return True only when (strategy_id, symbol) is present and valid."""
        ev = self.get(strategy_id, symbol)
        return ev is not None and ev.is_statistically_valid

    @property
    def approved_pairs(self) -> tuple[tuple[str, str], ...]:
        """Sorted tuple of approved (strategy_id, symbol) pairs."""
        return tuple(sorted(self.evidence_by_key.keys()))


def compute_registry_sha256(payload: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 over registry payload excluding registry_sha256."""
    without_hash = {k: v for k, v in payload.items() if k != "registry_sha256"}
    canonical = json.dumps(
        without_hash,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _parse_approved_entry(
    entry: Mapping[str, Any],
    *,
    trials_evaluated: int,
) -> StrategyEvidence | None:
    """Validate one registry entry against all pre-registered pass criteria."""
    try:
        strategy_id = str(entry["strategy_id"])
        symbol = str(entry["symbol"])
        oos_trades = int(entry["oos_trades"])
        oos_win_rate = float(entry["oos_win_rate"])
        oos_profit_factor = float(entry["oos_profit_factor"])
        dsr = float(entry["deflated_sharpe_ratio"])
        net_exp_usd = float(entry["net_expectancy_usd"])
        net_exp_r = float(entry.get("net_expectancy_r", 0.0))
        pbo = float(entry.get("pbo", 1.0))
        feas_pct = float(entry.get("min_lot_feasibility_pct", 0.0))
    except (KeyError, TypeError, ValueError) as exc:
        msg = f"Malformed evidence registry entry: {exc}"
        raise EvidenceRegistryError(msg) from exc

    if (
        oos_trades < MIN_OOS_TRADES
        or dsr < MIN_DSR
        or oos_profit_factor <= 1.0
        or net_exp_usd <= 0.0
        or net_exp_r <= 0.0
        or not (0.0 < oos_win_rate < 1.0)
        or pbo >= MAX_PBO
        or feas_pct < MIN_LOT_FEASIBILITY_PCT
    ):
        return None

    ev = StrategyEvidence(
        strategy_id=strategy_id,
        symbol=symbol,
        oos_trades=oos_trades,
        oos_win_rate=oos_win_rate,
        oos_profit_factor=oos_profit_factor,
        deflated_sharpe_ratio=dsr,
        net_expectancy_usd=net_exp_usd,
        trials_evaluated=trials_evaluated,
        min_oos_trades=MIN_OOS_TRADES,
        min_dsr=MIN_DSR,
    )
    return ev if ev.is_statistically_valid else None


def load_evidence_registry(
    path: Path | str = DEFAULT_EVIDENCE_REGISTRY_PATH,
    *,
    verify_hash: bool = True,
) -> EvidenceRegistry:
    """Load and SHA-256-verify a versioned scalping evidence registry JSON file."""
    reg_path = Path(path)
    if not reg_path.exists():
        msg = f"Evidence registry file not found: {reg_path}"
        raise EvidenceRegistryError(msg)

    try:
        raw = json.loads(reg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        msg = f"Failed to parse evidence registry JSON at {reg_path}: {exc}"
        raise EvidenceRegistryError(msg) from exc

    if not isinstance(raw, dict):
        msg = "Evidence registry root must be a JSON object"
        raise EvidenceRegistryError(msg)

    schema_version = raw.get("schema_version")
    if schema_version != SUPPORTED_REGISTRY_SCHEMA_VERSION:
        msg = (
            f"Unsupported evidence registry schema_version {schema_version!r}; "
            f"expected {SUPPORTED_REGISTRY_SCHEMA_VERSION!r}"
        )
        raise EvidenceRegistryError(msg)

    declared_hash = raw.get("registry_sha256")
    if not isinstance(declared_hash, str) or len(declared_hash) != 64:
        msg = "Evidence registry missing valid 64-char hex registry_sha256"
        raise EvidenceRegistryError(msg)

    expected_hash = compute_registry_sha256(raw)
    if verify_hash and not hmac.compare_digest(declared_hash, expected_hash):
        msg = (
            "Evidence registry SHA-256 integrity check failed "
            f"(declared={declared_hash[:16]}..., computed={expected_hash[:16]}...)"
        )
        raise EvidenceRegistryError(msg)

    approved_raw = raw.get("approved_evidence")
    if not isinstance(approved_raw, list):
        msg = "Evidence registry 'approved_evidence' must be a list"
        raise EvidenceRegistryError(msg)

    try:
        generated_at_utc = str(raw["generated_at_utc"])
        results_sha256 = str(raw["results_sha256"])
        n_trials_study = int(raw["n_trials_study"])
        n_trials_cumulative = int(raw["n_trials_cumulative"])
        total_pairs_evaluated = int(raw["total_pairs_evaluated"])
    except (KeyError, TypeError, ValueError) as exc:
        msg = f"Evidence registry missing required metadata field: {exc}"
        raise EvidenceRegistryError(msg) from exc

    admitted: dict[tuple[str, str], StrategyEvidence] = {}
    for item in approved_raw:
        if not isinstance(item, dict):
            msg = "Each approved_evidence entry must be a JSON object"
            raise EvidenceRegistryError(msg)
        ev = _parse_approved_entry(item, trials_evaluated=n_trials_cumulative)
        if ev is not None:
            admitted[(ev.strategy_id, ev.symbol)] = ev

    return EvidenceRegistry(
        schema_version=schema_version,
        generated_at_utc=generated_at_utc,
        results_sha256=results_sha256,
        registry_sha256=declared_hash,
        n_trials_study=n_trials_study,
        n_trials_cumulative=n_trials_cumulative,
        total_pairs_evaluated=total_pairs_evaluated,
        evidence_by_key=MappingProxyType(admitted),
    )

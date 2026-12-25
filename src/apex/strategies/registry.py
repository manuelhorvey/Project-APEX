"""Production strategy registry with lifecycle governance and pinned code hashes."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

from apex.domain import GovernanceError
from apex.governance import LifecycleStatus
from apex.observability import MetricsRegistry, get_logger
from apex.strategies.interfaces import Strategy, StrategyRegistry

__all__ = [
    "InMemoryStrategyRegistry",
    "LifecycleCatalogEntry",
    "PinnedHashRecord",
    "compute_file_sha256",
    "compute_strategy_code_hash",
    "load_lifecycle_catalog",
    "load_pinned_hashes",
    "map_research_lifecycle_stage",
]

LOGGER = get_logger("apex.strategies.registry")

_RESEARCH_STAGE_MAP: Mapping[str, LifecycleStatus] = MappingProxyType(
    {
        "DISCOVERED": LifecycleStatus.EXPLORATORY,
        "UNDER INVESTIGATION": LifecycleStatus.EXPLORATORY,
        "RESEARCH VERIFIED": LifecycleStatus.EXPLORATORY,
        "BACKTEST VALIDATED": LifecycleStatus.EXPLORATORY,
        "OUT-OF-SAMPLE VALIDATED": LifecycleStatus.EXPLORATORY,
        "EXECUTION SIMULATED": LifecycleStatus.PAPER_SIM,
        "SHADOW MODE": LifecycleStatus.SHADOW,
        "PAPER TRADING": LifecycleStatus.DEMO_PAPER,
        "PRODUCTION CANDIDATE": LifecycleStatus.DEMO_PAPER,
        "PRODUCTION APPROVED": LifecycleStatus.LIVE,
        "SUSPENDED": LifecycleStatus.RETIRED,
        "REJECTED": LifecycleStatus.RETIRED,
    }
)


def map_research_lifecycle_stage(stage: str) -> LifecycleStatus:
    """Map a research registry stage label to canonical ``LifecycleStatus``.

    Fails closed with ``GovernanceError`` on unknown stage strings.
    """
    normalized = stage.strip().upper()
    mapped = _RESEARCH_STAGE_MAP.get(normalized)
    if mapped is None:
        msg = f"Unknown research lifecycle stage: {stage!r}"
        raise GovernanceError(msg)
    return mapped


def compute_file_sha256(path: Path) -> str:
    """Return the hex SHA-256 digest of ``path`` bytes or raise ``GovernanceError``."""
    if not path.is_file():
        msg = f"Pinned strategy source file not found: {path}"
        raise GovernanceError(msg)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compute_strategy_code_hash(paths: Sequence[Path]) -> str:
    """Compute a deterministic composite SHA-256 over one or more source files."""
    if not paths:
        msg = "At least one source file path is required to compute a code hash"
        raise GovernanceError(msg)
    hasher = hashlib.sha256()
    for path in sorted(paths, key=lambda p: p.as_posix()):
        digest = compute_file_sha256(path)
        hasher.update(f"{path.name}:{digest}\n".encode())
    return hasher.hexdigest()


@dataclass(frozen=True, slots=True)
class LifecycleCatalogEntry:
    """One candidate entry loaded from ``research/registry/strategy_registry.json``."""

    candidate_id: str
    name: str
    family: str
    research_stage: str
    lifecycle_status: LifecycleStatus
    decision: str
    evidence_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PinnedHashRecord:
    """Pinned SHA-256 record for a single repository source file."""

    relative_path: str
    sha256: str
    recorded_git_sha: str = ""
    size_bytes: int = 0


def load_lifecycle_catalog(path: Path) -> dict[str, LifecycleCatalogEntry]:
    """Load the research lifecycle JSON and map entries to ``LifecycleStatus``."""
    if not path.is_file():
        msg = f"Strategy lifecycle catalog not found: {path}"
        raise GovernanceError(msg)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        msg = f"Failed to parse strategy lifecycle catalog {path}: {exc}"
        raise GovernanceError(msg) from exc

    candidates = raw.get("candidates")
    if not isinstance(candidates, list):
        msg = f"Malformed strategy lifecycle catalog {path}: missing 'candidates' list"
        raise GovernanceError(msg)

    catalog: dict[str, LifecycleCatalogEntry] = {}
    for item in candidates:
        if (
            not isinstance(item, dict)
            or "id" not in item
            or "lifecycle_stage" not in item
        ):
            msg = f"Malformed candidate entry in {path}"
            raise GovernanceError(msg)
        cid = str(item["id"])
        raw_stage = str(item["lifecycle_stage"])
        status = map_research_lifecycle_stage(raw_stage)
        refs_raw = item.get("evidence_refs", [])
        refs = tuple(str(r) for r in refs_raw) if isinstance(refs_raw, list) else ()
        catalog[cid] = LifecycleCatalogEntry(
            candidate_id=cid,
            name=str(item.get("name", cid)),
            family=str(item.get("family", "")),
            research_stage=raw_stage,
            lifecycle_status=status,
            decision=str(item.get("decision", "")),
            evidence_refs=refs,
        )
    return catalog


def load_pinned_hashes(path: Path) -> dict[str, PinnedHashRecord]:
    """Load pre-registered file SHA-256 pins."""
    if not path.is_file():
        msg = f"Pinned hashes file not found: {path}"
        raise GovernanceError(msg)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        msg = f"Failed to parse pinned hashes file {path}: {exc}"
        raise GovernanceError(msg) from exc

    files_map = raw.get("files")
    if not isinstance(files_map, dict):
        msg = f"Malformed pinned hashes file {path}: missing 'files' mapping"
        raise GovernanceError(msg)

    records: dict[str, PinnedHashRecord] = {}
    for rel_path, entry in files_map.items():
        if not isinstance(entry, dict) or "sha256_at_recorded_commit" not in entry:
            msg = f"Malformed pinned hash entry for {rel_path!r}"
            raise GovernanceError(msg)
        records[str(rel_path)] = PinnedHashRecord(
            relative_path=str(rel_path),
            sha256=str(entry["sha256_at_recorded_commit"]),
            recorded_git_sha=str(entry.get("recorded_git_sha", "")),
            size_bytes=int(entry.get("size_bytes", 0)),
        )
    return records


@dataclass(slots=True)
class InMemoryStrategyRegistry(StrategyRegistry):
    """In-memory ``StrategyRegistry`` with lifecycle tracking and code-hash pinning.

    Fail-closed invariants:
    - Duplicate ``strategy_id`` registration raises ``GovernanceError``.
    - Empty ``code_hash`` raises ``GovernanceError``.
    - ``verify_pinned_files`` raises ``GovernanceError`` on any mismatch.
    """

    metrics: MetricsRegistry | None = None
    _strategies: dict[str, Strategy] = field(default_factory=dict, init=False)
    _pinned_hashes: dict[str, str] = field(default_factory=dict, init=False)
    _catalog: dict[str, LifecycleCatalogEntry] = field(default_factory=dict, init=False)

    def load_catalog(self, catalog_path: Path) -> int:
        """Load lifecycle catalog entries from ``strategy_registry.json``."""
        self._catalog = load_lifecycle_catalog(catalog_path)
        LOGGER.info(
            "Loaded strategy lifecycle catalog",
            extra={"catalog_path": str(catalog_path), "count": len(self._catalog)},
        )
        return len(self._catalog)

    def get_catalog_entry(self, candidate_id: str) -> LifecycleCatalogEntry:
        """Return a catalog entry by ID or raise ``GovernanceError``."""
        entry = self._catalog.get(candidate_id)
        if entry is None:
            msg = f"Strategy catalog entry not found: {candidate_id!r}"
            raise GovernanceError(msg)
        return entry

    def register(
        self, strategy: Strategy, *, expected_code_hash: str | None = None
    ) -> None:
        """Register a strategy instance after verifying its pinned code hash."""
        meta = strategy.metadata
        if not meta.strategy_id:
            msg = "StrategyMetadata.strategy_id must be non-empty"
            raise GovernanceError(msg)
        if not meta.code_hash:
            msg = f"Strategy {meta.strategy_id!r} has an empty code_hash"
            raise GovernanceError(msg)
        if meta.strategy_id in self._strategies:
            msg = f"Duplicate strategy_id registration: {meta.strategy_id!r}"
            raise GovernanceError(msg)
        if expected_code_hash is not None and meta.code_hash != expected_code_hash:
            msg = (
                f"Code hash mismatch for {meta.strategy_id!r}: "
                f"expected {expected_code_hash}, got {meta.code_hash}"
            )
            raise GovernanceError(msg)

        self._strategies[meta.strategy_id] = strategy
        self._pinned_hashes[meta.strategy_id] = meta.code_hash
        if self.metrics is not None:
            self.metrics.inc("apex.strategies.registered")
            self.metrics.set_gauge(
                "apex.strategies.total", float(len(self._strategies))
            )
        LOGGER.info(
            "Registered strategy",
            extra={
                "strategy_id": meta.strategy_id,
                "status": meta.status.value,
                "timeframe": meta.timeframe.value,
                "code_hash": meta.code_hash[:12],
            },
        )

    def get(self, strategy_id: str) -> Strategy:
        """Retrieve a registered strategy by ID or raise ``GovernanceError``."""
        strategy = self._strategies.get(strategy_id)
        if strategy is None:
            msg = f"Strategy not registered: {strategy_id!r}"
            raise GovernanceError(msg)
        return strategy

    def list_active(self, status: LifecycleStatus) -> Sequence[Strategy]:
        """Return all registered strategies currently in ``status`` (sorted by ID)."""
        return tuple(
            self._strategies[sid]
            for sid in sorted(self._strategies)
            if self._strategies[sid].metadata.status is status
        )

    def list_all(self) -> tuple[Strategy, ...]:
        """Return all registered strategies sorted by ``strategy_id``."""
        return tuple(self._strategies[sid] for sid in sorted(self._strategies))

    def verify_code_hash(self, strategy_id: str, actual_hash: str) -> bool:
        """Verify that ``actual_hash`` matches the pinned hash for ``strategy_id``."""
        pinned = self._pinned_hashes.get(strategy_id)
        if pinned is None:
            msg = f"Strategy not registered: {strategy_id!r}"
            raise GovernanceError(msg)
        matched = pinned == actual_hash
        if not matched:
            LOGGER.error(
                "Strategy code hash verification failed",
                extra={
                    "strategy_id": strategy_id,
                    "pinned_hash": pinned[:12],
                    "actual_hash": actual_hash[:12],
                },
            )
        return matched

    def verify_pinned_files(
        self,
        pinned_hashes_path: Path,
        repo_root: Path,
    ) -> dict[str, str]:
        """Verify every file in ``pinned_hashes_path`` matches its SHA-256 on disk.

        Raises ``GovernanceError`` on the first missing or modified file.
        Returns a mapping of ``relative_path -> verified_sha256``.
        """
        records = load_pinned_hashes(pinned_hashes_path)
        verified: dict[str, str] = {}
        for rel_path, rec in records.items():
            actual = compute_file_sha256(repo_root / rel_path)
            if actual != rec.sha256:
                msg = (
                    f"Pinned file hash mismatch for {rel_path}: "
                    f"expected {rec.sha256}, got {actual}"
                )
                raise GovernanceError(msg)
            verified[rel_path] = actual
        if self.metrics is not None:
            self.metrics.inc("apex.strategies.pin_verifications_passed")
        return verified

"""Typed interfaces for model governance, approvals, and audit trails (Layer 2)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Protocol

__all__ = [
    "ApprovalRecord",
    "AuditEntry",
    "AuditTrail",
    "CodeHashVerifier",
    "LifecycleStatus",
    "ModelRecord",
    "ModelRegistry",
]


class LifecycleStatus(StrEnum):
    """Governance lifecycle stage for a registered strategy or model."""

    EXPLORATORY = "EXPLORATORY"
    SHADOW = "SHADOW"
    PAPER_SIM = "PAPER_SIM"
    DEMO_PAPER = "DEMO_PAPER"
    LIVE = "LIVE"
    RETIRED = "RETIRED"


@dataclass(frozen=True, slots=True)
class ApprovalRecord:
    """Explicit owner approval granting promotion between lifecycle stages."""

    approval_id: str
    subject_id: str
    from_status: LifecycleStatus
    to_status: LifecycleStatus
    approved_by: str
    approved_at: datetime
    reference: str


@dataclass(frozen=True, slots=True)
class ModelRecord:
    """Registered strategy/model entry with pinned code hashes."""

    model_id: str
    version: str
    status: LifecycleStatus
    pinned_files: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({})
    )
    forecast_reference: str = ""


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """Immutable governance audit log record."""

    entry_id: str
    timestamp: datetime
    actor: str
    action: str
    subject_id: str
    details: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({}))


class ModelRegistry(Protocol):
    """Registry storing registered strategies, lifecycle statuses, and approvals."""

    def get(self, model_id: str) -> ModelRecord:
        """Retrieve a model record or raise `GovernanceError`."""
        ...

    def list_by_status(self, status: LifecycleStatus) -> Sequence[ModelRecord]:
        """List all registered models currently in `status`."""
        ...

    def record_approval(self, approval: ApprovalRecord) -> None:
        """Persist an owner approval transitioning a model's lifecycle stage."""
        ...


class CodeHashVerifier(Protocol):
    """Verifies that live strategy source files match pre-registered SHA-256 hashes."""

    def verify(self, model: ModelRecord, repo_root: Path) -> bool:
        """Return True iff every pinned file matches its recorded digest."""
        ...


class AuditTrail(Protocol):
    """Append-only governance audit trail."""

    def append(self, entry: AuditEntry) -> None:
        """Append an immutable governance event."""
        ...

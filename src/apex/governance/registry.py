"""Model registry with governed lifecycle transitions and SHA-256 code pinning."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any

from apex.domain import GovernanceError
from apex.governance.audit import HashChainedAuditTrail
from apex.governance.interfaces import (
    ApprovalRecord,
    AuditEntry,
    LifecycleStatus,
    ModelRecord,
)
from apex.observability import get_logger

__all__ = [
    "FORWARD_ORDER",
    "FileModelRegistry",
    "Sha256CodeHashVerifier",
    "TransitionRequest",
]

_logger = get_logger("apex.governance.registry")

FORWARD_ORDER: tuple[LifecycleStatus, ...] = (
    LifecycleStatus.EXPLORATORY,
    LifecycleStatus.SHADOW,
    LifecycleStatus.PAPER_SIM,
    LifecycleStatus.DEMO_PAPER,
    LifecycleStatus.LIVE,
)

OWNER_GATED = frozenset({LifecycleStatus.DEMO_PAPER, LifecycleStatus.LIVE})


@dataclass(frozen=True, slots=True)
class TransitionRequest:
    """Documented request to move a model between lifecycle stages."""

    model_id: str
    to_status: LifecycleStatus
    approver: str
    acceptance_criteria: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    override_stage_skip: bool = False
    override_reason: str = ""
    owner_approval_ref: str = ""


def _record_to_json(rec: ModelRecord) -> dict[str, Any]:
    return {
        "model_id": rec.model_id,
        "version": rec.version,
        "status": rec.status.value,
        "pinned_files": dict(rec.pinned_files),
        "forecast_reference": rec.forecast_reference,
    }


def _record_from_json(raw: Mapping[str, Any]) -> ModelRecord:
    return ModelRecord(
        model_id=str(raw["model_id"]),
        version=str(raw["version"]),
        status=LifecycleStatus(str(raw["status"])),
        pinned_files=MappingProxyType(
            {str(k): str(v) for k, v in dict(raw.get("pinned_files") or {}).items()}
        ),
        forecast_reference=str(raw.get("forecast_reference", "")),
    )


class FileModelRegistry:
    """JSON-file ModelRegistry whose every change is written to an audit trail.

    Transition rules:
    - forward moves must go to the immediately next stage in FORWARD_ORDER;
      skipping requires override_stage_skip with a recorded override_reason;
    - RETIRED is reachable from any non-retired stage;
    - a RETIRED model cannot be promoted again;
    - every transition needs an approver, documented acceptance criteria and
      evidence references;
    - moving to DEMO_PAPER or LIVE additionally needs an owner approval reference.
    """

    def __init__(self, path: Path, audit: HashChainedAuditTrail) -> None:
        self.path = Path(path)
        self.audit = audit

    # -- persistence ---------------------------------------------------------
    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema_version": 1, "models": {}, "approvals": []}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise GovernanceError(f"Registry unreadable: {exc}") from exc
        if not isinstance(data, dict) or data.get("schema_version") != 1:
            raise GovernanceError("Registry has unsupported schema")
        return data

    def _save(self, data: Mapping[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".registry.")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(data, indent=2, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        Path(tmp).replace(self.path)

    def _audit(
        self, actor: str, action: str, subject: str, details: Mapping[str, object]
    ) -> None:
        self.audit.append(
            AuditEntry(
                entry_id=uuid.uuid4().hex,
                timestamp=datetime.now(UTC),
                actor=actor,
                action=action,
                subject_id=subject,
                details=MappingProxyType(dict(details)),
            )
        )

    # -- ModelRegistry protocol ---------------------------------------------
    def register(self, record: ModelRecord, *, actor: str) -> None:
        """Register a new model (initial status as given) and audit it."""
        if not actor:
            raise GovernanceError("Registration requires an actor")
        data = self._load()
        if record.model_id in data["models"]:
            raise GovernanceError(f"Model {record.model_id} already registered")
        data["models"][record.model_id] = _record_to_json(record)
        self._save(data)
        self._audit(actor, "REGISTER", record.model_id, {"status": record.status.value})

    def get(self, model_id: str) -> ModelRecord:
        """Retrieve a model record or raise GovernanceError."""
        data = self._load()
        raw = data["models"].get(model_id)
        if raw is None:
            raise GovernanceError(f"Unknown model {model_id}")
        return _record_from_json(raw)

    def list_all(self) -> list[ModelRecord]:
        """List all registered models sorted by id."""
        data = self._load()
        return [_record_from_json(data["models"][k]) for k in sorted(data["models"])]

    def list_by_status(self, status: LifecycleStatus) -> Sequence[ModelRecord]:
        """List all registered models currently in status."""
        return [m for m in self.list_all() if m.status is status]

    def approvals(self) -> list[dict[str, Any]]:
        """Return recorded approvals/transitions."""
        return list(self._load()["approvals"])

    def record_approval(self, approval: ApprovalRecord) -> None:
        """Persist an owner approval transitioning a model's lifecycle stage.

        The approval itself carries no acceptance criteria or evidence, so this
        protocol entry point records the approval and then applies the
        transition only if criteria/evidence were embedded in reference as
        'criteria:<...>;evidence:<...>'. Prefer transition() for full requests.
        """
        crit, evid = _parse_reference(approval.reference)
        self.transition(
            TransitionRequest(
                model_id=approval.subject_id,
                to_status=approval.to_status,
                approver=approval.approved_by,
                acceptance_criteria=crit,
                evidence_refs=evid,
                owner_approval_ref=approval.reference,
            ),
            expected_from=approval.from_status,
            approval_id=approval.approval_id,
        )

    def transition(
        self,
        req: TransitionRequest,
        *,
        expected_from: LifecycleStatus | None = None,
        approval_id: str | None = None,
    ) -> ModelRecord:
        """Apply a governed lifecycle transition and record it in the audit trail."""
        current = self.get(req.model_id)
        frm = current.status
        to = req.to_status
        problems: list[str] = []
        if expected_from is not None and expected_from is not frm:
            problems.append(f"from_status {expected_from.value} != current {frm.value}")
        if not req.approver.strip():
            problems.append("approver is required")
        if not [c for c in req.acceptance_criteria if c.strip()]:
            problems.append("documented acceptance criteria are required")
        if not [e for e in req.evidence_refs if e.strip()]:
            problems.append("evidence references are required")
        if frm is LifecycleStatus.RETIRED:
            problems.append("RETIRED models cannot transition")
        if to is frm:
            problems.append("model is already in the requested stage")
        skipped = False
        if to is not LifecycleStatus.RETIRED and frm is not LifecycleStatus.RETIRED:
            fi = FORWARD_ORDER.index(frm)
            ti = FORWARD_ORDER.index(to)
            if ti < fi:
                if not (req.override_stage_skip and req.override_reason.strip()):
                    problems.append(
                        "backward transition requires an explicit recorded override"
                    )
                skipped = True
            elif ti > fi + 1:
                if not (req.override_stage_skip and req.override_reason.strip()):
                    problems.append(
                        f"stage skip {frm.value}->{to.value} requires an explicit "
                        "recorded override with a reason"
                    )
                skipped = True
        if to in OWNER_GATED and not req.owner_approval_ref.strip():
            problems.append(f"{to.value} requires an explicit owner approval reference")
        if problems:
            self._audit(
                req.approver or "unknown",
                "TRANSITION_REJECTED",
                req.model_id,
                {"from": frm.value, "to": to.value, "problems": problems},
            )
            raise GovernanceError("; ".join(problems))

        data = self._load()
        updated = replace(current, status=to)
        data["models"][req.model_id] = _record_to_json(updated)
        approval = {
            "approval_id": approval_id or uuid.uuid4().hex,
            "subject_id": req.model_id,
            "from_status": frm.value,
            "to_status": to.value,
            "approved_by": req.approver,
            "approved_at": datetime.now(UTC).isoformat(),
            "acceptance_criteria": list(req.acceptance_criteria),
            "evidence_refs": list(req.evidence_refs),
            "stage_skip_override": skipped,
            "override_reason": req.override_reason if skipped else "",
            "owner_approval_ref": req.owner_approval_ref,
        }
        data["approvals"].append(approval)
        self._save(data)
        self._audit(req.approver, "TRANSITION", req.model_id, approval)
        if skipped:
            _logger.warning(
                "Stage skip override recorded for %s: %s -> %s (%s)",
                req.model_id,
                frm.value,
                to.value,
                req.override_reason,
            )
        return updated


def _parse_reference(reference: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    crit: list[str] = []
    evid: list[str] = []
    for part in reference.split(";"):
        p = part.strip()
        if p.lower().startswith("criteria:"):
            crit.append(p[len("criteria:") :].strip())
        elif p.lower().startswith("evidence:"):
            evid.append(p[len("evidence:") :].strip())
    return tuple(c for c in crit if c), tuple(e for e in evid if e)


@dataclass(frozen=True, slots=True)
class CodeHashResult:
    """Detailed outcome of code-hash verification."""

    ok: bool
    checked: int
    problems: tuple[str, ...]


class Sha256CodeHashVerifier:
    """Verifies pinned files against recorded SHA-256 digests (fail closed)."""

    def verify(self, model: ModelRecord, repo_root: Path) -> bool:
        """Return True iff every pinned file matches its recorded digest."""
        return self.verify_detailed(model, repo_root).ok

    def verify_detailed(self, model: ModelRecord, repo_root: Path) -> CodeHashResult:
        """Verify pins and return every mismatch, missing file or unsafe path."""
        root = Path(repo_root).resolve()
        problems: list[str] = []
        if not model.pinned_files:
            problems.append(f"{model.model_id}: no pinned files recorded")
        checked = 0
        for rel, expected in sorted(model.pinned_files.items()):
            pp = PurePosixPath(rel)
            if pp.is_absolute() or ".." in pp.parts:
                problems.append(f"{rel}: unsafe pinned path")
                continue
            target = (root / rel).resolve()
            if root not in target.parents and target != root:
                problems.append(f"{rel}: resolves outside repo root")
                continue
            if not target.is_file():
                problems.append(f"{rel}: pinned file missing")
                continue
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            checked += 1
            if digest.lower() != expected.strip().lower():
                problems.append(
                    f"{rel}: sha256 {digest[:12]} != pinned {expected[:12]}"
                )
        return CodeHashResult(not problems, checked, tuple(problems))


def sha256_file(path: Path) -> str:
    """SHA-256 hex digest of a file's raw bytes."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

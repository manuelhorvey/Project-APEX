"""Tests for the governance registry, audit trail and code-hash verifier."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType

import pytest

from apex.domain import GovernanceError
from apex.governance import ApprovalRecord, AuditEntry, LifecycleStatus, ModelRecord
from apex.governance.audit import HashChainedAuditTrail
from apex.governance.registry import (
    FileModelRegistry,
    Sha256CodeHashVerifier,
    TransitionRequest,
    sha256_file,
)

REPO = Path(__file__).resolve().parents[2]


def _reg(tmp_path: Path) -> FileModelRegistry:
    return FileModelRegistry(
        tmp_path / "registry.json", HashChainedAuditTrail(tmp_path / "a.jsonl")
    )


def _req(to: LifecycleStatus, **kw: object) -> TransitionRequest:
    base: dict[str, object] = {
        "model_id": "M1",
        "to_status": to,
        "approver": "manuelhorvey",
        "acceptance_criteria": ("criteria documented",),
        "evidence_refs": ("docs/evidence.md",),
    }
    base.update(kw)
    return TransitionRequest(**base)  # type: ignore[arg-type]


@pytest.mark.unit
def test_registry_forward_transitions(tmp_path: Path) -> None:
    reg = _reg(tmp_path)
    reg.register(ModelRecord("M1", "1", LifecycleStatus.EXPLORATORY), actor="ops")
    assert reg.get("M1").status is LifecycleStatus.EXPLORATORY
    reg.transition(_req(LifecycleStatus.SHADOW))
    reg.transition(_req(LifecycleStatus.PAPER_SIM))
    assert [m.model_id for m in reg.list_by_status(LifecycleStatus.PAPER_SIM)] == ["M1"]
    assert len(reg.list_all()) == 1
    assert len(reg.approvals()) == 2
    assert reg.audit.verify().valid
    assert len(reg.audit.read_entries()) == 3


@pytest.mark.failure
def test_stage_skip_requires_recorded_override(tmp_path: Path) -> None:
    reg = _reg(tmp_path)
    reg.register(ModelRecord("M1", "1", LifecycleStatus.EXPLORATORY), actor="ops")
    with pytest.raises(GovernanceError, match="stage skip"):
        reg.transition(_req(LifecycleStatus.SHADOW.__class__.PAPER_SIM))
    with pytest.raises(GovernanceError):
        reg.transition(_req(LifecycleStatus.PAPER_SIM, override_stage_skip=True))
    rec = reg.transition(
        _req(
            LifecycleStatus.PAPER_SIM,
            override_stage_skip=True,
            override_reason="owner note",
        )
    )
    assert rec.status is LifecycleStatus.PAPER_SIM
    assert reg.approvals()[-1]["stage_skip_override"] is True
    actions = [e.action for e in reg.audit.read_entries()]
    assert actions.count("TRANSITION_REJECTED") == 2


@pytest.mark.failure
def test_transition_requires_approver_criteria_evidence(tmp_path: Path) -> None:
    reg = _reg(tmp_path)
    reg.register(ModelRecord("M1", "1", LifecycleStatus.EXPLORATORY), actor="ops")
    for kw in (
        {"approver": " "},
        {"acceptance_criteria": ()},
        {"evidence_refs": ("",)},
    ):
        with pytest.raises(GovernanceError):
            reg.transition(_req(LifecycleStatus.SHADOW, **kw))
    with pytest.raises(GovernanceError):
        reg.transition(_req(LifecycleStatus.EXPLORATORY))
    with pytest.raises(GovernanceError):
        reg.get("missing")
    with pytest.raises(GovernanceError):
        reg.register(ModelRecord("M1", "1", LifecycleStatus.EXPLORATORY), actor="ops")
    with pytest.raises(GovernanceError):
        reg.register(ModelRecord("M2", "1", LifecycleStatus.EXPLORATORY), actor="")


@pytest.mark.failure
def test_demo_and_live_need_owner_approval_and_retirement(tmp_path: Path) -> None:
    reg = _reg(tmp_path)
    reg.register(ModelRecord("M1", "1", LifecycleStatus.PAPER_SIM), actor="ops")
    with pytest.raises(GovernanceError, match="owner approval"):
        reg.transition(_req(LifecycleStatus.DEMO_PAPER))
    reg.transition(_req(LifecycleStatus.DEMO_PAPER, owner_approval_ref="owner-msg-1"))
    with pytest.raises(GovernanceError, match="backward"):
        reg.transition(_req(LifecycleStatus.SHADOW))
    reg.transition(_req(LifecycleStatus.RETIRED))
    with pytest.raises(GovernanceError, match="RETIRED"):
        reg.transition(_req(LifecycleStatus.SHADOW))


@pytest.mark.unit
def test_record_approval_protocol(tmp_path: Path) -> None:
    reg = _reg(tmp_path)
    reg.register(ModelRecord("M1", "1", LifecycleStatus.EXPLORATORY), actor="ops")
    approval = ApprovalRecord(
        approval_id="A1",
        subject_id="M1",
        from_status=LifecycleStatus.EXPLORATORY,
        to_status=LifecycleStatus.SHADOW,
        approved_by="manuelhorvey",
        approved_at=datetime.now(UTC),
        reference="criteria:shadow ready;evidence:forecast.md",
    )
    reg.record_approval(approval)
    assert reg.get("M1").status is LifecycleStatus.SHADOW
    with pytest.raises(GovernanceError):
        reg.record_approval(
            ApprovalRecord(
                "A2",
                "M1",
                LifecycleStatus.EXPLORATORY,
                LifecycleStatus.PAPER_SIM,
                "o",
                datetime.now(UTC),
                "criteria:c;evidence:e",
            )
        )


@pytest.mark.failure
def test_registry_corrupt_file(tmp_path: Path) -> None:
    reg = _reg(tmp_path)
    (tmp_path / "registry.json").write_text("{bad")
    with pytest.raises(GovernanceError):
        reg.list_all()
    (tmp_path / "registry.json").write_text(json.dumps({"schema_version": 2}))
    with pytest.raises(GovernanceError):
        reg.list_all()


@pytest.mark.failure
def test_audit_trail_detects_tampering(tmp_path: Path) -> None:
    trail = HashChainedAuditTrail(tmp_path / "audit.jsonl")
    assert trail.verify().valid
    for i in range(3):
        trail.append(
            AuditEntry(
                f"e{i}",
                datetime.now(UTC),
                "ops",
                "NOTE",
                "M1",
                MappingProxyType({"i": i}),
            )
        )
    assert trail.verify().entry_count == 3
    with pytest.raises(GovernanceError):
        trail.append(AuditEntry("x", datetime.now(UTC), "", "NOTE", "M1"))
    lines = (tmp_path / "audit.jsonl").read_text().splitlines(keepends=True)
    rec = json.loads(lines[1])
    rec["actor"] = "attacker"
    lines[1] = json.dumps(rec) + "\n"
    (tmp_path / "audit.jsonl").write_text("".join(lines))
    assert not trail.verify().valid
    with pytest.raises(GovernanceError):
        trail.read_entries()
    with pytest.raises(GovernanceError):
        trail.append(AuditEntry("y", datetime.now(UTC), "ops", "NOTE", "M1"))
    (tmp_path / "audit.jsonl").write_text("".join(lines[:2])[:-1])
    assert not trail.verify().valid
    (tmp_path / "audit.jsonl").write_text("[]\n")
    assert not trail.verify().valid
    (tmp_path / "audit.jsonl").write_text("{bad\n")
    assert not trail.verify().valid
    (tmp_path / "audit.jsonl").write_text(
        json.dumps({"seq": 5, "prev_hash": "0" * 64}) + "\n"
    )
    assert not trail.verify().valid


@pytest.mark.integration
def test_code_hash_verifier_against_pinned_hashes() -> None:
    pins = json.loads(
        (
            REPO / "research/live/forecasts/shadow_candidates_p1_p3_pinned_hashes.json"
        ).read_text()
    )
    pinned = {
        rel: meta["sha256_at_recorded_commit"] for rel, meta in pins["files"].items()
    }
    model = ModelRecord("P1P3", "1", LifecycleStatus.SHADOW, MappingProxyType(pinned))
    res = Sha256CodeHashVerifier().verify_detailed(model, REPO)
    assert res.ok, res.problems
    assert res.checked == len(pinned)
    assert Sha256CodeHashVerifier().verify(model, REPO)


@pytest.mark.failure
def test_code_hash_verifier_detects_changes(tmp_path: Path) -> None:
    f = tmp_path / "s.py"
    f.write_text("x = 1\n")
    good = sha256_file(f)
    v = Sha256CodeHashVerifier()
    f.write_text("x = 2\n")
    m = ModelRecord("M", "1", LifecycleStatus.SHADOW, MappingProxyType({"s.py": good}))
    assert not v.verify(m, tmp_path)
    missing = ModelRecord(
        "M", "1", LifecycleStatus.SHADOW, MappingProxyType({"no.py": good})
    )
    assert "missing" in v.verify_detailed(missing, tmp_path).problems[0]
    for bad in ("../s.py", "/etc/passwd"):
        mm = ModelRecord(
            "M", "1", LifecycleStatus.SHADOW, MappingProxyType({bad: good})
        )
        assert "unsafe" in v.verify_detailed(mm, tmp_path).problems[0]
    empty = ModelRecord("M", "1", LifecycleStatus.SHADOW)
    assert not v.verify(empty, tmp_path)
    link = tmp_path / "link.py"
    outside = tmp_path.parent / "outside_ops.py"
    outside.write_text("y\n")
    link.symlink_to(outside)
    ml = ModelRecord(
        "M",
        "1",
        LifecycleStatus.SHADOW,
        MappingProxyType({"link.py": sha256_file(outside)}),
    )
    assert "outside" in v.verify_detailed(ml, tmp_path).problems[0]
    outside.unlink()

"""Tests for the operational apex CLI commands."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from apex.cli import main
from apex.governance import LifecycleStatus, ModelRecord
from apex.governance.audit import HashChainedAuditTrail
from apex.governance.registry import FileModelRegistry
from apex.monitoring.ledger import HashChainedLedgerStore

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "tests" / "fixtures" / "ops_shadow_ledgers"


def _shadow(tmp_path: Path) -> Path:
    shadow = tmp_path / "shadow"
    shutil.copytree(FIXTURES, shadow / "ledgers")
    now = datetime.now(UTC).isoformat()
    (shadow / "heartbeat.json").write_text(
        json.dumps(
            {
                "updated_at_utc": now,
                "feed_health": {
                    "binance": {"ok": True, "checked_at_utc": now},
                    "mt5": {"ok": True, "checked_at_utc": now},
                },
            }
        )
    )
    return shadow


@pytest.mark.integration
def test_status_with_shadow_dir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shadow = _shadow(tmp_path)
    assert main(["status", "--shadow-dir", str(shadow), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["ledgers"]) == 11 and all(out["ledgers"].values())
    assert out["heartbeat"]["status"] == "HEALTHY"
    assert (
        main(["kill-switch", "engage", "--shadow-dir", str(shadow), "--reason", "t"])
        == 0
    )
    assert main(["status", "--shadow-dir", str(shadow)]) == 1


@pytest.mark.integration
def test_verify_backup_anchor_cycle(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shadow = _shadow(tmp_path)
    anchors = tmp_path / "anchors"
    sd = ["--shadow-dir", str(shadow)]
    assert main(["verify-ledgers", *sd]) == 0
    assert main(["backup", *sd, "--anchor-dir", str(anchors)]) == 0
    HashChainedLedgerStore(shadow / "ledgers" / "T09_BTC_H1_CENT.jsonl").append_record(
        "config_change", {"reason": "x"}
    )
    assert main(["anchor", *sd, "--anchor-dir", str(anchors)]) == 0
    assert main(["verify-ledgers", *sd, "--anchor-dir", str(anchors)]) == 0
    p = shadow / "ledgers" / "T09_BTC_H1_CENT.jsonl"
    p.write_text("".join(p.read_text().splitlines(keepends=True)[:3]))
    assert main(["verify-ledgers", *sd, "--anchor-dir", str(anchors)]) == 1
    capsys.readouterr()
    assert main(["backup", *sd, "--anchor-dir", str(anchors)]) == 0
    assert main(["verify-ledgers", *sd, "--anchor-dir", str(anchors)]) == 1


@pytest.mark.failure
def test_cli_requires_shadow_dir_and_anchor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("APEX_SHADOW_DIR", raising=False)
    assert main(["verify-ledgers"]) == 2
    shadow = _shadow(tmp_path)
    monkeypatch.setenv("APEX_SHADOW_DIR", str(shadow))
    assert main(["verify-ledgers"]) == 0
    assert main(["backup", "--shadow-dir", str(shadow)]) == 2
    assert main(["verify-ledgers", "--shadow-dir", str(tmp_path / "none")]) == 1


@pytest.mark.integration
def test_kill_switch_suspend_resume(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shadow = _shadow(tmp_path)
    sd = ["--shadow-dir", str(shadow)]
    assert main(["kill-switch", "status", *sd]) == 0
    assert main(["kill-switch", "engage", *sd]) == 1  # reason required
    assert (
        main(["kill-switch", "engage", *sd, "--reason", "incident", "--flatten"]) == 0
    )
    ks = json.loads((shadow / "controls" / "kill_switch.json").read_text())
    assert ks["active"] is True
    assert main(["kill-switch", "release", *sd, "--reason", "resolved"]) == 0
    assert (
        main(
            [
                "suspend",
                "T09_BTC_H1_CENT",
                *sd,
                "--reason",
                "drift",
                "--state",
                "DISABLE",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["resume", "T09_BTC_H1_CENT", *sd, "--reason", "reviewed"]) == 0
    assert json.loads(capsys.readouterr().out)["resumed"] is True
    assert main(["resume", "T09_BTC_H1_CENT", *sd, "--reason", "reviewed"]) == 0


@pytest.mark.integration
def test_registry_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "reg.json"
    reg = FileModelRegistry(path, HashChainedAuditTrail(tmp_path / "reg.audit.jsonl"))
    reg.register(ModelRecord("M1", "1", LifecycleStatus.EXPLORATORY), actor="ops")
    assert main(["registry", "--registry", str(path), "list"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["model_id"] == "M1"
    base = [
        "registry",
        "--registry",
        str(path),
        "transition",
        "M1",
        "--approver",
        "owner",
    ]
    assert main([*base, "--to", "PAPER_SIM"]) == 1
    assert (
        main(["registry", "--registry", str(path), "list", "--status", "EXPLORATORY"])
        == 0
    )
    ok = [*base, "--to", "SHADOW", "--criterion", "c", "--evidence", "e"]
    assert main(ok) == 0
    capsys.readouterr()
    assert (
        main(["registry", "--registry", str(path), "list", "--status", "SHADOW"]) == 0
    )
    assert json.loads(capsys.readouterr().out)[0]["status"] == "SHADOW"

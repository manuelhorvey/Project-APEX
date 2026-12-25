"""Unit and smoke tests for the 162-run trade-management harness."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from apex.config import ApexSettings
from apex.domain import ExecutionInterlockError
from apex.execution.interfaces import ExecutionInterlock
from apex.runtime.config import RuntimeConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from research.trade_management.checkpoint import (  # noqa: E402
    checkpoint_path,
    load_checkpoint,
)
from research.trade_management.data import (  # noqa: E402
    synthetic_bars,
    write_synthetic_fixture,
)
from research.trade_management.hashes import sha256_json  # noqa: E402
from research.trade_management.manifest import (  # noqa: E402
    ManifestError,
    generate_manifest,
    load_manifest,
    validate_manifest,
)
from research.trade_management.registry import HASH_INDEX_FILENAME  # noqa: E402
from research.trade_management.runner import run_study  # noqa: E402
from research.trade_management.spec import (  # noqa: E402
    RUN_COUNT,
    STRATEGIES,
    VARIANTS,
    expected_run_id,
)


@pytest.mark.unit
def test_manifest_has_exact_162_deterministic_run_ids() -> None:
    first = generate_manifest()
    second = generate_manifest()
    validate_manifest(first)
    assert first == second
    assert first["run_count"] == RUN_COUNT == 162
    assert len(STRATEGIES) == 9
    assert len(VARIANTS) == 18
    assert len(first["runs"]) == 162
    ids = [run["run_id"] for run in first["runs"]]
    assert len(set(ids)) == 162
    assert ids[0] == expected_run_id("T09_BTC_D1_CENT", "baseline_off")
    assert ids[-1] == expected_run_id(
        "P3_USDJPY_ORBASIA_M15_STD", "swing_trail_structure"
    )
    assert first["status"] == "0/162"
    assert first["performance_claim"] is None
    assert first["provenance"]["original_matrix"] == "absent_from_git"
    committed = load_manifest(
        REPO_ROOT / "research" / "trade_management" / "preregistered_manifest.json"
    )
    assert committed == first


@pytest.mark.unit
def test_manifest_validator_rejects_tampered_grid() -> None:
    manifest = generate_manifest()
    tampered = dict(manifest)
    tampered["runs"] = list(manifest["runs"][:-1])
    with pytest.raises(ManifestError):
        validate_manifest(tampered)


@pytest.mark.unit
def test_sha256_output_hash_is_stable() -> None:
    payload = {"run_id": "TM162-demo", "trade_count": 1, "performance_claim": None}
    assert sha256_json(payload) == sha256_json(dict(payload))
    mutated = dict(payload)
    mutated["trade_count"] = 2
    assert sha256_json(payload) != sha256_json(mutated)


@pytest.mark.unit
def test_resume_skips_completed_runs_without_recomputation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = write_synthetic_fixture(tmp_path / "fixture.json", synthetic_bars())
    output_dir = tmp_path / "out"
    calls = {"n": 0}

    from research.trade_management import runner as runner_mod
    from research.trade_management.engine import execute_run

    def counting_execute(
        run: dict[str, object],
        *,
        mode: str,
        data_dir: Path | None,
        fixture_path: Path | None,
    ) -> dict[str, object]:
        calls["n"] += 1
        result = execute_run(
            run,
            mode=mode,
            data_dir=data_dir,
            fixture_path=fixture_path,
        )
        return dict(result)

    monkeypatch.setattr(runner_mod, "execute_run", counting_execute)

    first = run_study(
        output_dir=output_dir,
        mode="synthetic",
        fixture_path=fixture,
        resume=False,
        max_workers=1,
        limit=3,
    )
    assert first["recomputed_runs"] == 3
    assert calls["n"] == 3

    second = run_study(
        output_dir=output_dir,
        mode="synthetic",
        fixture_path=fixture,
        resume=True,
        max_workers=1,
        limit=3,
    )
    assert second["resumed_runs"] == 3
    assert second["recomputed_runs"] == 0
    assert calls["n"] == 3


@pytest.mark.unit
def test_end_to_end_smoke_on_synthetic_fixture(tmp_path: Path) -> None:
    fixture = write_synthetic_fixture(tmp_path / "smoke.json", synthetic_bars())
    output_dir = tmp_path / "smoke-out"
    summary = run_study(
        output_dir=output_dir,
        mode="synthetic",
        fixture_path=fixture,
        resume=False,
        max_workers=1,
        limit=4,
    )
    assert summary["completed_runs"] == 4
    assert summary["performance_claim"] is None
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    validate_manifest(manifest)
    hashes = json.loads((output_dir / HASH_INDEX_FILENAME).read_text(encoding="utf-8"))
    assert len(hashes["outputs"]) == 4
    for run_id, digest in hashes["outputs"].items():
        checkpoint = load_checkpoint(checkpoint_path(output_dir, run_id))
        assert checkpoint["output_sha256"] == digest
        result = checkpoint["result"]
        recomputed = sha256_json(
            {key: value for key, value in result.items() if key != "output_sha256"}
        )
        assert recomputed == digest
        assert result["label"] == "synthetic_harness_smoke"
        assert result["performance_claim"] is None


@pytest.mark.unit
def test_full_synthetic_grid_count_and_resume(tmp_path: Path) -> None:
    fixture = write_synthetic_fixture(tmp_path / "full.json", synthetic_bars())
    output_dir = tmp_path / "full-out"
    first = run_study(
        output_dir=output_dir,
        mode="synthetic",
        fixture_path=fixture,
        max_workers=2,
    )
    assert first["completed_runs"] == 162
    assert first["status"] == "162/162"
    second = run_study(
        output_dir=output_dir,
        mode="synthetic",
        fixture_path=fixture,
        resume=True,
        max_workers=1,
    )
    assert second["resumed_runs"] == 162
    assert second["recomputed_runs"] == 0


@pytest.mark.unit
def test_safety_defaults_remain_locked() -> None:
    settings = ApexSettings()
    assert settings.trade_management_enabled is False
    assert RuntimeConfig.model_fields["trade_management_enabled"].default is False
    interlock = ExecutionInterlock(settings.execution_safety)
    assert interlock.mode.value == "SIMULATED"
    with pytest.raises(ExecutionInterlockError, match="hard-disabled"):
        interlock.assert_live_allowed()

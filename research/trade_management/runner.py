"""Checkpointed, resumable 162-run study runner."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from research.trade_management.checkpoint import (
    completed_checkpoint,
    write_checkpoint,
)
from research.trade_management.config import StudyConfig
from research.trade_management.costs import load_cost_profile
from research.trade_management.engine import execute_run
from research.trade_management.hashes import atomic_write_json, sha256_json
from research.trade_management.manifest import (
    generate_manifest,
    validate_manifest,
    write_manifest,
)
from research.trade_management.registry import (
    build_registry,
    verify_hash_index,
    write_hash_index,
    write_registry,
)
from research.trade_management.spec import RUN_COUNT
from research.trade_management.summary import build_study_summary, write_study_summary


def run_study(
    *,
    output_dir: Path,
    mode: str = "synthetic",
    data_dir: Path | None = None,
    fixture_path: Path | None = None,
    resume: bool = False,
    max_workers: int = 1,
    limit: int | None = None,
    config: StudyConfig | None = None,
) -> dict[str, Any]:
    """Run the pre-registered grid, writing checkpoints, registry, and hashes."""
    if mode not in {"synthetic", "parquet"}:
        raise ValueError("mode must be 'synthetic' or 'parquet'")
    if max_workers < 1:
        raise ValueError("max_workers must be >= 1")
    study = config or StudyConfig(
        mode=mode,
        data_dir=data_dir,
        fixture_path=fixture_path,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest = generate_manifest()
    validate_manifest(manifest)
    write_manifest(output_dir / "manifest.json", manifest)
    cost_profile = load_cost_profile(study.cost_profile)
    execution_manifest = {
        "study_id": manifest["study_id"],
        "preregistered_manifest_sha256": manifest["manifest_sha256"],
        "study_config": study.to_payload(),
        "study_config_sha256": study.sha256(),
        "cost_profile": cost_profile.to_payload(),
        "performance_claim": None,
    }
    execution_manifest["execution_manifest_sha256"] = sha256_json(
        {
            key: value
            for key, value in execution_manifest.items()
            if key != "execution_manifest_sha256"
        }
    )
    atomic_write_json(output_dir / "execution_manifest.json", execution_manifest)

    runs = list(manifest["runs"])
    if limit is not None:
        runs = runs[:limit]

    results: dict[str, dict[str, Any]] = {}
    skipped: list[str] = []
    pending: list[dict[str, Any]] = []
    recomputed = 0
    config_sha = study.sha256()

    for run in runs:
        run_id = str(run["run_id"])
        if resume:
            existing = completed_checkpoint(output_dir, run_id)
            if (
                existing is not None
                and existing["result"].get("study_config_sha256") == config_sha
            ):
                results[run_id] = existing["result"]
                skipped.append(run_id)
                continue
        pending.append(run)

    if pending:
        if max_workers == 1:
            for run in pending:
                result = execute_run(run, config=study)
                write_checkpoint(output_dir, result)
                results[str(run["run_id"])] = result
                recomputed += 1
        else:
            with ProcessPoolExecutor(max_workers=max_workers) as pool:
                futures = {
                    pool.submit(_execute_run_job, run, study): run for run in pending
                }
                for future in as_completed(futures):
                    result = future.result()
                    write_checkpoint(output_dir, result)
                    results[str(result["run_id"])] = result
                    recomputed += 1

    registry = build_registry(
        manifest=manifest,
        results=results,
        skipped=tuple(skipped),
        mode=mode,
    )
    write_registry(output_dir, registry)
    write_hash_index(output_dir, results)
    verify_hash_index(output_dir, results)
    summary_payload = build_study_summary(
        manifest=manifest,
        results=results,
        mode=mode,
        cost_profile=cost_profile.to_payload(),
    )
    write_study_summary(output_dir, summary_payload)

    summary = {
        "study_id": manifest["study_id"],
        "mode": mode,
        "requested_runs": len(runs),
        "completed_runs": len(results),
        "resumed_runs": len(skipped),
        "recomputed_runs": recomputed,
        "status": f"{len(results)}/{RUN_COUNT}",
        "performance_claim": None,
        "manifest_sha256": manifest["manifest_sha256"],
        "registry_sha256": registry["registry_sha256"],
        "study_summary_sha256": summary_payload["summary_sha256"],
        "gate_counts": summary_payload["gate_counts"],
    }
    summary["summary_sha256"] = sha256_json(
        {key: value for key, value in summary.items() if key != "summary_sha256"}
    )
    return summary


def _execute_run_job(run: dict[str, Any], study: StudyConfig) -> dict[str, Any]:
    """Process-pool entry point."""
    return execute_run(run, config=study)

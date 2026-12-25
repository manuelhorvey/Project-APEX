"""Checkpointed, resumable 162-run study runner."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from research.trade_management.checkpoint import (
    completed_checkpoint,
    write_checkpoint,
)
from research.trade_management.engine import execute_run
from research.trade_management.hashes import sha256_json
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


def run_study(
    *,
    output_dir: Path,
    mode: str = "synthetic",
    data_dir: Path | None = None,
    fixture_path: Path | None = None,
    resume: bool = False,
    max_workers: int = 1,
    limit: int | None = None,
) -> dict[str, Any]:
    """Run the pre-registered grid, writing checkpoints, registry, and hashes."""
    if mode not in {"synthetic", "parquet"}:
        raise ValueError("mode must be 'synthetic' or 'parquet'")
    if max_workers < 1:
        raise ValueError("max_workers must be >= 1")
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest = generate_manifest()
    validate_manifest(manifest)
    write_manifest(output_dir / "manifest.json", manifest)

    runs = list(manifest["runs"])
    if limit is not None:
        runs = runs[:limit]

    results: dict[str, dict[str, Any]] = {}
    skipped: list[str] = []
    pending: list[dict[str, Any]] = []
    recomputed = 0

    for run in runs:
        run_id = str(run["run_id"])
        if resume:
            existing = completed_checkpoint(output_dir, run_id)
            if existing is not None:
                results[run_id] = existing["result"]
                skipped.append(run_id)
                continue
        pending.append(run)

    if pending:
        if max_workers == 1:
            for run in pending:
                result = execute_run(
                    run,
                    mode=mode,
                    data_dir=data_dir,
                    fixture_path=fixture_path,
                )
                write_checkpoint(output_dir, result)
                results[str(run["run_id"])] = result
                recomputed += 1
        else:
            with ProcessPoolExecutor(max_workers=max_workers) as pool:
                futures = {
                    pool.submit(
                        _execute_run_job,
                        run,
                        mode,
                        None if data_dir is None else str(data_dir),
                        None if fixture_path is None else str(fixture_path),
                    ): run
                    for run in pending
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
    }
    summary["summary_sha256"] = sha256_json(
        {key: value for key, value in summary.items() if key != "summary_sha256"}
    )
    return summary


def _execute_run_job(
    run: dict[str, Any],
    mode: str,
    data_dir: str | None,
    fixture_path: str | None,
) -> dict[str, Any]:
    """Process-pool entry point."""
    return execute_run(
        run,
        mode=mode,
        data_dir=None if data_dir is None else Path(data_dir),
        fixture_path=None if fixture_path is None else Path(fixture_path),
    )

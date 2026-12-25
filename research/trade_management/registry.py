"""Experiment registry for the 162-run study."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from research.trade_management.hashes import atomic_write_json, sha256_json
from research.trade_management.spec import RUN_COUNT, STUDY_ID

REGISTRY_FILENAME = "experiment_registry.json"
HASH_INDEX_FILENAME = "output_hashes.json"


def build_registry(
    *,
    manifest: dict[str, Any],
    results: dict[str, dict[str, Any]],
    skipped: tuple[str, ...],
    mode: str,
) -> dict[str, Any]:
    """Build a registry snapshot from completed run results."""
    completed = sorted(results)
    entries = []
    for run in manifest["runs"]:
        run_id = str(run["run_id"])
        result = results.get(run_id)
        entries.append(
            {
                "run_id": run_id,
                "strategy_id": run["strategy_id"],
                "variant_id": run["variant_id"],
                "status": "completed" if result is not None else "pending",
                "output_sha256": None if result is None else result["output_sha256"],
                "resumed": run_id in skipped,
            }
        )
    payload: dict[str, Any] = {
        "study_id": STUDY_ID,
        "mode": mode,
        "run_count": RUN_COUNT,
        "completed_runs": len(completed),
        "status": f"{len(completed)}/{RUN_COUNT}",
        "performance_claim": None,
        "entries": entries,
    }
    payload["registry_sha256"] = sha256_json(
        {key: value for key, value in payload.items() if key != "registry_sha256"}
    )
    return payload


def write_registry(output_dir: Path, registry: dict[str, Any]) -> Path:
    """Write the experiment registry."""
    path = output_dir / REGISTRY_FILENAME
    atomic_write_json(path, registry)
    return path


def write_hash_index(output_dir: Path, results: dict[str, dict[str, Any]]) -> Path:
    """Write the SHA-256 output-hash index in run_id order."""
    payload = {
        "hash_algorithm": "sha256",
        "outputs": {
            run_id: results[run_id]["output_sha256"] for run_id in sorted(results)
        },
    }
    payload["index_sha256"] = sha256_json(
        {key: value for key, value in payload.items() if key != "index_sha256"}
    )
    path = output_dir / HASH_INDEX_FILENAME
    atomic_write_json(path, payload)
    return path


def verify_hash_index(output_dir: Path, results: dict[str, dict[str, Any]]) -> None:
    """Recompute output hashes and compare them with the recorded index."""
    import json

    path = output_dir / HASH_INDEX_FILENAME
    raw = json.loads(path.read_text(encoding="utf-8"))
    recorded = raw.get("outputs", {})
    for run_id, result in results.items():
        expected = sha256_json(
            {key: value for key, value in result.items() if key != "output_sha256"}
        )
        if result.get("output_sha256") != expected:
            raise ValueError(f"result hash mismatch for {run_id}")
        if recorded.get(run_id) != expected:
            raise ValueError(f"hash index mismatch for {run_id}")

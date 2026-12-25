"""Per-run JSON checkpoints with SHA-256 verification."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from research.trade_management.hashes import atomic_write_json, sha256_json

CHECKPOINT_DIRNAME = "checkpoints"


class CheckpointError(ValueError):
    """Raised when a checkpoint is missing, corrupt, or hash-mismatched."""


def checkpoint_path(output_dir: Path, run_id: str) -> Path:
    """Return the checkpoint path for `run_id`."""
    return output_dir / CHECKPOINT_DIRNAME / f"{run_id}.json"


def write_checkpoint(output_dir: Path, result: dict[str, Any]) -> Path:
    """Write a completed-run checkpoint and return its path."""
    run_id = str(result["run_id"])
    payload = {
        "run_id": run_id,
        "status": "completed",
        "result": result,
        "output_sha256": result["output_sha256"],
    }
    payload["checkpoint_sha256"] = sha256_json(
        {key: value for key, value in payload.items() if key != "checkpoint_sha256"}
    )
    path = checkpoint_path(output_dir, run_id)
    atomic_write_json(path, payload)
    return path


def load_checkpoint(path: Path) -> dict[str, Any]:
    """Load a checkpoint and verify its SHA-256 digests."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise CheckpointError(f"checkpoint {path} is not an object")
    recorded = raw.get("checkpoint_sha256")
    recomputed = sha256_json(
        {key: value for key, value in raw.items() if key != "checkpoint_sha256"}
    )
    if recorded != recomputed:
        raise CheckpointError(f"checkpoint hash mismatch: {path}")
    result = raw.get("result")
    if not isinstance(result, dict):
        raise CheckpointError(f"checkpoint {path} missing result")
    expected_output = result.get("output_sha256")
    actual_output = sha256_json(
        {key: value for key, value in result.items() if key != "output_sha256"}
    )
    if expected_output != actual_output:
        raise CheckpointError(f"output hash mismatch: {path}")
    if raw.get("output_sha256") != expected_output:
        raise CheckpointError(f"checkpoint output_sha256 mismatch: {path}")
    return raw


def completed_checkpoint(output_dir: Path, run_id: str) -> dict[str, Any] | None:
    """Return a verified completed checkpoint, or None if absent."""
    path = checkpoint_path(output_dir, run_id)
    if not path.is_file():
        return None
    payload = load_checkpoint(path)
    if payload.get("status") != "completed":
        return None
    if payload.get("run_id") != run_id:
        raise CheckpointError(f"checkpoint run_id mismatch: {path}")
    return payload

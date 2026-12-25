"""Pre-registered 162-run manifest generator and validator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from research.trade_management.hashes import atomic_write_json, sha256_json
from research.trade_management.spec import (
    EVALUATION_CRITERIA,
    PROVENANCE,
    RUN_COUNT,
    SCHEMA_VERSION,
    STRATEGIES,
    STUDY_ID,
    STUDY_QUESTION,
    STUDY_VERSION,
    VARIANTS,
    expected_run_id,
    iter_grid,
)

MANIFEST_FILENAME = "manifest.json"


class ManifestError(ValueError):
    """Raised when a 162-run manifest fails validation."""


def _rules_list(variant: dict[str, object]) -> list[object]:
    rules = variant["rules"]
    if isinstance(rules, tuple):
        return list(rules)
    if isinstance(rules, list):
        return list(rules)
    raise ManifestError("variant rules must be a sequence")


def generate_manifest() -> dict[str, Any]:
    """Build the frozen 162-run manifest from the documented grid."""
    runs: list[dict[str, Any]] = []
    for index, (strategy, variant) in enumerate(iter_grid(), start=1):
        strategy_id = strategy["strategy_id"]
        variant_id = str(variant["variant_id"])
        runs.append(
            {
                "index": index,
                "run_id": expected_run_id(strategy_id, variant_id),
                "strategy_id": strategy_id,
                "symbol": strategy["symbol"],
                "timeframe": strategy["timeframe"],
                "profile_id": strategy["profile_id"],
                "aux_symbol": strategy["aux_symbol"],
                "variant_id": variant_id,
                "variant_kind": variant["kind"],
                "policy_id": variant["policy_id"],
                "rules": _rules_list(variant),
                "notes": variant["notes"],
            }
        )
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "study_id": STUDY_ID,
        "study_version": STUDY_VERSION,
        "run_count": RUN_COUNT,
        "study_question": STUDY_QUESTION,
        "evaluation_criteria": list(EVALUATION_CRITERIA),
        "provenance": dict(PROVENANCE),
        "strategies": [dict(item) for item in STRATEGIES],
        "variants": [
            {
                "variant_id": item["variant_id"],
                "kind": item["kind"],
                "policy_id": item["policy_id"],
                "rules": _rules_list(item),
                "notes": item["notes"],
            }
            for item in VARIANTS
        ],
        "runs": runs,
        "completed_runs": 0,
        "status": "0/162",
        "performance_claim": None,
    }
    payload["manifest_sha256"] = sha256_json(
        {key: value for key, value in payload.items() if key != "manifest_sha256"}
    )
    return payload


def validate_manifest(manifest: dict[str, Any]) -> None:
    """Validate run count, IDs, grid membership, and provenance fields."""
    if manifest.get("study_id") != STUDY_ID:
        raise ManifestError(f"study_id must be {STUDY_ID}")
    if manifest.get("run_count") != RUN_COUNT:
        raise ManifestError(f"run_count must be {RUN_COUNT}")
    if manifest.get("study_question") != STUDY_QUESTION:
        raise ManifestError(
            "study_question does not match the documented evidence gate"
        )
    if tuple(manifest.get("evaluation_criteria", ())) != EVALUATION_CRITERIA:
        raise ManifestError("evaluation_criteria do not match the documented gate")
    provenance = manifest.get("provenance")
    if not isinstance(provenance, dict):
        raise ManifestError("provenance must be an object")
    for key, expected in PROVENANCE.items():
        if provenance.get(key) != expected:
            raise ManifestError(f"provenance[{key!r}] does not match the frozen spec")

    runs = manifest.get("runs")
    if not isinstance(runs, list) or len(runs) != RUN_COUNT:
        raise ManifestError(f"manifest must contain exactly {RUN_COUNT} runs")

    expected_ids = [
        expected_run_id(strategy["strategy_id"], str(variant["variant_id"]))
        for strategy, variant in iter_grid()
    ]
    seen: set[str] = set()
    strategy_ids = {item["strategy_id"] for item in STRATEGIES}
    variant_ids = {str(item["variant_id"]) for item in VARIANTS}
    for index, run in enumerate(runs, start=1):
        if not isinstance(run, dict):
            raise ManifestError(f"run {index} is not an object")
        run_id = run.get("run_id")
        if run_id != expected_ids[index - 1]:
            raise ManifestError(
                f"run {index} id {run_id!r} != expected {expected_ids[index - 1]!r}"
            )
        if run_id in seen:
            raise ManifestError(f"duplicate run_id {run_id}")
        seen.add(str(run_id))
        if run.get("strategy_id") not in strategy_ids:
            raise ManifestError(f"unknown strategy_id in {run_id}")
        if run.get("variant_id") not in variant_ids:
            raise ManifestError(f"unknown variant_id in {run_id}")
        if run.get("index") != index:
            raise ManifestError(f"run {run_id} index mismatch")

    recorded = manifest.get("manifest_sha256")
    recomputed = sha256_json(
        {key: value for key, value in manifest.items() if key != "manifest_sha256"}
    )
    if recorded != recomputed:
        raise ManifestError("manifest_sha256 does not match canonical content")


def write_manifest(
    path: Path, manifest: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Validate and write a manifest to `path`."""
    payload = generate_manifest() if manifest is None else manifest
    validate_manifest(payload)
    atomic_write_json(path, payload)
    return payload


def load_manifest(path: Path) -> dict[str, Any]:
    """Load and validate a manifest from disk."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ManifestError("manifest root must be an object")
    validate_manifest(raw)
    return raw

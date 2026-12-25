"""Deterministic 162-run trade-management experiment harness.

This package builds the first committed pre-registration for PHASE-07 /
APEX-TM-162. The original matrix was never stored in Git (`design.md` cited
by PR #20 is absent; blocker B-162). Dimensions below are taken only from
already-documented artefacts. No performance claim is made here.
"""

from __future__ import annotations

from research.trade_management.hashes import sha256_bytes, sha256_file
from research.trade_management.manifest import (
    generate_manifest,
    validate_manifest,
    write_manifest,
)
from research.trade_management.runner import run_study
from research.trade_management.spec import RUN_COUNT, STUDY_ID

__all__ = [
    "RUN_COUNT",
    "STUDY_ID",
    "generate_manifest",
    "run_study",
    "sha256_bytes",
    "sha256_file",
    "validate_manifest",
    "write_manifest",
]

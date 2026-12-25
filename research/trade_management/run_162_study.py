"""CLI for the deterministic 162-run trade-management harness."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
for path in (str(REPO_ROOT), str(SRC_ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

from research.trade_management.config import StudyConfig, parse_cli_datetime  # noqa: E402
from research.trade_management.costs import load_cost_profile  # noqa: E402
from research.trade_management.manifest import (  # noqa: E402
    generate_manifest,
    validate_manifest,
    write_manifest,
)
from research.trade_management.runner import run_study  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    """Return the study CLI parser."""
    parser = argparse.ArgumentParser(
        description=(
            "Deterministic, checkpointed, resumable 162-run trade-management "
            "harness. Does not place orders and does not claim performance."
        )
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help=(
            "Local Exness parquet root containing {CANONICAL}/{CANONICAL}_{TF}.parquet"
        ),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Directory for manifest, checkpoints, registry, and hashes",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip completed checkpoints whose SHA-256 digests verify",
    )
    parser.add_argument(
        "--max-workers",
        type=int,
        default=1,
        help="Worker processes for independent runs (default: 1)",
    )
    parser.add_argument(
        "--mode",
        choices=("synthetic", "parquet"),
        default=None,
        help="synthetic fixture mode or local Exness parquet mode",
    )
    parser.add_argument(
        "--fixture",
        type=Path,
        default=None,
        help="Optional JSON bar fixture for synthetic mode",
    )
    parser.add_argument(
        "--manifest-only",
        action="store_true",
        help="Write and validate the 162-run manifest without executing runs",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional cap for smoke execution (does not change the manifest)",
    )
    parser.add_argument(
        "--start-date",
        default=None,
        help="Inclusive UTC start date or datetime (YYYY-MM-DD or ISO-8601)",
    )
    parser.add_argument(
        "--end-date",
        default=None,
        help="Inclusive UTC end date or datetime (YYYY-MM-DD or ISO-8601)",
    )
    parser.add_argument(
        "--trim-to-true-resolution",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "Trim a daily-bar-only prefix from intraday H4/H1/M15 files (default: true)"
        ),
    )
    parser.add_argument(
        "--contract-specs",
        type=Path,
        default=None,
        help="Optional Exness contract_specs.json with per-symbol tick/digit fields",
    )
    parser.add_argument(
        "--cost-profile",
        default="realistic",
        help="Cost profile name ('realistic', 'zero') or path to a JSON profile",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = build_parser().parse_args(argv)
    mode = args.mode
    if mode is None:
        mode = "parquet" if args.data_dir is not None else "synthetic"
    if args.manifest_only:
        manifest = generate_manifest()
        validate_manifest(manifest)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        write_manifest(args.output_dir / "manifest.json", manifest)
        print(
            json.dumps(
                {
                    "study_id": manifest["study_id"],
                    "run_count": manifest["run_count"],
                    "status": manifest["status"],
                    "manifest_sha256": manifest["manifest_sha256"],
                    "performance_claim": None,
                },
                indent=2,
            )
        )
        return 0
    if mode == "parquet" and args.data_dir is None:
        print("parquet mode requires --data-dir", file=sys.stderr)
        return 2
    load_cost_profile(args.cost_profile)
    config = StudyConfig(
        mode=mode,
        data_dir=args.data_dir,
        fixture_path=args.fixture,
        start_date=parse_cli_datetime(args.start_date),
        end_date=parse_cli_datetime(args.end_date),
        trim_to_true_resolution=bool(args.trim_to_true_resolution),
        contract_specs_path=args.contract_specs,
        cost_profile=args.cost_profile,
    )
    summary = run_study(
        output_dir=args.output_dir,
        mode=mode,
        data_dir=args.data_dir,
        fixture_path=args.fixture,
        resume=args.resume,
        max_workers=args.max_workers,
        limit=args.limit,
        config=config,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

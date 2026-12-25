"""CLI for the visual quantitative analytics pipeline."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from visual_analytics.pipeline import generate_visual_analytics


def build_parser() -> argparse.ArgumentParser:
    """Return the visual-analytics CLI parser."""
    parser = argparse.ArgumentParser(
        prog="visual_analytics",
        description=(
            "Generate reproducible charts, dashboards, and hashed tables from "
            "recorded APEX experiment outputs. Does not claim performance and "
            "does not enable live execution."
        ),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help=(
            "Directory for visualizations, dashboards, performance, data, and manifest"
        ),
    )
    parser.add_argument(
        "--tm-dir",
        type=Path,
        default=None,
        help="162-run harness output directory containing checkpoints/",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Path to preregistered_manifest.json (defaults to the committed manifest)",
    )
    parser.add_argument(
        "--dual-run-dir",
        type=Path,
        default=None,
        help="Optional dual-run output directory with JSON/CSV artefacts",
    )
    parser.add_argument(
        "--portfolio",
        type=Path,
        default=None,
        help="Optional portfolio JSON or CSV",
    )
    parser.add_argument(
        "--timestamp",
        default=None,
        help="Optional fixed UTC timestamp for reproducible manifests",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    command = "python -m visual_analytics " + " ".join(
        sys.argv[1:] if argv is None else argv
    )
    repo_root = Path(__file__).resolve().parents[2]
    result = generate_visual_analytics(
        output_dir=args.output_dir,
        tm_dir=args.tm_dir,
        manifest_path=args.manifest,
        dual_run_dir=args.dual_run_dir,
        portfolio_path=args.portfolio,
        timestamp=args.timestamp,
        command=command,
        repo_root=repo_root,
    )
    sys.stdout.write(f"wrote {result.manifest_path}\n")
    return 0

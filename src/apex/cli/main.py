"""Typed CLI entrypoint for Project APEX (Layer 8 composition root)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from apex import __version__
from apex.config import ApexSettings, load_config_file
from apex.domain import ConfigError
from apex.execution import ExecutionInterlock
from apex.observability import configure_logging, get_logger

__all__ = ["build_parser", "main"]


def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level `apex` argument parser."""
    parser = argparse.ArgumentParser(
        prog="apex",
        description="Project APEX production CLI.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"apex {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command")

    check_cmd = subparsers.add_parser(
        "check-config",
        help="Validate a versioned YAML/JSON configuration file.",
    )
    check_cmd.add_argument("path", type=Path, help="Path to YAML or JSON config file.")

    subparsers.add_parser(
        "status",
        help="Display runtime safety mode and default owner risk limits.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the APEX CLI and return a POSIX exit code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    configure_logging()
    logger = get_logger("apex.cli")

    if args.command == "check-config":
        try:
            settings = load_config_file(args.path)
        except ConfigError as exc:
            logger.error("Configuration validation failed: %s", exc)
            return 2
        logger.info(
            "Configuration valid (env=%s, broker=%s)",
            settings.environment,
            settings.broker_profile,
        )
        return 0

    if args.command == "status":
        settings = ApexSettings()
        interlock = ExecutionInterlock(settings.execution_safety)
        logger.info(
            "APEX %s status: env=%s execution_mode=%s",
            __version__,
            settings.environment,
            interlock.mode,
        )
        return 0

    parser.print_help()
    return 0

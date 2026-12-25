"""CLI entrypoint to run Project APEX Engine 02 live shadow service."""

from __future__ import annotations

import argparse
import logging
import subprocess
from pathlib import Path

from apexlive.feed import BinancePublicAdapter, DataFeedAdapter
from apexlive.runner import ShadowService

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PROFILE = REPO_ROOT / "research" / "brokers" / "profiles" / "exness-standard-cent.json"
DEFAULT_FORECAST = REPO_ROOT / "research" / "live" / "forecasts" / "T09_btc_cent_forecast.json"
DEFAULT_OUTPUT = Path("/workspace/apex-shadow")
DEFAULT_FORECAST_SHA = "60cf4029157bb6573d61cfc88bd7d3d667398b4c"


def _git_head_sha() -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True, stderr=subprocess.DEVNULL
        )
        return out.strip()
    except Exception:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Project APEX Engine 02 live shadow service.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    parser.add_argument("--forecast", type=Path, default=DEFAULT_FORECAST)
    parser.add_argument("--forecast-sha", type=str, default=DEFAULT_FORECAST_SHA)
    parser.add_argument("--poll-seconds", type=float, default=60.0)
    parser.add_argument("--once", action="store_true", help="Run a single poll cycle and exit.")
    parser.add_argument(
        "--candidates",
        action="store_true",
        help=(
            "Also run the pre-registered P1-P3 shadow candidates, the equal-weight portfolio "
            "and the logging-only challengers (paper only, no orders)."
        ),
    )
    parser.add_argument(
        "--no-mt5",
        action="store_true",
        help="Do not configure the MT5 bridge feed (MT5-fed candidates are skipped).",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    registry = None
    config_ids = None
    feeds: dict[str, DataFeedAdapter] | None = None
    if args.candidates:
        from apexlive.registry import build_shadow_candidates_registry

        registry = build_shadow_candidates_registry()
        feeds = {}
        if not args.no_mt5:
            from apexlive.mt5_client import bridge_factory
            from apexlive.mt5_feed import Mt5BridgeAdapter

            feeds["mt5"] = Mt5BridgeAdapter(bridge_factory=bridge_factory)
        config_ids = [
            s.config_id for s in registry.list_specs() if s.feed == "binance" or "mt5" in feeds
        ]
    service = ShadowService(
        output_dir=args.output_dir,
        profile_path=args.profile,
        forecast_path=args.forecast,
        forecast_commit_sha=args.forecast_sha,
        code_commit_sha=_git_head_sha(),
        feed=BinancePublicAdapter(),
        config_ids=config_ids,
        registry=registry,
        feeds=feeds,
        enable_portfolio=bool(args.candidates and feeds),
    )
    if args.once:
        hb = service.run_once()
        logging.getLogger("apexlive.cli").info("Single cycle complete: %s", hb)
    else:
        service.run_forever(poll_interval_s=args.poll_seconds)


if __name__ == "__main__":
    main()

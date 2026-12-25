"""CLI entrypoint to generate live shadow monitor report and alarms."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from apexlive.monitor import evaluate_shadow_dir, render_daily_summary_markdown

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_FORECAST = REPO_ROOT / "research" / "live" / "forecasts" / "T09_btc_cent_forecast.json"
DEFAULT_OUTPUT = Path("/workspace/apex-shadow")


def main() -> None:
    parser = argparse.ArgumentParser(description="Monitor Project APEX Engine 02 live shadow.")
    parser.add_argument("--shadow-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--forecast", type=Path, default=DEFAULT_FORECAST)
    parser.add_argument("--write", action="store_true", help="Write summary files into reports/.")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of Markdown.")
    args = parser.parse_args()

    summary = evaluate_shadow_dir(shadow_dir=args.shadow_dir, forecast_path=args.forecast)
    if args.write:
        reports_dir = args.shadow_dir / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        (reports_dir / "latest_summary.json").write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf-8"
        )
        (reports_dir / "latest_summary.md").write_text(
            render_daily_summary_markdown(summary) + "\n", encoding="utf-8"
        )

    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(render_daily_summary_markdown(summary))

    if summary["critical_alarms"] > 0:
        sys.exit(2)


if __name__ == "__main__":
    main()

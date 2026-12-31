"""Command-line entry point for the dual-run comparison harness."""

from __future__ import annotations

import sys

# Running this file as a script puts ``research/dual_run`` on sys.path[0],
# which shadows the stdlib ``types`` module with ``dual_run/types.py``.
_DUAL_RUN_DIR = __file__.replace("\\", "/").rsplit("/", 1)[0]
_RESEARCH_ROOT = _DUAL_RUN_DIR.rsplit("/", 1)[0]
sys.path = [
    entry
    for entry in sys.path
    if entry
    and not (
        entry.replace("\\", "/").rstrip("/").endswith("/dual_run")
        or entry.replace("\\", "/").rstrip("/") == "dual_run"
    )
]
if _RESEARCH_ROOT not in sys.path:
    sys.path.insert(0, _RESEARCH_ROOT)

import argparse  # noqa: E402
from pathlib import Path  # noqa: E402

from dual_run.books import resolve_books  # noqa: E402
from dual_run.loader import DualRunDataError  # noqa: E402
from dual_run.runner import run_dual_run  # noqa: E402
from dual_run.types import DEFAULT_START_DATE, DualRunConfig  # noqa: E402


def _parse_books(raw: str | None) -> tuple[str, ...] | None:
    if raw is None or not raw.strip():
        return None
    books = tuple(part.strip() for part in raw.split(",") if part.strip())
    return books or None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dual_run",
        description=(
            "Replay identical historical bars through apex.runtime and the "
            "unmodified apexbt/apexlive reference engines."
        ),
    )
    parser.add_argument("--data-dir", required=True, help="Historical dataset root")
    parser.add_argument(
        "--start-date",
        default=DEFAULT_START_DATE,
        help="Inclusive UTC evaluation start date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--end-date",
        default=None,
        help="Inclusive UTC evaluation end date (YYYY-MM-DD); default last bar",
    )
    parser.add_argument(
        "--output-dir",
        required=True,
        help="Directory for dual-run artefacts",
    )
    parser.add_argument(
        "--books",
        default=None,
        help="Comma-separated book ids (default: all pre-registered books)",
    )
    parser.add_argument(
        "--max-workers",
        type=int,
        default=1,
        help="Number of worker processes for per-book replay (default: 1).",
    )
    parser.add_argument(
        "--warmup-bars",
        type=int,
        default=None,
        help="Override per-book warmup bar counts",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        books = _parse_books(args.books)
        if books is not None:
            resolve_books(books)
        if args.warmup_bars is not None and args.warmup_bars < 0:
            msg = "--warmup-bars must be >= 0"
            raise DualRunDataError(msg)
        data_dir = Path(args.data_dir)
        if not data_dir.is_dir():
            msg = f"Data directory does not exist: {data_dir}"
            raise DualRunDataError(msg)
        config = DualRunConfig(
            data_dir=str(data_dir),
            start_date=str(args.start_date),
            end_date=None if args.end_date is None else str(args.end_date),
            output_dir=str(Path(args.output_dir)),
            warmup_bars=args.warmup_bars,
            books=books,
        )
        result = run_dual_run(config, max_workers=max(1, int(args.max_workers)))
    except (DualRunDataError, KeyError, FileNotFoundError) as exc:
        print(f"dual_run error: {exc}", file=sys.stderr)
        return 2
    print(result.get("output_dir", args.output_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

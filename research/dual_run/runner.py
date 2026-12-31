"""Orchestrate identical-bar dual-run replay across runtime and reference engines."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dual_run.books import resolve_books
from dual_run.loader import (
    DualRunDataError,
    LoadedBookBars,
    end_of_utc_date,
    load_book_bars,
    parse_utc_date,
    resolve_end_datetime,
)
from dual_run.reference_adapter import live_venv_python, replay_reference_book
from dual_run.runtime_adapter import replay_runtime_book
from dual_run.safety import assert_pipeline_refuses_live, assert_simulated_only
from dual_run.types import DualRunBook, DualRunConfig, InputFileRecord

_REPO_ROOT = Path(__file__).resolve().parents[2]


def git_sha(repo_root: Path | None = None) -> str:
    """Return ``git rev-parse HEAD`` from the repo root, or ``unknown``."""
    root = _REPO_ROOT if repo_root is None else repo_root
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],  # noqa: S607
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    sha = completed.stdout.strip()
    return sha if sha else "unknown"


def _unique_input_files(
    records: list[InputFileRecord],
) -> tuple[InputFileRecord, ...]:
    seen: dict[str, InputFileRecord] = {}
    for record in records:
        seen.setdefault(record.path, record)
    return tuple(seen[path] for path in sorted(seen))


def _load_all_books(
    config: DualRunConfig,
    books: tuple[DualRunBook, ...],
    *,
    start: datetime,
) -> tuple[dict[str, LoadedBookBars], datetime]:
    data_dir = Path(config.data_dir)
    warmup = config.warmup_bars if config.warmup_bars is not None else None
    if config.end_date is not None:
        end = end_of_utc_date(config.end_date)
        loaded = {
            book.book_id: load_book_bars(
                data_dir,
                book,
                start=start,
                end=end,
                warmup_bars=warmup,
            )
            for book in books
        }
        return loaded, end

    # Discover the last available primary bar, then slice every book to that end.
    probe_end = datetime.max.replace(tzinfo=UTC)
    probed = {
        book.book_id: load_book_bars(
            data_dir,
            book,
            start=start,
            end=probe_end,
            warmup_bars=warmup,
        )
        for book in books
    }
    end = resolve_end_datetime(
        {
            book.book_id: probed[book.book_id].bars_by_symbol[book.symbol]
            for book in books
        },
        None,
    )
    loaded = {
        book.book_id: load_book_bars(
            data_dir,
            book,
            start=start,
            end=end,
            warmup_bars=warmup,
        )
        for book in books
    }
    return loaded, end


def _run_one_book(
    book: DualRunBook,
    loaded_book: LoadedBookBars,
    *,
    start: datetime,
    end: datetime,
    initial_equity_usd: float,
    warmup: int,
) -> dict[str, Any]:
    from dual_run.metrics import compare_book_traces

    with tempfile.TemporaryDirectory(
        prefix=f"dual_run_runtime_{book.book_id}_"
    ) as tmp:
        runtime_trace = replay_runtime_book(
            book,
            loaded_book.bars_by_symbol,
            start=start,
            end=end,
            state_dir=tmp,
            initial_equity_usd=initial_equity_usd,
            warmup_bars=warmup,
        )
    apexbt_trace, apexlive_trace = replay_reference_book(
        book,
        loaded_book.bars_by_symbol,
        start=start,
        end=end,
        initial_equity_usd=initial_equity_usd,
    )
    return compare_book_traces(runtime_trace, apexbt_trace, apexlive_trace)


def run_dual_run(config: DualRunConfig, *, max_workers: int = 1) -> dict[str, Any]:
    """Replay identical bars through apex.runtime, apexbt, and apexlive.

    Fail-closed: missing data, a missing live venv, or an engine error abort
    the run. This function never fabricates 2025-to-present Exness metrics.
    """
    from dual_run.artefacts import write_artefacts
    from dual_run.metrics import aggregate_parity

    assert_simulated_only()
    assert_pipeline_refuses_live()
    live_venv_python(_REPO_ROOT)

    books = resolve_books(config.books)
    start = parse_utc_date(config.start_date)
    loaded, end = _load_all_books(config, books, start=start)

    output_dir = Path(config.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    input_files: list[InputFileRecord] = []
    for book in books:
        input_files.extend(loaded[book.book_id].input_files)

    if max_workers > 1 and len(books) > 1:
        workers = min(max_workers, len(books))
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(
                    _run_one_book,
                    book,
                    loaded[book.book_id],
                    start=start,
                    end=end,
                    initial_equity_usd=config.initial_equity_usd,
                    warmup=(
                        config.warmup_bars
                        if config.warmup_bars is not None
                        else book.warmup_bars
                    ),
                )
                for book in books
            ]
            book_results = [fut.result() for fut in futures]
    else:
        book_results = [
            _run_one_book(
                book,
                loaded[book.book_id],
                start=start,
                end=end,
                initial_equity_usd=config.initial_equity_usd,
                warmup=(
                    config.warmup_bars
                    if config.warmup_bars is not None
                    else book.warmup_bars
                ),
            )
            for book in books
        ]

    parity = aggregate_parity(book_results)
    artefacts = write_artefacts(
        output_dir=output_dir,
        config=config,
        git_sha=git_sha(_REPO_ROOT),
        input_files=_unique_input_files(input_files),
        parity=parity,
        extra_manifest={
            "resolved_start": start.astimezone(UTC).isoformat(),
            "resolved_end": end.astimezone(UTC).isoformat(),
            "book_ids": [book.book_id for book in books],
            "initial_equity_usd": config.initial_equity_usd,
        },
    )
    return {
        "output_dir": str(output_dir),
        "artefacts": artefacts,
        "parity": parity,
        "book_ids": [book.book_id for book in books],
        "start": start.astimezone(UTC).isoformat(),
        "end": end.astimezone(UTC).isoformat(),
    }


# Re-export for CLI error mapping.
__all__ = ["DualRunDataError", "git_sha", "run_dual_run"]

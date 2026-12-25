"""Read-only historical bar loader for the dual-run comparison harness.

Resolves dataset files under ``--data-dir``, loads them through
``apex.data.HistoricalBarLoader``, converts ``apex.domain.Bar`` rows into
``CanonicalBar`` series, and proves the files were not mutated.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from apex.data import HistoricalBarLoader
from apex.domain import Bar, DataQualityError
from dual_run.types import CanonicalBar, DualRunBook, InputFileRecord

_LAYOUT_SUFFIXES: tuple[str, ...] = (".parquet", ".csv", ".jsonl")
_HASH_CHUNK_BYTES = 1024 * 1024


class DualRunDataError(ValueError):
    """Raised when required dual-run input data is missing or unusable."""


@dataclass(frozen=True, slots=True)
class LoadedBookBars:
    """Identical canonical bars and hashed inputs for one dual-run book."""

    book_id: str
    bars_by_symbol: dict[str, tuple[CanonicalBar, ...]]
    input_files: tuple[InputFileRecord, ...]
    start: datetime
    end: datetime
    warmup_bars: int


def sha256_file(path: Path) -> str:
    """Return the SHA-256 hex digest of ``path`` without mutating it."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(_HASH_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def resolve_dataset_file(data_dir: Path, symbol: str, timeframe: str) -> Path:
    """Resolve one symbol/timeframe file using the dual-run layout order.

    Layouts, first match wins:
    1. ``{data_dir}/{SYMBOL}/{SYMBOL}_{TF}.parquet|.csv|.jsonl``
    2. ``{data_dir}/{SYMBOL}_{TF}.parquet|.csv|.jsonl``
    3. ``{data_dir}/parquet/{SYMBOL}/{SYMBOL}_{TF}.parquet``
    """
    root = data_dir
    sym = symbol.strip().upper()
    tf = timeframe.strip().upper()
    candidates: list[Path] = []
    for suffix in _LAYOUT_SUFFIXES:
        candidates.append(root / sym / f"{sym}_{tf}{suffix}")
    for suffix in _LAYOUT_SUFFIXES:
        candidates.append(root / f"{sym}_{tf}{suffix}")
    candidates.append(root / "parquet" / sym / f"{sym}_{tf}.parquet")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    tried = ", ".join(str(path) for path in candidates)
    msg = f"Required dataset file missing for {sym} {tf} under {root}. Tried: {tried}"
    raise DualRunDataError(msg)


def bar_to_canonical(bar: Bar) -> CanonicalBar:
    """Convert an ``apex.domain.Bar`` into a dual-run ``CanonicalBar``."""
    return CanonicalBar(
        symbol=bar.symbol,
        timeframe=bar.timeframe.value,
        timestamp=bar.timestamp.astimezone(UTC),
        open=bar.open,
        high=bar.high,
        low=bar.low,
        close=bar.close,
        volume=bar.volume,
        spread=bar.spread,
    )


def parse_utc_date(value: str) -> datetime:
    """Parse ``YYYY-MM-DD`` as midnight UTC."""
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        msg = f"Invalid date {value!r}; expected YYYY-MM-DD"
        raise DualRunDataError(msg) from exc
    return parsed.replace(tzinfo=UTC)


def end_of_utc_date(value: str) -> datetime:
    """Return the last instant of ``YYYY-MM-DD`` in UTC."""
    return parse_utc_date(value) + timedelta(days=1) - timedelta(microseconds=1)


def last_bar_timestamp(bars: Sequence[CanonicalBar]) -> datetime:
    """Return the last bar timestamp, failing closed on an empty series."""
    if not bars:
        msg = "Cannot resolve last bar timestamp from an empty series"
        raise DualRunDataError(msg)
    return bars[-1].timestamp.astimezone(UTC)


def _load_full_series(
    loader: HistoricalBarLoader,
    path: Path,
    symbol: str,
    timeframe: str,
) -> tuple[CanonicalBar, ...]:
    try:
        loaded = loader.load_file(path, symbol=symbol, timeframe=timeframe)
    except DataQualityError as exc:
        msg = f"Failed to load {symbol} {timeframe} from {path}: {exc}"
        raise DualRunDataError(msg) from exc
    return tuple(bar_to_canonical(bar) for bar in loaded)


def slice_primary_series(
    bars: Sequence[CanonicalBar],
    *,
    start: datetime,
    end: datetime,
    warmup_bars: int,
    symbol: str,
    timeframe: str,
) -> tuple[CanonicalBar, ...]:
    """Keep warmup bars before ``start`` and the evaluation window through ``end``."""
    if warmup_bars < 0:
        msg = f"warmup_bars must be >= 0, got {warmup_bars}"
        raise DualRunDataError(msg)
    start_u = start.astimezone(UTC)
    end_u = end.astimezone(UTC)
    before = [bar for bar in bars if bar.timestamp.astimezone(UTC) < start_u]
    window = [bar for bar in bars if start_u <= bar.timestamp.astimezone(UTC) <= end_u]
    if not window:
        msg = (
            f"No {symbol} {timeframe} bars in evaluation window "
            f"[{start_u.isoformat()}, {end_u.isoformat()}]"
        )
        raise DualRunDataError(msg)
    warmup = before[-warmup_bars:] if warmup_bars else []
    return tuple(warmup + window)


def slice_aux_series(
    bars: Sequence[CanonicalBar],
    *,
    window_start: datetime,
    end: datetime,
    symbol: str,
    timeframe: str,
) -> tuple[CanonicalBar, ...]:
    """Keep auxiliary bars covering the primary warmup-plus-eval time span."""
    start_u = window_start.astimezone(UTC)
    end_u = end.astimezone(UTC)
    sliced = tuple(
        bar for bar in bars if start_u <= bar.timestamp.astimezone(UTC) <= end_u
    )
    if not sliced:
        msg = (
            f"No auxiliary {symbol} {timeframe} bars covering "
            f"[{start_u.isoformat()}, {end_u.isoformat()}]"
        )
        raise DualRunDataError(msg)
    return sliced


def _record_for(path: Path, symbol: str, timeframe: str, rows: int) -> InputFileRecord:
    resolved = path.resolve()
    return InputFileRecord(
        path=str(resolved),
        sha256=sha256_file(resolved),
        symbol=symbol.strip().upper(),
        timeframe=timeframe.strip().upper(),
        rows=rows,
        bytes=resolved.stat().st_size,
    )


def _assert_hashes_unchanged(records: Sequence[InputFileRecord]) -> None:
    for record in records:
        path = Path(record.path)
        if not path.is_file():
            msg = f"Input file disappeared after load: {path}"
            raise DualRunDataError(msg)
        current = sha256_file(path)
        if current != record.sha256:
            msg = (
                f"Input file hash changed after load (read-only proof failed): "
                f"{path} before={record.sha256} after={current}"
            )
            raise DualRunDataError(msg)
        current_bytes = path.stat().st_size
        if current_bytes != record.bytes:
            msg = (
                f"Input file size changed after load (read-only proof failed): "
                f"{path} before={record.bytes} after={current_bytes}"
            )
            raise DualRunDataError(msg)


def load_book_bars(
    data_dir: str | Path,
    book: DualRunBook,
    *,
    start: datetime,
    end: datetime,
    warmup_bars: int | None = None,
) -> LoadedBookBars:
    """Load identical canonical bars for one book, including warmup history.

    Never writes into ``data_dir``. Re-hashes every input file after load and
    raises if any digest changed.
    """
    root = Path(data_dir)
    if not root.is_dir():
        msg = f"Data directory does not exist: {root}"
        raise DualRunDataError(msg)

    warmup = book.warmup_bars if warmup_bars is None else warmup_bars
    loader = HistoricalBarLoader(data_root=root)
    symbols = (book.symbol, *book.aux_symbols)
    resolved_paths: dict[str, Path] = {}
    full_series: dict[str, tuple[CanonicalBar, ...]] = {}
    records: list[InputFileRecord] = []

    for symbol in symbols:
        path = resolve_dataset_file(root, symbol, book.timeframe)
        resolved_paths[symbol] = path
        series = _load_full_series(loader, path, symbol, book.timeframe)
        if not series:
            msg = f"Dataset {path} for {symbol} {book.timeframe} is empty"
            raise DualRunDataError(msg)
        full_series[symbol] = series
        records.append(_record_for(path, symbol, book.timeframe, rows=len(series)))

    primary = slice_primary_series(
        full_series[book.symbol],
        start=start,
        end=end,
        warmup_bars=warmup,
        symbol=book.symbol,
        timeframe=book.timeframe,
    )
    bars_by_symbol: dict[str, tuple[CanonicalBar, ...]] = {book.symbol: primary}
    window_start = primary[0].timestamp
    for aux in book.aux_symbols:
        bars_by_symbol[aux] = slice_aux_series(
            full_series[aux],
            window_start=window_start,
            end=end,
            symbol=aux,
            timeframe=book.timeframe,
        )

    frozen_records = tuple(records)
    _assert_hashes_unchanged(frozen_records)
    return LoadedBookBars(
        book_id=book.book_id,
        bars_by_symbol=bars_by_symbol,
        input_files=frozen_records,
        start=start.astimezone(UTC),
        end=end.astimezone(UTC),
        warmup_bars=warmup,
    )


def resolve_end_datetime(
    loaded_primary: Mapping[str, Sequence[CanonicalBar]],
    end_date: str | None,
) -> datetime:
    """Resolve the inclusive evaluation end from CLI input or last bars."""
    if end_date:
        return end_of_utc_date(end_date)
    lasts = [last_bar_timestamp(series) for series in loaded_primary.values() if series]
    if not lasts:
        msg = "Cannot resolve end date: no primary bars were loaded"
        raise DualRunDataError(msg)
    return max(lasts)

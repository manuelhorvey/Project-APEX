"""Historical Parquet / CSV / JSONL bar loader and manifest reader.

Ports `research/gate3/harness/src/apexbt/data.py` including nanosecond-UTC
timestamp normalization, manifest resolution, and strict OHLCV schema validation.
"""

from __future__ import annotations

import csv
import importlib
import json
import math
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from apex.data.quality import is_bar_ohlc_valid
from apex.data.timeframes import (
    normalize_timestamp_ns,
    ns_to_utc_datetime,
    parse_timeframe,
)
from apex.domain import Bar, DataQualityError, Timeframe
from apex.observability import MetricsRegistry, get_logger

__all__ = [
    "HistoricalBarLoader",
    "ManifestEntry",
    "default_data_root",
    "load_manifest",
    "resolve_dataset_path",
    "validate_ohlc_sequence",
]

_LOGGER = get_logger("apex.data.historical")
_REQUIRED_FIELDS = ("ts", "open", "high", "low", "close")
_SUPPORTED_SUFFIXES = (".parquet", ".jsonl", ".csv")


def default_data_root() -> Path:
    """Return `$APEX_DATA_ROOT` when set, else `<repo>/research/gate3/data`."""
    env = os.environ.get("APEX_DATA_ROOT")
    if env:
        return Path(env)
    repo_root = Path(__file__).resolve().parents[3]
    return repo_root / "research" / "gate3" / "data"


@dataclass(frozen=True, slots=True)
class ManifestEntry:
    """Single dataset entry parsed from `manifest.json`."""

    symbol: str
    timeframe: Timeframe
    path: Path
    source: str = ""
    rows: int | None = None


def load_manifest(
    data_root: str | Path | None = None,
) -> dict[tuple[str, Timeframe], ManifestEntry]:
    """Read `manifest.json` from `data_root` when present.

    Supports all three manifest layouts used across Gate 3 and Exness exports:
    a top-level list, `{"files": [...]}` / `{"datasets": [...]}`, or
    `{"symbols": {SYM: {TF: ...}}}`.
    """
    root = Path(data_root) if data_root is not None else default_data_root()
    manifest_path = root / "manifest.json"
    if not manifest_path.exists():
        return {}

    try:
        raw: Any = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        msg = f"Failed to parse manifest at {manifest_path}: {exc}"
        raise DataQualityError(msg) from exc

    records: list[dict[str, Any]] = []
    if isinstance(raw, list):
        records = [r for r in raw if isinstance(r, dict)]
    elif isinstance(raw, dict):
        if isinstance(raw.get("files"), list):
            records = [r for r in raw["files"] if isinstance(r, dict)]
        elif isinstance(raw.get("datasets"), list):
            records = [r for r in raw["datasets"] if isinstance(r, dict)]
        elif isinstance(raw.get("symbols"), dict):
            for sym, tfs in raw["symbols"].items():
                if not isinstance(tfs, dict):
                    continue
                for tf_key, info in tfs.items():
                    rec: dict[str, Any] = (
                        dict(info) if isinstance(info, dict) else {"path": info}
                    )
                    rec.setdefault("symbol", sym)
                    rec.setdefault("timeframe", tf_key)
                    records.append(rec)

    entries: dict[tuple[str, Timeframe], ManifestEntry] = {}
    for rec in records:
        sym = str(rec.get("symbol") or rec.get("canonical") or "").strip().upper()
        tf_raw = str(rec.get("timeframe") or "").strip().upper()
        rel_path = rec.get("path") or rec.get("file") or rec.get("parquet_path")
        if not sym or not tf_raw or not rel_path:
            continue
        try:
            tf = parse_timeframe(tf_raw)
        except DataQualityError:
            continue
        resolved = Path(str(rel_path))
        if not resolved.is_absolute():
            resolved = root / resolved
        rows_val = rec.get("rows")
        entries[(sym, tf)] = ManifestEntry(
            symbol=sym,
            timeframe=tf,
            path=resolved,
            source=str(rec.get("source", "")),
            rows=int(rows_val) if rows_val is not None else None,
        )
    return entries


def resolve_dataset_path(
    symbol: str,
    timeframe: Timeframe | str,
    data_root: str | Path | None = None,
) -> Path:
    """Resolve the on-disk Parquet, JSONL, or CSV dataset path for a symbol/TF."""
    root = Path(data_root) if data_root is not None else default_data_root()
    sym = symbol.strip().upper()
    tf = parse_timeframe(timeframe)

    manifest = load_manifest(root)
    entry = manifest.get((sym, tf))
    if entry is not None and entry.path.exists():
        return entry.path

    candidates: list[Path] = []
    for ext in _SUPPORTED_SUFFIXES:
        candidates.extend(
            [
                root / f"{sym}_{tf.value}{ext}",
                root / "parquet" / f"{sym}_{tf.value}{ext}",
                root / sym / f"{tf.value}{ext}",
            ]
        )
    for candidate in candidates:
        if candidate.exists():
            return candidate

    msg = f"No historical dataset found for {sym} {tf.value} under {root}"
    raise DataQualityError(msg)


def validate_ohlc_sequence(
    bars: Sequence[Bar],
    *,
    source: str = "historical",
) -> tuple[Bar, ...]:
    """Validate strict monotonic UTC ordering and OHLCV invariants; fail closed."""
    if not bars:
        msg = f"Dataset {source!r} is empty"
        raise DataQualityError(msg)

    prev_ns: int | None = None
    out: list[Bar] = []
    for idx, bar in enumerate(bars):
        if not is_bar_ohlc_valid(bar):
            msg = f"Dataset {source!r} row {idx} failed OHLCV invariants: {bar}"
            raise DataQualityError(msg)
        ts_ns = normalize_timestamp_ns(bar.timestamp)
        if prev_ns is not None:
            if ts_ns == prev_ns:
                msg = f"Dataset {source!r} contains duplicate timestamp at row {idx}"
                raise DataQualityError(msg)
            if ts_ns < prev_ns:
                msg = (
                    f"Dataset {source!r} timestamps are not strictly increasing "
                    f"at row {idx}"
                )
                raise DataQualityError(msg)
        prev_ns = ts_ns
        out.append(bar)
    return tuple(out)


def _row_to_bar(
    row: Mapping[str, Any],
    *,
    symbol: str,
    timeframe: Timeframe,
    source: str,
    row_idx: int,
) -> Bar:
    for col in _REQUIRED_FIELDS:
        if col not in row or row[col] is None or row[col] == "":
            msg = f"Dataset {source!r} row {row_idx} missing required column {col!r}"
            raise DataQualityError(msg)

    ts_ns = normalize_timestamp_ns(row["ts"])
    ts_dt = ns_to_utc_datetime(ts_ns)
    try:
        open_p = float(row["open"])
        high_p = float(row["high"])
        low_p = float(row["low"])
        close_p = float(row["close"])
        raw_vol = row.get("volume", 0.0)
        vol = 0.0 if raw_vol in (None, "") else float(raw_vol)
        raw_spread = row.get("spread")
        if raw_spread in (None, ""):
            spread: float | None = None
        else:
            parsed_spread = float(raw_spread)
            spread = None if math.isnan(parsed_spread) else parsed_spread
    except (TypeError, ValueError) as exc:
        msg = f"Dataset {source!r} row {row_idx} has non-numeric OHLCV field: {exc}"
        raise DataQualityError(msg) from exc

    try:
        return Bar(
            symbol=symbol,
            timeframe=timeframe,
            timestamp=ts_dt,
            open=open_p,
            high=high_p,
            low=low_p,
            close=close_p,
            volume=vol,
            spread=spread,
        )
    except ValueError as exc:
        msg = f"Dataset {source!r} row {row_idx} failed Bar validation: {exc}"
        raise DataQualityError(msg) from exc


def _read_parquet_rows(path: Path) -> list[dict[str, Any]]:
    try:
        pq: Any = importlib.import_module("pyarrow.parquet")
    except ImportError as exc:
        msg = (
            f"Cannot read Parquet file {path}: optional dependency 'pyarrow' "
            "is not installed"
        )
        raise DataQualityError(msg) from exc
    table = pq.read_table(path)
    py_dict: dict[str, list[Any]] = table.to_pydict()
    if not py_dict:
        return []
    columns = list(py_dict.keys())
    n_rows = len(py_dict[columns[0]])
    return [{col: py_dict[col][i] for col in columns} for i in range(n_rows)]


def _read_jsonl_rows(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line_no, raw_line in enumerate(
        path.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        line = raw_line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            msg = f"Invalid JSON in {path} line {line_no}: {exc}"
            raise DataQualityError(msg) from exc
        if not isinstance(obj, dict):
            msg = f"Expected JSON object in {path} line {line_no}"
            raise DataQualityError(msg)
        rows.append(obj)
    return rows


def _read_csv_rows(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return [dict(r) for r in reader]


class HistoricalBarLoader:
    """Historical dataset loader implementing `MarketDataFeed`."""

    def __init__(
        self,
        data_root: str | Path | None = None,
        *,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._data_root = (
            Path(data_root) if data_root is not None else default_data_root()
        )
        self._metrics = metrics

    @property
    def data_root(self) -> Path:
        """Return the configured dataset root directory."""
        return self._data_root

    def load_file(
        self,
        path: str | Path,
        symbol: str,
        timeframe: Timeframe | str,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> tuple[Bar, ...]:
        """Load, normalize to UTC-ns, validate, and optionally slice bars."""
        file_path = Path(path)
        sym = symbol.strip().upper()
        tf = parse_timeframe(timeframe)
        if not file_path.exists():
            msg = f"Historical data file does not exist: {file_path}"
            raise DataQualityError(msg)

        suffix = file_path.suffix.lower()
        if suffix == ".parquet":
            rows = _read_parquet_rows(file_path)
        elif suffix == ".jsonl":
            rows = _read_jsonl_rows(file_path)
        elif suffix == ".csv":
            rows = _read_csv_rows(file_path)
        else:
            msg = f"Unsupported historical dataset format {suffix!r} for {file_path}"
            raise DataQualityError(msg)

        bars = [
            _row_to_bar(
                row,
                symbol=sym,
                timeframe=tf,
                source=str(file_path),
                row_idx=idx,
            )
            for idx, row in enumerate(rows)
        ]
        validated = validate_ohlc_sequence(bars, source=str(file_path))

        start_ns = normalize_timestamp_ns(start) if start is not None else None
        end_ns = normalize_timestamp_ns(end) if end is not None else None
        if start_ns is not None or end_ns is not None:
            filtered = tuple(
                b
                for b in validated
                if (start_ns is None or normalize_timestamp_ns(b.timestamp) >= start_ns)
                and (end_ns is None or normalize_timestamp_ns(b.timestamp) <= end_ns)
            )
        else:
            filtered = validated

        if self._metrics is not None:
            self._metrics.inc("apex.data.historical.bars_loaded", float(len(filtered)))
        _LOGGER.debug(
            "Loaded historical bars",
            extra={
                "extra_fields": {
                    "symbol": sym,
                    "timeframe": tf.value,
                    "path": str(file_path),
                    "count": len(filtered),
                }
            },
        )
        return filtered

    def load_range(
        self,
        symbol: str,
        timeframe: Timeframe | str,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> tuple[Bar, ...]:
        """Resolve dataset path via manifest/root and load bars in UTC range."""
        tf = parse_timeframe(timeframe)
        path = resolve_dataset_path(symbol, tf, self._data_root)
        return self.load_file(path, symbol, tf, start=start, end=end)

    def fetch_bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        limit: int,
    ) -> tuple[Bar, ...]:
        """Return the most recent `limit` bars (implements `MarketDataFeed`)."""
        if limit <= 0:
            msg = f"limit must be positive, got {limit}"
            raise DataQualityError(msg)
        bars = self.load_range(symbol, timeframe)
        return bars[-limit:]

"""Durable SQLite (with optional Parquet / JSONL export) bar store.

Implements `BarStore` with idempotent nanosecond-UTC upserts and gap/duplicate
inspection helpers.
"""

from __future__ import annotations

import importlib
import json
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from apex.data.quality import BarGap, validate_bars
from apex.data.sessions import SessionSchedule
from apex.data.timeframes import (
    normalize_timestamp_ns,
    ns_to_utc_datetime,
    parse_timeframe,
)
from apex.domain import Bar, DataQualityError, Timeframe
from apex.observability import MetricsRegistry, get_logger

__all__ = [
    "SqliteBarStore",
]

_LOGGER = get_logger("apex.data.store")


class SqliteBarStore:
    """SQLite-backed `BarStore` with idempotent upserts and optional Parquet export."""

    def __init__(
        self,
        root_dir: str | Path,
        *,
        db_filename: str = "bars.sqlite",
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._root_dir = Path(root_dir)
        self._root_dir.mkdir(parents=True, exist_ok=True)
        self._parquet_dir = self._root_dir / "parquet"
        self._parquet_dir.mkdir(parents=True, exist_ok=True)
        self._db_path = self._root_dir / db_filename
        self._metrics = metrics
        self._init_db()

    @property
    def root_dir(self) -> Path:
        """Return the root storage directory."""
        return self._root_dir

    @property
    def db_path(self) -> Path:
        """Return the SQLite database path."""
        return self._db_path

    @property
    def parquet_dir(self) -> Path:
        """Return the directory used for Parquet/JSONL snapshots."""
        return self._parquet_dir

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bars (
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    timestamp_ns INTEGER NOT NULL,
                    open REAL NOT NULL,
                    high REAL NOT NULL,
                    low REAL NOT NULL,
                    close REAL NOT NULL,
                    volume REAL NOT NULL,
                    spread REAL,
                    PRIMARY KEY (symbol, timeframe, timestamp_ns)
                )
                """
            )
            conn.commit()

    def append(self, bars: Sequence[Bar]) -> int:
        """Persist bars idempotently; returns count of newly inserted rows.

        Existing rows with identical `(symbol, timeframe, timestamp_ns)` are
        updated in place without inflating the new-bar count unless values
        differ; duplicate timestamps within `bars` are deduplicated (last wins).
        """
        if not bars:
            return 0

        deduped: dict[tuple[str, str, int], Bar] = {}
        for bar in bars:
            key = (
                bar.symbol.upper(),
                bar.timeframe.value,
                normalize_timestamp_ns(bar.timestamp),
            )
            deduped[key] = bar

        inserted = 0
        with self._connect() as conn:
            for (sym, tf, ts_ns), bar in deduped.items():
                cur = conn.execute(
                    """
                    SELECT open, high, low, close, volume, spread
                    FROM bars
                    WHERE symbol = ? AND timeframe = ? AND timestamp_ns = ?
                    """,
                    (sym, tf, ts_ns),
                )
                existing = cur.fetchone()
                spread_val = None if bar.spread is None else float(bar.spread)
                row_vals = (
                    float(bar.open),
                    float(bar.high),
                    float(bar.low),
                    float(bar.close),
                    float(bar.volume),
                    spread_val,
                )
                if existing is None:
                    conn.execute(
                        """
                        INSERT INTO bars (
                            symbol, timeframe, timestamp_ns,
                            open, high, low, close, volume, spread
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (sym, tf, ts_ns, *row_vals),
                    )
                    inserted += 1
                elif tuple(existing) != row_vals:
                    conn.execute(
                        """
                        UPDATE bars
                        SET open = ?, high = ?, low = ?, close = ?,
                            volume = ?, spread = ?
                        WHERE symbol = ? AND timeframe = ? AND timestamp_ns = ?
                        """,
                        (*row_vals, sym, tf, ts_ns),
                    )
            conn.commit()

        if self._metrics is not None:
            self._metrics.inc("apex.data.store.bars_written", float(inserted))
        _LOGGER.debug(
            "Appended bars to SqliteBarStore",
            extra={
                "extra_fields": {
                    "input_count": len(bars),
                    "unique_count": len(deduped),
                    "inserted": inserted,
                }
            },
        )
        return inserted

    def load(
        self,
        symbol: str,
        timeframe: Timeframe,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> tuple[Bar, ...]:
        """Load stored bars sorted ascending within the optional UTC range."""
        sym = symbol.upper()
        tf = parse_timeframe(timeframe)
        clauses = ["symbol = ?", "timeframe = ?"]
        params: list[object] = [sym, tf.value]

        if start is not None:
            clauses.append("timestamp_ns >= ?")
            params.append(normalize_timestamp_ns(start))
        if end is not None:
            clauses.append("timestamp_ns <= ?")
            params.append(normalize_timestamp_ns(end))

        query = (
            "SELECT symbol, timeframe, timestamp_ns, "
            "open, high, low, close, volume, spread "
            "FROM bars WHERE " + " AND ".join(clauses) + " ORDER BY timestamp_ns ASC"
        )
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()

        return tuple(
            Bar(
                symbol=str(r[0]),
                timeframe=Timeframe(str(r[1])),
                timestamp=ns_to_utc_datetime(int(r[2])),
                open=float(r[3]),
                high=float(r[4]),
                low=float(r[5]),
                close=float(r[6]),
                volume=float(r[7]),
                spread=None if r[8] is None else float(r[8]),
            )
            for r in rows
        )

    def latest_timestamp(
        self,
        symbol: str,
        timeframe: Timeframe,
    ) -> datetime | None:
        """Return the latest stored bar timestamp in UTC, or None if empty."""
        sym = symbol.upper()
        tf = parse_timeframe(timeframe)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT MAX(timestamp_ns) FROM bars WHERE symbol = ? AND timeframe = ?",
                (sym, tf.value),
            ).fetchone()
        if row is None or row[0] is None:
            return None
        return ns_to_utc_datetime(int(row[0]))

    def detect_gaps(
        self,
        symbol: str,
        timeframe: Timeframe,
        *,
        schedule: SessionSchedule | None = None,
    ) -> tuple[BarGap, ...]:
        """Inspect stored bars and return all detected missing-bar gaps."""
        bars = self.load(symbol, timeframe)
        return validate_bars(bars, timeframe, schedule=schedule).gaps

    def export_jsonl(self, symbol: str, timeframe: Timeframe) -> Path:
        """Export stored bars to a portable UTC-ISO JSONL snapshot."""
        sym = symbol.upper()
        tf = parse_timeframe(timeframe)
        bars = self.load(sym, tf)
        path = self._parquet_dir / f"{sym}_{tf.value}.jsonl"
        lines = [
            json.dumps(
                {
                    "ts": b.timestamp.astimezone(UTC).isoformat(),
                    "open": b.open,
                    "high": b.high,
                    "low": b.low,
                    "close": b.close,
                    "volume": b.volume,
                    "spread": b.spread,
                }
            )
            for b in bars
        ]
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return path

    def export_parquet(self, symbol: str, timeframe: Timeframe) -> Path:
        """Export stored bars to Parquet using `pyarrow` when installed.

        Raises `DataQualityError` if `pyarrow` is unavailable in the runtime.
        """
        sym = symbol.upper()
        tf = parse_timeframe(timeframe)
        try:
            pa: Any = importlib.import_module("pyarrow")
            pq: Any = importlib.import_module("pyarrow.parquet")
        except ImportError as exc:
            msg = (
                "Parquet export requires optional dependency 'pyarrow'; "
                "install pyarrow or use export_jsonl()"
            )
            raise DataQualityError(msg) from exc

        bars = self.load(sym, tf)
        table = pa.table(
            {
                "ts": pa.array(
                    [normalize_timestamp_ns(b.timestamp) for b in bars],
                    type=pa.timestamp("ns", tz="UTC"),
                ),
                "open": pa.array([b.open for b in bars], type=pa.float64()),
                "high": pa.array([b.high for b in bars], type=pa.float64()),
                "low": pa.array([b.low for b in bars], type=pa.float64()),
                "close": pa.array([b.close for b in bars], type=pa.float64()),
                "volume": pa.array([b.volume for b in bars], type=pa.float64()),
                "spread": pa.array(
                    [b.spread for b in bars],
                    type=pa.float64(),
                ),
            }
        )
        path = self._parquet_dir / f"{sym}_{tf.value}.parquet"
        pq.write_table(table, path)
        return path

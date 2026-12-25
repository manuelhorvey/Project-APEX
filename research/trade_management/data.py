"""Bar loading for synthetic fixtures and local Exness parquet files."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from apex.domain import Bar, Timeframe

TIMEFRAME_HOURS: dict[str, float] = {
    "M15": 0.25,
    "H1": 1.0,
    "H4": 4.0,
    "D1": 24.0,
}


class DataError(FileNotFoundError):
    """Raised when required study bars cannot be loaded."""


def parquet_path(data_dir: Path, symbol: str, timeframe: str) -> Path:
    """Return ``{data_dir}/{CANONICAL}/{CANONICAL}_{TF}.parquet``."""
    return data_dir / symbol / f"{symbol}_{timeframe}.parquet"


def aux_parquet_path(data_dir: Path, aux_symbol: str, timeframe: str) -> Path:
    """Return the auxiliary-series parquet path for `aux_symbol`."""
    return parquet_path(data_dir, aux_symbol, timeframe)


def load_aux_parquet_bars(
    data_dir: Path, *, aux_symbol: str, timeframe: str
) -> tuple[Bar, ...] | None:
    """Load auxiliary bars when the parquet file is present; otherwise None."""
    if not aux_symbol:
        return None
    path = aux_parquet_path(data_dir, aux_symbol, timeframe)
    if not path.is_file():
        return None
    return load_parquet_bars(path, symbol=aux_symbol, timeframe=timeframe)


def align_aux_close(
    aux_bars: tuple[Bar, ...] | None, timestamp: datetime
) -> float | None:
    """Return the latest auxiliary close at or before `timestamp`."""
    if not aux_bars:
        return None
    chosen: float | None = None
    for bar in aux_bars:
        if bar.timestamp <= timestamp:
            chosen = float(bar.close)
        else:
            break
    return chosen


def synthetic_bars(
    *,
    symbol: str = "XAUUSD",
    timeframe: str = "H4",
    count: int = 32,
) -> tuple[Bar, ...]:
    """Build a deterministic synthetic OHLC path for smoke execution."""
    tf = Timeframe(timeframe)
    t0 = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
    step = timedelta(hours=TIMEFRAME_HOURS[timeframe])
    # Flat warmup, rally, then pullback so trailing/BE rules can fire.
    closes = (
        [2000.0] * 6
        + [2003.0, 2006.0, 2009.0, 2012.0, 2014.0, 2013.0, 2010.0, 2005.0, 2001.0]
        + [1999.0] * max(0, count - 15)
    )
    closes = closes[:count]
    bars: list[Bar] = []
    for i, close in enumerate(closes):
        open_ = closes[i - 1] if i > 0 else close
        bars.append(
            Bar(
                symbol=symbol,
                timeframe=tf,
                timestamp=t0 + step * i,
                open=open_,
                high=max(open_, close) + 1.0,
                low=min(open_, close) - 1.0,
                close=close,
                volume=1000.0,
                spread=0.20,
            )
        )
    return tuple(bars)


def write_synthetic_fixture(path: Path, bars: tuple[Bar, ...] | None = None) -> Path:
    """Write a JSON fixture of synthetic bars."""
    series = bars if bars is not None else synthetic_bars()
    payload = [
        {
            "symbol": bar.symbol,
            "timeframe": bar.timeframe.value,
            "timestamp": bar.timestamp.isoformat(),
            "open": bar.open,
            "high": bar.high,
            "low": bar.low,
            "close": bar.close,
            "volume": bar.volume,
            "spread": bar.spread,
        }
        for bar in series
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def load_json_bars(path: Path) -> tuple[Bar, ...]:
    """Load bars from a JSON fixture produced by `write_synthetic_fixture`."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise DataError(f"fixture {path} must be a non-empty JSON list")
    bars: list[Bar] = []
    for item in raw:
        bars.append(
            Bar(
                symbol=str(item["symbol"]),
                timeframe=Timeframe(str(item["timeframe"])),
                timestamp=datetime.fromisoformat(str(item["timestamp"])),
                open=float(item["open"]),
                high=float(item["high"]),
                low=float(item["low"]),
                close=float(item["close"]),
                volume=float(item.get("volume", 0.0)),
                spread=(None if item.get("spread") is None else float(item["spread"])),
            )
        )
    return tuple(bars)


def load_parquet_bars(path: Path, *, symbol: str, timeframe: str) -> tuple[Bar, ...]:
    """Load Exness parquet bars. Requires pyarrow or pandas."""
    if not path.is_file():
        raise DataError(f"missing parquet: {path}")
    rows = _read_parquet_rows(path)
    tf = Timeframe(timeframe)
    bars: list[Bar] = []
    for row in rows:
        ts = _coerce_ts(row["ts"])
        spread_raw = row.get("spread")
        bars.append(
            Bar(
                symbol=symbol,
                timeframe=tf,
                timestamp=ts,
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                volume=float(row.get("volume") or 0.0),
                spread=None if spread_raw is None else float(spread_raw),
            )
        )
    if not bars:
        raise DataError(f"parquet {path} contained no rows")
    return tuple(bars)


def _read_parquet_rows(path: Path) -> list[dict[str, Any]]:
    try:
        import pyarrow.parquet as pq  # type: ignore[import-not-found]
    except ImportError:
        pq = None
    if pq is not None:
        table = pq.read_table(path)
        rows = table.to_pylist()
        return [{str(key): value for key, value in row.items()} for row in rows]
    try:
        import pandas as pd  # type: ignore[import-untyped]
    except ImportError as exc:
        raise DataError(
            "Reading Exness parquet requires pyarrow or pandas. "
            "Install the parquet extra or the Gate 3 harness environment."
        ) from exc
    frame = pd.read_parquet(path)
    raw_records = frame.to_dict(orient="records")
    return [{str(key): value for key, value in row.items()} for row in raw_records]


def _coerce_ts(value: object) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
    text = str(value)
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)

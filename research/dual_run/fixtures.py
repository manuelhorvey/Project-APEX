"""Synthetic CSV fixtures for dual-run harness tests and optional CLI dry-run.

Bars are deterministic, timezone-aware UTC OHLCV series. Datasets are written
as CSV because parquet is gitignored and pyarrow is not in the root env.
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dual_run.types import CanonicalBar

__all__ = [
    "DEFAULT_FIXTURE_BARS",
    "DEFAULT_FIXTURE_START",
    "DEFAULT_FIXTURE_SYMBOL",
    "DEFAULT_FIXTURE_TIMEFRAME",
    "build_synthetic_bars",
    "write_synthetic_dataset",
]

DEFAULT_FIXTURE_SYMBOL = "BTCUSD"
DEFAULT_FIXTURE_TIMEFRAME = "H4"
DEFAULT_FIXTURE_BARS = 40
DEFAULT_FIXTURE_START = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)

_TIMEFRAME_DELTA: dict[str, timedelta] = {
    "M15": timedelta(minutes=15),
    "H1": timedelta(hours=1),
    "H4": timedelta(hours=4),
    "D1": timedelta(days=1),
}

_CSV_COLUMNS = ("ts", "open", "high", "low", "close", "volume", "spread")


def _bar_step(timeframe: str) -> timedelta:
    key = timeframe.strip().upper()
    try:
        return _TIMEFRAME_DELTA[key]
    except KeyError as exc:
        msg = f"Unsupported synthetic timeframe {timeframe!r}"
        raise ValueError(msg) from exc


def _require_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        msg = "Synthetic bar timestamps must be timezone-aware UTC"
        raise ValueError(msg)
    return value.astimezone(UTC)


def _iso_z(value: datetime) -> str:
    return _require_utc(value).isoformat().replace("+00:00", "Z")


def build_synthetic_bars(
    *,
    symbol: str = DEFAULT_FIXTURE_SYMBOL,
    timeframe: str = DEFAULT_FIXTURE_TIMEFRAME,
    n_bars: int = DEFAULT_FIXTURE_BARS,
    start: datetime | None = None,
    start_price: float = 100.0,
) -> tuple[CanonicalBar, ...]:
    """Return a deterministic OHLC series with timezone-aware UTC timestamps."""
    if n_bars < 1:
        msg = "n_bars must be >= 1"
        raise ValueError(msg)
    if start_price <= 0.0:
        msg = "start_price must be positive"
        raise ValueError(msg)

    origin = _require_utc(start if start is not None else DEFAULT_FIXTURE_START)
    step = _bar_step(timeframe)
    tf = timeframe.strip().upper()
    sym = symbol.strip().upper()
    bars: list[CanonicalBar] = []
    for index in range(n_bars):
        close = start_price + (index * 0.25)
        open_price = close - 0.10
        high = close + 0.20
        low = open_price - 0.20
        bars.append(
            CanonicalBar(
                symbol=sym,
                timeframe=tf,
                timestamp=origin + (step * index),
                open=open_price,
                high=high,
                low=low,
                close=close,
                volume=10.0 + float(index),
                spread=0.01,
            )
        )
    return tuple(bars)


def write_synthetic_csv(
    path: Path | str,
    bars: Sequence[CanonicalBar],
) -> Path:
    """Write ``bars`` as a HistoricalBarLoader-compatible CSV file."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    with file_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(_CSV_COLUMNS))
        writer.writeheader()
        for bar in bars:
            writer.writerow(
                {
                    "ts": _iso_z(bar.timestamp),
                    "open": f"{bar.open:.8f}",
                    "high": f"{bar.high:.8f}",
                    "low": f"{bar.low:.8f}",
                    "close": f"{bar.close:.8f}",
                    "volume": f"{bar.volume:.8f}",
                    "spread": "" if bar.spread is None else f"{bar.spread:.8f}",
                }
            )
    return file_path


def write_synthetic_dataset(
    data_dir: Path | str,
    *,
    symbol: str = DEFAULT_FIXTURE_SYMBOL,
    timeframe: str = DEFAULT_FIXTURE_TIMEFRAME,
    n_bars: int = DEFAULT_FIXTURE_BARS,
    start: datetime | None = None,
    start_price: float = 100.0,
    aux_symbols: Sequence[str] = (),
) -> tuple[Path, ...]:
    """Write ``{SYMBOL}_{TF}.csv`` files under ``data_dir`` and return the paths."""
    root = Path(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    symbols = (symbol, *tuple(aux_symbols))
    for offset, item in enumerate(symbols):
        bars = build_synthetic_bars(
            symbol=item,
            timeframe=timeframe,
            n_bars=n_bars,
            start=start,
            start_price=start_price + float(offset),
        )
        csv_path = root / f"{item.strip().upper()}_{timeframe.strip().upper()}.csv"
        written.append(write_synthetic_csv(csv_path, bars))
    return tuple(written)

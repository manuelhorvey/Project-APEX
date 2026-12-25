"""Parquet OHLC data loader, manifest reader, schema validator, and synthetic generator."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

REQUIRED_COLUMNS = ("ts", "open", "high", "low", "close")
# Location of this file: <repo>/research/gate3/harness/src/apexbt/data.py
_GATE3_DIR = Path(__file__).resolve().parents[3]
_REPO_ROOT = Path(__file__).resolve().parents[5]


def default_data_root() -> Path:
    """Gate 3 data root: ``$APEX_DATA_ROOT`` if set, else ``<repo>/research/gate3/data``."""
    env = os.environ.get("APEX_DATA_ROOT")
    return Path(env) if env else _GATE3_DIR / "data"


def default_profiles_dir() -> Path:
    """Broker profiles: ``$APEX_PROFILES_DIR`` if set, else ``<repo>/research/brokers/profiles``."""
    env = os.environ.get("APEX_PROFILES_DIR")
    return Path(env) if env else _REPO_ROOT / "research" / "brokers" / "profiles"


DEFAULT_DATA_ROOT = default_data_root()


def normalize_timestamps_utc_ns(ts: Any) -> pd.Series:
    """Return timestamps as a tz-aware UTC Series with nanosecond resolution.

    Parquet sources differ in resolution (for example ``datetime64[us, UTC]`` for BTCUSD and
    spread sidecars versus ``datetime64[ns, UTC]`` for HistData). Mixing resolutions is unsafe
    for code that reads the raw integer values, so every ``ts`` column is normalised to
    ``datetime64[ns, UTC]``.
    """
    series = ts if isinstance(ts, pd.Series) else pd.Series(ts)
    converted = pd.to_datetime(series, utc=True)
    return converted.dt.as_unit("ns")


class DataSchemaError(ValueError):
    """Raised when OHLC data fails schema or ordering validation."""


@dataclass(frozen=True, slots=True)
class ManifestEntry:
    symbol: str
    timeframe: str
    path: Path
    source: str = ""
    rows: int | None = None


def load_manifest(
    data_root: str | Path = DEFAULT_DATA_ROOT,
) -> dict[tuple[str, str], ManifestEntry]:
    """Read data/manifest.json when present; returns {(symbol, timeframe): ManifestEntry}."""
    root = Path(data_root)
    manifest_path = root / "manifest.json"
    if not manifest_path.exists():
        return {}

    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries: dict[tuple[str, str], ManifestEntry] = {}

    records: list[dict[str, Any]] = []
    if isinstance(raw, list):
        records = raw
    elif isinstance(raw, dict):
        if "files" in raw and isinstance(raw["files"], list):
            records = raw["files"]
        elif "datasets" in raw and isinstance(raw["datasets"], list):
            records = raw["datasets"]
        elif "symbols" in raw and isinstance(raw["symbols"], dict):
            for sym, tfs in raw["symbols"].items():
                if isinstance(tfs, dict):
                    for tf, info in tfs.items():
                        rec = dict(info) if isinstance(info, dict) else {"path": info}
                        rec.setdefault("symbol", sym)
                        rec.setdefault("timeframe", tf)
                        records.append(rec)

    for rec in records:
        sym = str(rec.get("symbol") or rec.get("canonical") or "").upper()
        tf = str(rec.get("timeframe") or "").upper()
        rel_path = rec.get("path") or rec.get("file") or rec.get("parquet_path")
        if not sym or not tf or not rel_path:
            continue
        p = Path(str(rel_path))
        if not p.is_absolute():
            p = root / p
        entries[(sym, tf)] = ManifestEntry(
            symbol=sym,
            timeframe=tf,
            path=p,
            source=str(rec.get("source", "")),
            rows=int(rec["rows"]) if rec.get("rows") is not None else None,
        )
    return entries


def resolve_parquet_path(
    symbol: str,
    timeframe: str,
    data_root: str | Path = DEFAULT_DATA_ROOT,
) -> Path:
    """Resolve Parquet file for (symbol, timeframe) via manifest.json or standard patterns."""
    root = Path(data_root)
    sym = symbol.upper()
    tf = timeframe.upper()

    manifest = load_manifest(root)
    if (sym, tf) in manifest:
        return manifest[(sym, tf)].path

    candidates = [
        root / "parquet" / f"{sym}_{tf}.parquet",
        root / "parquet" / tf / f"{sym}.parquet",
        root / "parquet" / sym / f"{tf}.parquet",
        root / f"{sym}_{tf}.parquet",
        root / tf / f"{sym}.parquet",
    ]
    for cand in candidates:
        if cand.exists():
            return cand

    raise FileNotFoundError(
        f"No Parquet file found for {sym}/{tf} under {root}. "
        f"Checked manifest.json and standard paths."
    )


def load_ohlc_parquet(path: str | Path) -> pd.DataFrame:
    """Load and validate an OHLC Parquet file.

    Returns a DataFrame with columns: ts (datetime64[ns, UTC]), open, high, low, close,
    volume (float64), spread (float64 or NaN), strictly sorted by ascending unique ts.
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"OHLC Parquet file not found: {p}")

    df = pd.read_parquet(p)
    return validate_ohlc_dataframe(df, source=str(p))


def validate_ohlc_dataframe(df: pd.DataFrame, source: str = "<memory>") -> pd.DataFrame:
    """Validate and normalize an OHLC DataFrame."""
    out = df.copy()
    if "ts" not in out.columns and isinstance(out.index, pd.DatetimeIndex):
        out = out.reset_index().rename(columns={out.index.name or "index": "ts"})

    missing = [c for c in REQUIRED_COLUMNS if c not in out.columns]
    if missing:
        raise DataSchemaError(f"{source}: missing required columns {missing}")

    out["ts"] = normalize_timestamps_utc_ns(out["ts"])

    for col in ("open", "high", "low", "close"):
        out[col] = pd.to_numeric(out[col], errors="raise").astype("float64")

    if "volume" in out.columns:
        out["volume"] = pd.to_numeric(out["volume"], errors="coerce").fillna(0.0).astype("float64")
    else:
        out["volume"] = 0.0

    if "spread" in out.columns:
        out["spread"] = pd.to_numeric(out["spread"], errors="coerce").astype("float64")
    else:
        out["spread"] = np.nan

    out = out.sort_values("ts", kind="mergesort").reset_index(drop=True)
    if out["ts"].duplicated().any():
        raise DataSchemaError(f"{source}: duplicate timestamps detected")
    if out[["open", "high", "low", "close"]].isna().any().any():
        raise DataSchemaError(f"{source}: NaN values in OHLC columns")
    if (out["high"] < out["low"]).any():
        raise DataSchemaError(f"{source}: high < low detected")
    if ((out["open"] <= 0) | (out["close"] <= 0)).any():
        raise DataSchemaError(f"{source}: non-positive prices detected")

    return out[["ts", "open", "high", "low", "close", "volume", "spread"]]


def load_universe(
    symbols: list[str],
    timeframe: str,
    data_root: str | Path = DEFAULT_DATA_ROOT,
    start_utc: str | None = None,
    end_utc: str | None = None,
) -> dict[str, pd.DataFrame]:
    """Load multiple symbols for a timeframe from data_root."""
    result: dict[str, pd.DataFrame] = {}
    start_ts = pd.Timestamp(start_utc, tz="UTC") if start_utc else None
    end_ts = pd.Timestamp(end_utc, tz="UTC") if end_utc else None

    for sym in symbols:
        p = resolve_parquet_path(sym, timeframe, data_root=data_root)
        df = load_ohlc_parquet(p)
        if start_ts is not None:
            df = df[df["ts"] >= start_ts]
        if end_ts is not None:
            df = df[df["ts"] <= end_ts]
        result[sym.upper()] = df.reset_index(drop=True)
    return result


def generate_synthetic_ohlc(
    n_bars: int = 400,
    start_price: float = 1.1000,
    drift_per_bar: float = 0.0002,
    vol_per_bar: float = 0.005,
    start_dt: datetime | None = None,
    bar_delta: timedelta = timedelta(days=1),
    skip_weekends: bool = True,
    spread: float | None = None,
    seed: int = 42,
) -> pd.DataFrame:
    """Generate deterministic synthetic OHLC bars for testing."""
    rng = np.random.default_rng(seed)
    cur_dt = start_dt or datetime(2022, 1, 3, 0, 0, tzinfo=UTC)

    timestamps: list[datetime] = []
    while len(timestamps) < n_bars:
        if not skip_weekends or cur_dt.weekday() < 5:
            timestamps.append(cur_dt)
        cur_dt = cur_dt + bar_delta

    opens = np.empty(n_bars, dtype=np.float64)
    highs = np.empty(n_bars, dtype=np.float64)
    lows = np.empty(n_bars, dtype=np.float64)
    closes = np.empty(n_bars, dtype=np.float64)

    prev_close = start_price
    for i in range(n_bars):
        gap = rng.normal(0.0, vol_per_bar * 0.15)
        o = prev_close * float(np.exp(gap))
        ret = rng.normal(drift_per_bar, vol_per_bar)
        c = o * float(np.exp(ret))
        intrabar = abs(rng.normal(0.0, vol_per_bar * 0.6))
        h = max(o, c) * (1.0 + intrabar)
        lo = min(o, c) * max(0.001, 1.0 - intrabar)
        opens[i], highs[i], lows[i], closes[i] = o, h, lo, c
        prev_close = c

    df = pd.DataFrame(
        {
            "ts": pd.to_datetime(timestamps, utc=True),
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": rng.uniform(100.0, 1000.0, size=n_bars),
            "spread": np.full(n_bars, spread if spread is not None else np.nan, dtype=np.float64),
        }
    )
    return validate_ohlc_dataframe(df, source="synthetic")

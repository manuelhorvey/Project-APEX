"""Observed-spread attachment for the canonical trade-management evaluation.

Gate 3 price files carry no spread column, so ``apexbt`` falls back to its
documented default spread table. This module attaches *observed* spreads where
they exist, and records which source supplied each bar:

* ``histdata_ticks``: HistData tick-derived per-bar median spread sidecar
  (``parquet/spreads/<SYM>/<SYM>_<TF>_spread.parquet``), aggregated to the
  candidate timeframe when only a finer sidecar exists.
* ``exness_recorded``: per-bar spread recorded in the Exness export
  (``exness-data/parquet/<SYM>/<SYM>_<TF>.parquet``). Values of 0 are missing.
  A leading constant prefix (one single value repeated from the start of the
  file, or a value equal to the modal spread of that prefix) is treated as a
  placeholder, not a quote, and is not used.
* ``modelled_default``: no observed spread for that bar; left as NaN so the
  engine uses its documented default.

Nothing is interpolated or invented: a bar either has an observed spread from
one of the sources above or keeps the documented default.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

TF_DELTA = {
    "M15": pd.Timedelta(minutes=15),
    "H1": pd.Timedelta(hours=1),
    "H4": pd.Timedelta(hours=4),
    "D1": pd.Timedelta(days=1),
}
TF_ORDER = ["M15", "H1", "H4", "D1"]


def _placeholder_prefix_end(spread: pd.Series) -> int:
    """Index of the first bar after a leading constant (placeholder) spread prefix."""
    vals = spread.to_numpy(dtype=float)
    n = len(vals)
    if n == 0:
        return 0
    # Leading zeros are missing values; skip them when looking for a constant prefix.
    i = 0
    while i < n and not (vals[i] > 0):
        i += 1
    if i >= n:
        return n
    first = vals[i]
    j = i
    while j < n and (vals[j] == first or not (vals[j] > 0)):
        j += 1
    # Only treat as placeholder if the constant run is long (>= 200 bars).
    if j - i >= 200:
        return j
    return 0


def load_exness_spreads(
    exness_root: Path, symbol: str, timeframe: str
) -> tuple[pd.Series | None, dict[str, Any]]:
    path = exness_root / symbol / f"{symbol}_{timeframe}.parquet"
    info: dict[str, Any] = {"path": str(path), "available": path.is_file()}
    if not path.is_file():
        return None, info
    df = pd.read_parquet(path)
    if "spread" not in df.columns:
        info["available"] = False
        return None, info
    df = df.sort_values("ts").reset_index(drop=True)
    sp = pd.to_numeric(df["spread"], errors="coerce").astype(float)
    cut = _placeholder_prefix_end(sp)
    usable = sp.copy()
    usable.iloc[:cut] = np.nan
    usable[~(usable > 0)] = np.nan
    out = pd.Series(
        usable.to_numpy(), index=pd.DatetimeIndex(df["ts"]).tz_convert("UTC")
    )
    info.update(
        {
            "rows": len(df),
            "placeholder_prefix_bars": int(cut),
            "placeholder_prefix_end_ts": str(df["ts"].iloc[cut])
            if cut < len(df)
            else None,
            "usable_bars": int(out.notna().sum()),
        }
    )
    return out, info


def load_histdata_sidecar(
    gate3_root: Path, symbol: str, timeframe: str
) -> tuple[pd.Series | None, dict[str, Any]]:
    base = gate3_root / "parquet" / "spreads" / symbol
    info: dict[str, Any] = {"available": False}
    if not base.is_dir():
        return None, info
    target_idx = TF_ORDER.index(timeframe)
    for tf in reversed(TF_ORDER[: target_idx + 1]):
        path = base / f"{symbol}_{tf}_spread.parquet"
        if path.is_file():
            df = pd.read_parquet(path).sort_values("ts")
            idx = pd.DatetimeIndex(df["ts"]).tz_convert("UTC")
            s = pd.Series(
                pd.to_numeric(df["spread_median"], errors="coerce").to_numpy(
                    dtype=float
                ),
                index=idx,
            )
            s[~(s > 0)] = np.nan
            if tf != timeframe:
                # Aggregate finer sidecar bars into the candidate bar: median of the
                # finer-bar medians whose open lies inside the candidate bar.
                s = s.resample(
                    TF_DELTA[timeframe], label="left", closed="left"
                ).median()
            info.update(
                {
                    "available": True,
                    "path": str(path),
                    "sidecar_tf": tf,
                    "rows": int(s.notna().sum()),
                }
            )
            return s, info
    return None, info


def attach_spreads(
    bars: pd.DataFrame,
    *,
    symbol: str,
    timeframe: str,
    gate3_root: Path,
    exness_root: Path,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Return bars with an observed spread column where available, plus provenance."""
    out = bars.copy()
    ts = pd.DatetimeIndex(out["ts"]).tz_convert("UTC")
    side, side_info = load_histdata_sidecar(gate3_root, symbol, timeframe)
    exn, exn_info = load_exness_spreads(exness_root, symbol, timeframe)
    spread = pd.Series(np.nan, index=range(len(out)), dtype=float)
    source = pd.Series("modelled_default", index=range(len(out)), dtype=object)
    if side is not None:
        vals = side.reindex(ts).to_numpy(dtype=float)
        m = np.isfinite(vals)
        spread[m] = vals[m]
        source[m] = "histdata_ticks"
    if exn is not None:
        vals = exn.reindex(ts).to_numpy(dtype=float)
        m = np.isfinite(vals) & ~np.isfinite(spread.to_numpy())
        spread[m] = vals[m]
        source[m] = "exness_recorded"
    out["spread"] = spread.to_numpy()
    prov = {
        "histdata_sidecar": side_info,
        "exness_recorded": exn_info,
        "bars": len(out),
        "source_counts": {k: int(v) for k, v in source.value_counts().items()},
        "median_observed_spread": (
            float(np.nanmedian(spread.to_numpy()))
            if np.isfinite(spread.to_numpy()).any()
            else None
        ),
    }
    return out, prov

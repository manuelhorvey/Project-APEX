"""Re-capture Exness Pro spreads and swaps on a normal trading day (read-only).

The committed ``profiles/exness-pro.json`` was snapshotted on Christmas Day 2026, when FX,
metals and energy markets were closed: its ``SYMBOL_SPREAD`` values are stale holiday quotes
and several swaps are Swap-Free zeros (audit finding RES-05). This script re-reads, through
the read-only bridge (127.0.0.1:18812), one request at a time:

* ``symbol_info_tick`` for the reference FX symbol, to check the market is open (a tick
  younger than ``--max-tick-age-min`` and a weekday session);
* ``symbol_info`` per symbol (current spread, swap long/short/mode, triple-swap day);
* ``copy_rates_from_pos`` H1 bars per symbol, for the median / p90 bar spread.

If the FX market is closed (weekend, holiday) it writes nothing and exits with code 3, so
holiday values are never recorded as normal-day values.

Output: ``profiles/exness-pro-spreads-swaps-<YYYYMMDD>.json`` (a sidecar; the profile itself
is not modified). The harness can use the median live spreads with
``CostConfig(spread_source="median_live")`` once they are copied into the profile's
``spread_observed_median_price`` field.

Usage (bridge running)::

    /workspace/mt5/bridge/.venv/bin/python scripts/recapture_exness_pro_spreads.py

No trading function is called. The password is never read by this script.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from export_exness_pro_profile import DAYS, UNIVERSE  # noqa: E402
from mt5_readonly_client import ReadOnlyBridgeClient  # noqa: E402

PROFILES = HERE.parent / "profiles"
EXIT_MARKET_CLOSED = 3


class SerialBridge:
    """Wrap the client so every bridge request is strictly sequential and counted."""

    def __init__(self, client: ReadOnlyBridgeClient, pause_s: float = 0.2) -> None:
        self.client = client
        self.pause_s = pause_s
        self.requests = 0

    def _tick(self) -> None:
        self.requests += 1
        time.sleep(self.pause_s)

    def tick(self, symbol: str) -> dict[str, Any] | None:
        self._tick()
        return self.client.symbol_info_tick(symbol)

    def select(self, symbol: str) -> bool:
        self._tick()
        return self.client.symbol_select(symbol, True)

    def info(self, symbol: str) -> dict[str, Any] | None:
        self._tick()
        return self.client.symbol_info(symbol)

    def h1(self, symbol: str, count: int) -> object:
        self._tick()
        return self.client.copy_rates_from_pos(symbol, "H1", 1, count)


def fx_market_open(
    tick: dict[str, Any] | None, now_utc: dt.datetime, max_age_min: float
) -> tuple[bool, str]:
    """Decide whether the FX market is open from the reference tick and the clock."""
    wd = now_utc.weekday()
    if wd == 5 or (wd == 4 and now_utc.hour >= 22) or (wd == 6 and now_utc.hour < 22):
        return False, "weekend FX closure"
    if tick is None or not tick.get("time"):
        return False, "no reference tick"
    tick_ts = dt.datetime.fromtimestamp(int(tick["time"]), dt.UTC)
    age_min = (now_utc - tick_ts).total_seconds() / 60.0
    if age_min > max_age_min:
        return (
            False,
            f"reference tick is {age_min:.1f} min old (holiday or closed session)",
        )
    return True, f"reference tick {age_min:.1f} min old"


def spread_stats(df: object) -> dict[str, Any]:
    if df is None or len(df) == 0 or "spread" not in df.columns:
        return {"median_points": None, "p90_points": None, "bars": 0}
    sp = df["spread"].astype(float)
    return {
        "median_points": float(sp.median()),
        "p90_points": float(sp.quantile(0.9)),
        "bars": len(sp),
        "first_bar_server": df["time"].iloc[0].isoformat(),
        "last_bar_server": df["time"].iloc[-1].isoformat(),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference", default="EURUSD")
    ap.add_argument("--max-tick-age-min", type=float, default=15.0)
    ap.add_argument("--h1-bars", type=int, default=24 * 90)
    ap.add_argument("--out-dir", type=Path, default=PROFILES)
    ap.add_argument(
        "--allow-closed",
        action="store_true",
        help=(
            "record even if FX is closed "
            "(marks the output as closed-market; not for costs)"
        ),
    )
    args = ap.parse_args()

    now = dt.datetime.now(dt.UTC).replace(microsecond=0)
    with ReadOnlyBridgeClient() as client:
        bridge = SerialBridge(client)
        bridge._tick()
        client.initialize_from_env()
        bridge.select(args.reference)
        ref_tick = bridge.tick(args.reference)
        is_open, why = fx_market_open(ref_tick, now, args.max_tick_age_min)
        if not is_open and not args.allow_closed:
            print(f"FX market closed at {now.isoformat()}: {why}. Nothing written.")
            print(
                "Re-run on a normal trading day (Mon-Fri, outside holidays, "
                "e.g. Tuesday-Thursday 08:00-16:00 UTC)."
            )
            return EXIT_MARKET_CLOSED
        symbols: dict[str, Any] = {}
        for canon, broker_symbol in UNIVERSE.items():
            bridge.select(broker_symbol)
            si = bridge.info(broker_symbol)
            if si is None:
                symbols[canon] = {"broker_symbol": broker_symbol, "offered": False}
                continue
            stats = spread_stats(bridge.h1(broker_symbol, args.h1_bars))
            point = float(si["point"])
            med = stats["median_points"]
            rollover = int(si["swap_rollover3days"])
            symbols[canon] = {
                "broker_symbol": broker_symbol,
                "SYMBOL_POINT": point,
                "SYMBOL_SPREAD": int(si["spread"]),
                "spread_observed_h1": stats,
                "spread_observed_median_price": None
                if med is None
                else round(med * point, 10),
                "SYMBOL_SWAP_LONG": float(si["swap_long"]),
                "SYMBOL_SWAP_SHORT": float(si["swap_short"]),
                "SYMBOL_SWAP_MODE": int(si["swap_mode"]),
                "SYMBOL_SWAP_ROLLOVER3DAYS": DAYS.get(rollover, str(rollover)),
            }
        ai = client.account_info()

    out = {
        "schema_version": 1,
        "profile_id": "exness-pro",
        "captured_at_utc": now.isoformat(),
        "server": ai.get("server"),
        "fx_market_open": is_open,
        "market_check": why,
        "source": "MT5 read-only bridge, sequential requests",
        "bridge_requests": bridge.requests,
        "symbols": symbols,
    }
    path = args.out_dir / f"exness-pro-spreads-swaps-{now:%Y%m%d}.json"
    path.write_text(json.dumps(out, indent=2) + "\n")
    print(f"wrote {path} ({bridge.requests} bridge requests)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

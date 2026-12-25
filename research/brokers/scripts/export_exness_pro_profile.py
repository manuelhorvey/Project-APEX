"""Export the Exness Pro broker profile from a live, read-only MT5 snapshot.

Reads ``account_info()`` and ``symbol_info()`` for the APEX universe through the
read-only bridge (127.0.0.1:18812) and writes ``profiles/exness-pro.json`` and
``profiles/exness-pro.yaml`` in the broker-profile schema
(``research/brokers/broker-profile-schema.md``).

Sessions: the bridge does not expose ``symbol_info_session_*``. Trade sessions are
therefore *observed* from recent H1 bars (server time, which is UTC on this
server; see the server-timezone note in ``research/brokers/README.md``) and
labelled as observed.

Usage (bridge running)::

    /workspace/mt5/bridge/.venv/bin/python scripts/export_exness_pro_profile.py

No trading function is called. The password is never read by this script.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from mt5_readonly_client import ReadOnlyBridgeClient  # noqa: E402

PROFILES = HERE.parent / "profiles"

# canonical APEX name -> broker symbol on this Exness Pro server (no suffixes)
UNIVERSE: dict[str, str] = {
    "EURUSD": "EURUSD",
    "GBPUSD": "GBPUSD",
    "USDJPY": "USDJPY",
    "USDCHF": "USDCHF",
    "AUDUSD": "AUDUSD",
    "NZDUSD": "NZDUSD",
    "USDCAD": "USDCAD",
    "EURGBP": "EURGBP",
    "GBPJPY": "GBPJPY",
    "EURJPY": "EURJPY",
    "AUDJPY": "AUDJPY",
    "AUDCAD": "AUDCAD",
    "GBPCHF": "GBPCHF",
    "CHFJPY": "CHFJPY",
    "NZDJPY": "NZDJPY",
    "XAUUSD": "XAUUSD",
    "XAGUSD": "XAGUSD",
    "WTI": "USOIL",
    "BRENT": "UKOIL",
    "NATGAS": "XNGUSD",
    "BTCUSD": "BTCUSD",
}

DAYS = {
    0: "Sunday",
    1: "Monday",
    2: "Tuesday",
    3: "Wednesday",
    4: "Thursday",
    5: "Friday",
    6: "Saturday",
    7: "none (no triple-swap day)",
}
SWAP_MODES = {
    0: "disabled",
    1: "points",
    2: "symbol base currency",
    3: "symbol margin currency",
    4: "deposit currency",
    5: "current price (percent per year)",
    6: "open price (percent per year)",
}
TRADE_MODES = {
    0: "disabled",
    1: "long only",
    2: "short only",
    3: "close only",
    4: "full",
}
WEEKDAY_NAMES = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]


def observed_sessions(client: ReadOnlyBridgeClient, symbol: str) -> dict[str, Any]:
    """Infer weekly trade sessions from the last ~5 weeks of H1 bars."""
    df = client.copy_rates_from_pos(symbol, "H1", 1, 24 * 7 * 5)
    if df is None or len(df) == 0:
        return {"source": "unavailable", "weekly": None}
    out: dict[str, Any] = {}
    t = df["time"]
    for wd in range(7):
        sel = t[t.dt.day_of_week == wd]
        if len(sel) == 0:
            out[WEEKDAY_NAMES[wd]] = None
            continue
        hours = sorted({int(h) for h in sel.dt.hour})
        # contiguous runs of hours that contain bars
        runs: list[list[int]] = []
        for h in hours:
            if runs and h == runs[-1][1] + 1:
                runs[-1][1] = h
            else:
                runs.append([h, h])
        out[WEEKDAY_NAMES[wd]] = [f"{a:02d}:00-{b + 1:02d}:00" for a, b in runs]
    return {
        "source": "observed from H1 bars (server time = UTC), last 5 weeks",
        "note": (
            "Observed bar coverage, not the broker session table: the read-only bridge "
            "does not expose symbol_info_session_trade/quote. Hours with no ticks "
            "(holidays, thin sessions) can look closed."
        ),
        "weekly": out,
    }


def median_spread_points(client: ReadOnlyBridgeClient, symbol: str) -> dict[str, Any]:
    """Median / p90 of the H1 bar spread column over the last ~3 months."""
    df = client.copy_rates_from_pos(symbol, "H1", 1, 24 * 90)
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


def build_symbol(
    client: ReadOnlyBridgeClient, canonical: str, broker_symbol: str
) -> dict[str, Any]:
    client.symbol_select(broker_symbol, True)
    si = client.symbol_info(broker_symbol)
    if si is None:
        return {
            "canonical": canonical,
            "broker_symbol": broker_symbol,
            "offered": False,
            "notes": ["symbol_info returned None on the live server"],
        }
    point = float(si["point"])
    spread_stats = median_spread_points(client, broker_symbol)
    med_pts = spread_stats["median_points"]
    rollover = int(si["swap_rollover3days"])
    return {
        "canonical": canonical,
        "broker_symbol": broker_symbol,
        "offered": int(si["trade_mode"]) != 0,
        "path": si.get("path"),
        "description": si.get("description"),
        "SYMBOL_TRADE_MODE": TRADE_MODES.get(
            int(si["trade_mode"]), str(si["trade_mode"])
        ),
        "SYMBOL_TRADE_CALC_MODE": int(si["trade_calc_mode"]),
        "SYMBOL_TRADE_CONTRACT_SIZE": float(si["trade_contract_size"]),
        "SYMBOL_VOLUME_MIN": float(si["volume_min"]),
        "SYMBOL_VOLUME_STEP": float(si["volume_step"]),
        "SYMBOL_VOLUME_MAX": float(si["volume_max"]),
        "SYMBOL_TRADE_TICK_SIZE": float(si["trade_tick_size"]),
        "SYMBOL_TRADE_TICK_VALUE": float(si["trade_tick_value"]),
        "SYMBOL_TRADE_TICK_VALUE_PROFIT": float(si["trade_tick_value_profit"]),
        "SYMBOL_TRADE_TICK_VALUE_LOSS": float(si["trade_tick_value_loss"]),
        "SYMBOL_DIGITS": int(si["digits"]),
        "SYMBOL_POINT": point,
        "SYMBOL_SPREAD": int(si["spread"]),
        "SYMBOL_SPREAD_FLOAT": bool(si["spread_float"]),
        "spread_snapshot_note": (
            "SYMBOL_SPREAD is the last quote's spread in points at snapshot time "
            "(Christmas Day 2026: FX/metals/energy markets closed, quotes stale)."
        ),
        "spread_typical_published": None,
        "spread_observed_h1": spread_stats,
        "spread_observed_median_price": None
        if med_pts is None
        else round(med_pts * point, 10),
        "SYMBOL_SWAP_LONG": float(si["swap_long"]),
        "SYMBOL_SWAP_SHORT": float(si["swap_short"]),
        "SYMBOL_SWAP_MODE": int(si["swap_mode"]),
        "SYMBOL_SWAP_MODE_NAME": SWAP_MODES.get(
            int(si["swap_mode"]), str(si["swap_mode"])
        ),
        "SYMBOL_SWAP_ROLLOVER3DAYS": DAYS.get(rollover, str(rollover)),
        "SYMBOL_SWAP_ROLLOVER3DAYS_VALUE": rollover,
        "SYMBOL_TRADE_STOPS_LEVEL": int(si["trade_stops_level"]),
        "SYMBOL_TRADE_FREEZE_LEVEL": int(si["trade_freeze_level"]),
        "SYMBOL_CURRENCY_BASE": si.get("currency_base"),
        "SYMBOL_CURRENCY_PROFIT": si.get("currency_profit"),
        "SYMBOL_CURRENCY_MARGIN": si.get("currency_margin"),
        "SYMBOL_TRADE_EXEMODE": int(si["trade_exemode"]),
        "SYMBOL_FILLING_MODE": int(si["filling_mode"]),
        "SYMBOL_START_TIME": int(si["start_time"]),
        "SYMBOL_EXPIRATION_TIME": int(si["expiration_time"]),
        "sessions": observed_sessions(client, broker_symbol),
        "commission_override": None,
        "derived_fields": ["spread_observed_median_price"],
        "notes": [],
        "field_sources": {"*": "MT5 symbol_info() via read-only bridge, live snapshot"},
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-json", type=Path, default=PROFILES / "exness-pro.json")
    ap.add_argument("--out-yaml", type=Path, default=PROFILES / "exness-pro.yaml")
    args = ap.parse_args()

    with ReadOnlyBridgeClient() as client:
        client.initialize_from_env()
        ai = client.account_info()
        ti = client.terminal_info()
        symbols = {c: build_symbol(client, c, b) for c, b in UNIVERSE.items()}

    paths = {str(s.get("path", "")).split("\\")[0] for s in symbols.values()}
    now = dt.datetime.now(dt.UTC).replace(microsecond=0)
    profile = {
        "profile_schema_version": "0.1-draft",
        "profile_id": "exness-pro",
        "profile_origin": "mt5_live_snapshot",
        "retrieved": now.date().isoformat(),
        "account": {
            "broker": "Exness",
            "entity": ai.get("company"),
            "server": ai.get("server"),
            "account_type": "Pro",
            "account_type_basis": (
                "Symbol paths are rooted at "
                + ", ".join(sorted(p for p in paths if p))
                + "; demo account."
            ),
            "platform": "MT5",
            "trade_mode": "demo"
            if int(ai.get("trade_mode", -1)) == 0
            else ai.get("trade_mode"),
            "account_currency": ai.get("currency"),
            "account_currency_unit_factor": 1,
            "leverage": int(ai.get("leverage", 0)),
            "margin_call_level_pct": ai.get("margin_so_call"),
            "stop_out_level_pct": ai.get("margin_so_so"),
            "margin_so_mode": "percent"
            if int(ai.get("margin_so_mode", 0)) == 0
            else "money",
            "margin_mode": {0: "netting", 1: "exchange", 2: "hedging"}.get(
                int(ai.get("margin_mode", -1)), ai.get("margin_mode")
            ),
            "commission_model": {
                "type": "none",
                "per_lot_per_side_account_ccy": 0,
                "note": (
                    "Exness Pro charges no commission (spread-only pricing). "
                    "Not verifiable from symbol_info; confirm from deal history "
                    "before relying on it."
                ),
            },
            "symbol_suffix": None,
            "symbol_prefix": None,
            "trade_allowed": bool(ai.get("trade_allowed")),
            "trade_allowed_note": (
                "Reported by the demo account. APEX uses this connection "
                "read-only; the bridge rejects all trading functions."
            ),
            "terminal_build": ti.get("build"),
            "server_timezone": {
                "name": "UTC",
                "utc_offset_hours": 0,
                "observes_dst": False,
                "basis": (
                    "Measured read-only on 2026-12-25: the BTCUSD tick timestamp, "
                    "interpreted as a UTC epoch, matched the box UTC clock within "
                    "1 second. D1 bars open at 00:00 and H4 bars align to "
                    "00/04/08/12/16/20 on that same clock. FX Sunday H1 bars "
                    "start at 22:00, the winter FX week open in UTC."
                ),
                "caveat": (
                    "Single winter observation. The offset is exactly zero, so "
                    "this is not a UTC+2/+3 broker clock, but a later DST check "
                    "is still worth repeating."
                ),
            },
            "snapshot_time_utc": now.isoformat(),
            "balance_unit": "account currency",
            "balance_note": (
                "Balance/equity deliberately not recorded (account state, not a spec)."
            ),
        },
        "canonical_to_broker": dict(UNIVERSE),
        "symbols": symbols,
        "sources": {
            "MT5_LIVE": (
                "Live read-only snapshot of Exness demo server "
                f"{ai.get('server')} via the APEX MT5 bridge, {now.isoformat()}."
            )
        },
    }
    args.out_json.write_text(json.dumps(profile, indent=2) + "\n")

    sys.path.insert(0, str(HERE))
    import to_yaml

    args.out_yaml.write_text("\n".join(to_yaml.dump(profile)) + "\n")
    print(f"wrote {args.out_json} and {args.out_yaml}")


if __name__ == "__main__":
    main()

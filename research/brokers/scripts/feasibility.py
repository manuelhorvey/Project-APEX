"""Broker-agnostic min-lot feasibility from broker profiles.

Gate 2 research, APEX-G2-F.

Reads profiles/*.json and daily bars, computes ATR14 (simple mean of the
last 14 true ranges, same definition as
E-risk-execution/feasibility_recheck.py) and, for each profile x
instrument:
  min_lot_risk = (k*ATR / tick_size) * tick_value_per_lot * volume_min
               = k*ATR * contract_size * volume_min
                 * fx(profit ccy -> account ccy)
  [first line: tick form; second: contract form, used offline]
plus round-trip costs at min lot (published typical spread + commission),
all in the account's display currency.
Tradeable iff instrument offered AND min-lot risk (+costs) <= risk budget
AND k*ATR >= stops level.
Also reports the largest volume (rounded DOWN to volume_step) whose stop
risk fits the budget, or SKIP.
Research only: no trading, no broker connection.
"""

import argparse
import datetime as dt
import json
import math
from pathlib import Path

JsonDict = dict[str, object]

HERE = Path(__file__).resolve().parent.parent  # research/brokers
# Raw Yahoo Finance daily bars are not stored in Git. Defaults live under
# research/brokers/data/ (ignored by .gitignore); override with CLI options.
DEFAULT_GATE1_DATA = HERE / "data" / "gate1"
DEFAULT_EXTRA_DATA = HERE / "data" / "extra"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--gate1-data",
        type=Path,
        default=DEFAULT_GATE1_DATA,
        help="directory with the Gate 1 Yahoo Finance files (default: %(default)s)",
    )
    parser.add_argument(
        "--extra-data",
        type=Path,
        default=DEFAULT_EXTRA_DATA,
        help="directory with the extra Yahoo Finance files (default: %(default)s)",
    )
    parser.add_argument(
        "--profiles",
        type=Path,
        default=HERE / "profiles",
        help="directory with broker profile JSON files (default: %(default)s)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=HERE / "feasibility.json",
        help="output JSON path (default: %(default)s)",
    )
    return parser.parse_args()


ARGS = parse_args()
G1 = ARGS.gate1_data
EXTRA = ARGS.extra_data
FILES = {
    "EURUSD": G1 / "EURUSDX.json",
    "GBPUSD": G1 / "GBPUSDX.json",
    "USDJPY": G1 / "USDJPYX.json",
    "USDCHF": EXTRA / "USDCHFX.json",
    "AUDUSD": G1 / "AUDUSDX.json",
    "NZDUSD": EXTRA / "NZDUSDX.json",
    "USDCAD": EXTRA / "USDCADX.json",
    "EURGBP": G1 / "EURGBPX.json",
    "GBPJPY": G1 / "GBPJPYX.json",
    "EURJPY": EXTRA / "EURJPYX.json",
    "AUDJPY": EXTRA / "AUDJPYX.json",
    "AUDCAD": EXTRA / "AUDCADX.json",
    "GBPCHF": EXTRA / "GBPCHFX.json",
    "CHFJPY": EXTRA / "CHFJPYX.json",
    "NZDJPY": EXTRA / "NZDJPYX.json",
    "XAUUSD": G1 / "GCF.json",
    "XAGUSD": G1 / "SIF.json",
    "WTI": G1 / "CLF.json",
    "BRENT": G1 / "BZF.json",
    "NATGAS": G1 / "NGF.json",
    "BTCUSD": G1 / "BTC-USD.json",
}
PROXY = {
    "XAUUSD": "GC=F gold futures",
    "XAGUSD": "SI=F silver futures",
    "WTI": "CL=F WTI futures",
    "BRENT": "BZ=F Brent futures",
    "NATGAS": "NG=F natural gas futures",
}
EQUITY_USD = 500.0
RISK_PCT = 0.01
KS = [0.5, 1.0, 1.5]


def load(
    path: Path,
) -> tuple[object, list[tuple[dt.datetime, object, object, object, object]]]:
    with path.open() as fh:
        res = json.load(fh)["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    rows = [
        (dt.datetime.fromtimestamp(t, dt.UTC), o, h, low, c)
        for t, o, h, low, c in zip(
            res["timestamp"], q["open"], q["high"], q["low"], q["close"], strict=True
        )
        if None not in (o, h, low, c)
    ]
    return res["meta"].get("symbol"), rows


def atr14(
    rows: list[tuple[dt.datetime, object, object, object, object]],
) -> tuple[float, float]:
    trs = [
        max(
            rows[i][2] - rows[i][3],
            abs(rows[i][2] - rows[i - 1][4]),
            abs(rows[i][3] - rows[i - 1][4]),
        )
        for i in range(1, len(rows))
    ]
    atrs = [sum(trs[i - 14 : i]) / 14 for i in range(14, len(trs) + 1)]
    med = sorted(atrs)[len(atrs) // 2]
    return sum(trs[-14:]) / 14, med


market = {}
for canon, f in FILES.items():
    ysym, rows = load(f)
    a, m = atr14(rows)
    market[canon] = {
        "yahoo_symbol": ysym,
        "proxy": PROXY.get(canon),
        "source_file": (
            "data/" + f.name
            if f.parent == G1
            else "gate2/F-broker-profiles/data_extra/" + f.name
        ),
        "first_bar_utc": rows[0][0].isoformat(),
        "last_bar_utc": rows[-1][0].isoformat(),
        "n_bars": len(rows),
        "last_close": rows[-1][4],
        "atr14_d1": a,
        "atr14_median_window": m,
    }

px = {k: v["last_close"] for k, v in market.items()}


def to_usd(ccy: str) -> float:
    """USD value of 1 unit of ccy, from the same dataset's last closes."""
    if ccy == "USD":
        return 1.0
    if ccy + "USD" in px:
        return px[ccy + "USD"]
    if "USD" + ccy in px:
        return 1.0 / px["USD" + ccy]
    raise KeyError(ccy)


def floor_step(x: float, step: float) -> float:
    return math.floor(x / step + 1e-9) * step


def evaluate(profile: JsonDict, canon: str, k: float, include_costs: bool) -> JsonDict:
    s = profile["symbols"][canon]
    acct = profile["account"]
    unit = acct.get(
        "account_currency_unit_factor", 1
    )  # 100 for cent accounts (display currency = cents)
    equity_disp = EQUITY_USD * unit
    budget_disp = equity_disp * RISK_PCT
    out = {"k": k, "broker_symbol": s["broker_symbol"], "offered": s["offered"]}
    if not s["offered"]:
        out.update({"status": "NOT_OFFERED", "tradeable": False})
        return out
    m = market[canon]
    stop = k * m["atr14_d1"]
    cs, vmin = s["SYMBOL_TRADE_CONTRACT_SIZE"], s["SYMBOL_VOLUME_MIN"]
    profit_ccy = s["SYMBOL_CURRENCY_PROFIT"]
    acct_ccy = acct["account_currency"]
    base_acct = (
        acct_ccy[:2] + acct_ccy[2].replace("C", "D") if unit == 100 else acct_ccy
    )  # USC -> USD
    # profit currency -> account currency (in base units), then to display units
    conv = to_usd(profit_ccy) / to_usd(base_acct) * unit
    # tick form if both tick fields exist, else contract form
    if s["SYMBOL_TRADE_TICK_SIZE"] and s["SYMBOL_TRADE_TICK_VALUE"]:
        per_lot_per_price = s["SYMBOL_TRADE_TICK_VALUE"] / s["SYMBOL_TRADE_TICK_SIZE"]
        form = "tick"
    else:
        per_lot_per_price = cs * conv
        form = "contract"
    risk_min = stop * per_lot_per_price * vmin
    # costs at min lot, display currency
    comm = acct["commission_model"].get("per_lot_per_side_account_ccy")
    if s.get("commission_override") is not None:
        comm = s["commission_override"]
    spread = s["spread_typical_published"]
    cost_known = spread is not None and comm is not None
    cost_min = None
    if cost_known:
        cost_min = spread * per_lot_per_price * vmin + 2 * comm * unit * vmin
    stops_level = s["SYMBOL_TRADE_STOPS_LEVEL"]
    point = 10 ** (-s["SYMBOL_DIGITS"]) if s["SYMBOL_DIGITS"] is not None else None
    stops_ok = None
    if stops_level is not None and point is not None:
        stops_ok = stop >= stops_level * point
    elif stops_level == 0:
        stops_ok = True
    total = risk_min + (cost_min if (include_costs and cost_min is not None) else 0.0)
    fits = total <= budget_disp + 1e-12
    tradeable = fits and (stops_ok is not False)
    # position sizing for the budget
    per_lot_risk = stop * per_lot_per_price + (
        (cost_min / vmin) if (include_costs and cost_min is not None) else 0.0
    )
    raw = budget_disp / per_lot_risk
    step = s["SYMBOL_VOLUME_STEP"]
    sized = None
    if step:
        v = floor_step(raw, step)
        if s["SYMBOL_VOLUME_MAX"] is not None:
            v = min(v, s["SYMBOL_VOLUME_MAX"])
        sized = round(v, 8) if v >= vmin - 1e-12 else "SKIP (< volume_min)"
    out.update(
        {
            "status": "TRADEABLE" if tradeable else "NOT_TRADEABLE",
            "tradeable": tradeable,
            "calc_form": form,
            "atr14_d1": round(m["atr14_d1"], 6),
            "stop_distance": round(stop, 6),
            "contract_size": cs,
            "volume_min": vmin,
            "profit_ccy": profit_ccy,
            "conv_profit_to_display": round(conv, 8),
            "value_per_1price_per_lot_display": round(per_lot_per_price, 6),
            "min_lot_stop_risk_display": round(risk_min, 4),
            "min_lot_stop_risk_usd": round(risk_min / unit, 4),
            "min_lot_rt_cost_display": round(cost_min, 4)
            if cost_min is not None
            else None,
            "min_lot_rt_cost_usd": round(cost_min / unit, 4)
            if cost_min is not None
            else None,
            "costs_included_in_test": bool(include_costs and cost_min is not None),
            "risk_budget_display": budget_disp,
            "risk_budget_usd": EQUITY_USD * RISK_PCT,
            "min_lot_risk_pct_of_equity": round(100 * total / equity_disp, 3),
            "stops_level_check": stops_ok
            if stops_ok is not None
            else "UNKNOWN (stops level or digits not published)",
            "max_stop_in_atr_within_budget": round(
                budget_disp / (m["atr14_d1"] * per_lot_per_price * vmin), 3
            ),
            "equity_usd_needed_for_1pct": round(total / unit / RISK_PCT, 0),
            "raw_volume_for_budget": round(raw, 6),
            "sized_volume_rounded_down": sized
            if sized is not None
            else (
                "step UNKNOWN - cannot round; skip decision needs live "
                "SYMBOL_VOLUME_STEP"
            ),
        }
    )
    return out


def net_total(x: JsonDict) -> float:
    """Min-lot stop risk plus min-lot round-trip cost (0 if cost unknown)."""
    return float(x["min_lot_stop_risk_usd"] + (x["min_lot_rt_cost_usd"] or 0))


profiles = []
for p in sorted(ARGS.profiles.glob("*.json")):
    with p.open() as fh:
        profiles.append(json.load(fh))
result = {
    "generated": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    "account_equity_usd": EQUITY_USD,
    "risk_per_trade_pct": RISK_PCT,
    "risk_budget_usd": EQUITY_USD * RISK_PCT,
    "atr_definition": (
        "ATR14 = simple mean of the last 14 daily true ranges (matches "
        "E-risk-execution/feasibility_recheck.py)."
    ),
    "data_note": (
        "Yahoo Finance daily bars. Gate 1 files in data/ (FX/BTC last bar 2026-12-25, "
        "futures 2026-12-24); USDCHF, NZDUSD, USDCAD, EURJPY, AUDJPY, AUDCAD, GBPCHF, "
        "CHFJPY, NZDJPY downloaded 2026-12-25 into data_extra/ with range=6mo. "
        "Metals/energy use futures proxies, not broker CFD prices."
    ),
    "market": {
        k: {kk: (round(vv, 6) if isinstance(vv, float) else vv) for kk, vv in v.items()}
        for k, v in market.items()
    },
    "fx_conversion_rates_usd": {
        c: round(to_usd(c), 6)
        for c in ["USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD"]
    },
    "results": {},
}
for p in profiles:
    pid = p["profile_id"]
    result["results"][pid] = {}
    for canon in FILES:
        result["results"][pid][canon] = {
            "gross": {str(k): evaluate(p, canon, k, include_costs=False) for k in KS},
            "with_costs": {
                str(k): evaluate(p, canon, k, include_costs=True) for k in KS
            },
        }
with ARGS.output.open("w") as fh:
    json.dump(result, fh, indent=1)

# console summary
for p in profiles:
    pid = p["profile_id"]
    print("=====", pid)
    for canon in FILES:
        r = result["results"][pid][canon]
        g = r["gross"]
        c = r["with_costs"]
        if not g["1.0"]["offered"]:
            print(f"{canon:7s} NOT_OFFERED")
            continue
        cells = " ".join(
            f"{k}:{g[str(k)]['min_lot_stop_risk_usd']:.2f}"
            f"{'$' if g[str(k)]['tradeable'] else 'x'}"
            for k in KS
        )
        cc = (
            " ".join(
                f"{k}:{net_total(c[str(k)]):.2f}"
                f"{'$' if c[str(k)]['tradeable'] else 'x'}"
                for k in KS
            )
            if c["1.0"]["min_lot_rt_cost_usd"] is not None
            else "costs n/a"
        )
        print(
            f"{canon:7s} {g['1.0']['broker_symbol']:9s} gross {cells} | net {cc}"
            f" | maxstopATR {g['1.0']['max_stop_in_atr_within_budget']}"
        )

"""Development-only re-run of the Gate 3B audit fixes (no holdout evaluation).

Re-runs, on development data through 2024-12-31 only:
  * XAUUSD Cent H4 T01_lb30_atr_trail + metal_agree: original vs fixed GSRFilteredStrategy
  * USDJPY Cent & Standard M15 ORBLON_7_8_time_stop: original vs DST-fixed
  * USDJPY Cent & Standard M15 ORBASIA_0_6_time_stop: original vs DST-fixed copy
each with the rolling breaker OFF and with the 20-day 6% breaker ON, at 1.0x/1.5x/2.0x costs.

The evaluation protocols are the original agents' own development protocols:
  * metals: non-overlapping block walk-forward from metals/run_discovery.py
    (H4 blocks of 1512 bars, first k_is=2 blocks are in-sample, OOS blocks stitched).
  * fx-majors: continuous run from 300 bars before the first WF OOS start (2021-12-10),
    metrics on bars >= OOS start, as in fx-majors/code/runner_m15.py.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

G3B = Path(__file__).resolve().parents[1]
FIX = G3B / "fixes"
LONDON = ZoneInfo("Europe/London")
HOLDOUT = pd.Timestamp("2025-01-01", tz="UTC")

from apexbt.config import RiskConfig, RollingDrawdownWindow  # noqa: E402
from apexbt.engine import BacktestEngine  # noqa: E402
from apexbt.metrics import compute_metrics  # noqa: E402


def load_mod(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def breakers() -> dict[str, RiskConfig | None]:
    return {
        "off": None,
        "20d_6pct": RiskConfig(
            rolling_dd_breaker_enabled=True,
            rolling_dd_windows=(RollingDrawdownWindow(20, 0.06),),
        ),
    }


def rolling_dd(eq: list[Any], days: int) -> float:
    """Max rolling drawdown from the peak within a trailing calendar window."""
    if len(eq) < 2:
        return 0.0
    s = pd.Series(
        [p.equity_usd for p in eq],
        index=pd.DatetimeIndex([p.ts for p in eq]).tz_convert("UTC"),
    )
    daily = s.resample("1D").last().dropna()
    if len(daily) < 2:
        return 0.0
    peak = daily.rolling(f"{days}D", min_periods=1).max()
    dd = (peak - daily) / peak
    return float(dd.max())


def side_split(trades: list[Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for side in ("LONG", "SHORT"):
        ts = [t for t in trades if t.side.value == side]
        out[side.lower()] = {
            "trades": len(ts),
            "net_pnl_usd": round(float(sum(t.net_pnl_usd for t in ts)), 2),
        }
    return out


def season_split(trades: list[Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for label in ("BST", "GMT"):
        ts = []
        for t in trades:
            e = t.entry_ts if t.entry_ts.tzinfo else t.entry_ts.replace(tzinfo=UTC)
            dst = e.astimezone(LONDON).dst()
            is_bst = dst is not None and dst.total_seconds() != 0
            if (label == "BST") == is_bst:
                ts.append(t)
        out[label] = {
            "trades": len(ts),
            "net_pnl_usd": round(float(sum(t.net_pnl_usd for t in ts)), 2),
            "long_pnl_usd": round(
                float(sum(t.net_pnl_usd for t in ts if t.side.value == "LONG")), 2
            ),
            "short_pnl_usd": round(
                float(sum(t.net_pnl_usd for t in ts if t.side.value == "SHORT")), 2
            ),
        }
    return out


def year_split(trades: list[Any]) -> dict[str, float]:
    out: dict[str, float] = {}
    for t in trades:
        y = str(t.entry_ts.year)
        out[y] = round(out.get(y, 0.0) + float(t.net_pnl_usd), 2)
    return dict(sorted(out.items()))


def summarize(
    eq: list[Any], trades: list[Any], skipped: list[Any], bpy: float, seasonal: bool
) -> dict[str, Any]:
    m = compute_metrics(
        equity_curve=eq,
        trades=trades,
        skipped=skipped,
        initial_equity=eq[0].equity_usd if eq else 500.0,
        bars_per_year=bpy,
    )
    skips = Counter(str(s.reason.value) for s in skipped)
    res: dict[str, Any] = {
        "sharpe": round(float(m.get("sharpe", 0.0)), 4),
        "cagr": round(float(m.get("cagr", 0.0)), 4),
        "total_return": round(float(m.get("total_return", 0.0)), 4),
        "max_drawdown": round(float(m.get("max_drawdown", 0.0)), 4),
        "rolling_5d_dd": round(rolling_dd(eq, 5), 4),
        "rolling_20d_dd": round(rolling_dd(eq, 20), 4),
        "trades": len(trades),
        "side_split": side_split(trades),
        "by_year_pnl_usd": year_split(trades),
        "skips": dict(skips),
        "rolling_breaker_skips": sum(
            v for k, v in skips.items() if k.startswith("ROLLING")
        ),
    }
    if seasonal:
        res["season_split"] = season_split(trades)
    return res


def run_metals(trials: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sys.path.insert(0, str(G3B / "metals"))
    rd = load_mod("metals_run_discovery", G3B / "metals" / "run_discovery.py")
    common = sys.modules["common"]
    orig = sys.modules["strategies"]
    fixed = load_mod("strategies_fixed_metals", FIX / "metals" / "strategies.py")

    tf = "H4"
    prof_name = "exness-standard-cent"
    wf = common.WF_CONFIGS[tf]
    pair = common.load_metals_data(["XAUUSD", "XAGUSD"], tf, start_utc=wf["dev_start"])
    pair = {k: v[v["ts"] < HOLDOUT].reset_index(drop=True) for k, v in pair.items()}
    assert pair["XAUUSD"]["ts"].max() < HOLDOUT
    blocks, k_is = rd.build_blocks(pair["XAUUSD"], tf)
    rows = []
    for version, mod in (("original", orig), ("fixed", fixed)):
        for brk, brk_cfg in breakers().items():
            for mult in (1.0, 1.5, 2.0):
                prof = common.load_profiles()[prof_name]
                cfg = common.BacktestConfig(
                    timeframe=tf,
                    bars_per_year=common.BARS_PER_YEAR[tf],
                    risk=brk_cfg or RiskConfig(),
                    costs=common.build_cost_config(
                        ["XAUUSD", "XAGUSD"], spread_stress_mult=mult
                    ),
                    overrides=common.OVERRIDES,
                )
                engine = common.BacktestEngine(profile=prof, config=cfg)
                block_results = []
                for b_idx, (b_start, b_end) in enumerate(blocks):
                    base = mod.T01MetalsTSMOM("XAUUSD", 30, "atr_trail", 2.0)
                    strat = mod.GSRFilteredStrategy(
                        base, "XAUUSD", filter_mode="metal_agree", ema_len=20
                    )
                    block_results.append(
                        common.run_warmup_window(
                            engine=engine,
                            data=pair,
                            strategy=strat,
                            window_start_ts=b_start,
                            window_end_ts=b_end,
                            warmup_bars=wf["warmup_bars"],
                            run_id=f"{version}_{brk}_{mult}_{b_idx}",
                            call_during_warmup=False,
                        )
                    )
                st = common.stitch_oos_results(
                    block_results[k_is:], bars_per_year=common.BARS_PER_YEAR[tf]
                )
                halt_events = sum(
                    len(r.metadata.get("rolling_dd_halt_events", []))
                    for r in block_results[k_is:]
                )
                row = {
                    "instrument": "XAUUSD",
                    "profile": prof_name,
                    "timeframe": tf,
                    "strategy": "T01_lb30_atr_trail__GSR_metal_agree",
                    "version": version,
                    "breaker": brk,
                    "cost_mult": mult,
                    "oos_start": str(blocks[k_is][0]),
                    "oos_end": str(blocks[-1][1]),
                    "rolling_halt_events": halt_events,
                    **summarize(
                        st["equity_curve"],
                        st["trades"],
                        st["skipped"],
                        common.BARS_PER_YEAR[tf],
                        False,
                    ),
                }
                rows.append(row)
                trials.append({**row, "stage": "fixes_dev_oos"})
                print(
                    "metals",
                    version,
                    brk,
                    mult,
                    row["sharpe"],
                    row["trades"],
                    row["max_drawdown"],
                    flush=True,
                )
    return rows


def run_fx(trials: list[dict[str, Any]]) -> list[dict[str, Any]]:
    code = G3B / "fx-majors" / "code"
    # Drop the metals modules so fx-majors imports its own strategies/common names.
    while str(G3B / "metals") in sys.path:
        sys.path.remove(str(G3B / "metals"))
    for name in ("strategies", "common"):
        sys.modules.pop(name, None)
    sys.path.insert(0, str(code))
    dl = load_mod("data_loader", code / "data_loader.py")
    load_mod("runner_dev", code / "runner_dev.py")
    orig = sys.modules["strategies"]
    fixed = load_mod("strategies_fixed_fx", FIX / "fx-majors" / "strategies.py")

    tf = "M15"
    bpy = dl.BARS_PER_YEAR[tf]
    df = dl.load_symbol_df("USDJPY", tf, "2020-01-01", "2025-01-01")
    assert df["ts"].max() < HOLDOUT
    dev = json.loads(
        (G3B / "fx-majors" / "results" / "USDJPY_M15_dev.json").read_text()
    )
    oos_start = dev["profiles"]["exness-standard-cent"]["wf_selection_oos"]["oos_start"]
    oos_ts = pd.Timestamp(oos_start, tz="UTC")
    idx = int(df["ts"].searchsorted(oos_ts))
    df_oos = df.iloc[max(0, idx - 300) :].reset_index(drop=True)

    specs = {
        "ORBLON_7_8_time_stop": dict(
            session_name="ORB_LONDON",
            range_start_h=7,
            range_end_h=8,
            entry_end_h=12,
            flat_h=17,
            exit_mode="time_stop",
        ),
        "ORBASIA_0_6_time_stop": dict(
            session_name="ORB_ASIAN",
            range_start_h=0,
            range_end_h=6,
            entry_end_h=11,
            flat_h=17,
            exit_mode="time_stop",
        ),
    }
    profiles = dl.load_exness_profiles()
    rows = []
    for spec_id, kw in specs.items():
        for pid in ("exness-standard-cent", "exness-standard"):
            for version, mod in (("original", orig), ("fixed", fixed)):
                for brk, brk_cfg in breakers().items():
                    for mult in (1.0, 1.5, 2.0):
                        cfg = dl.make_backtest_config(
                            "USDJPY", tf, spread_stress_mult=mult
                        )
                        if brk_cfg is not None:
                            cfg = replace(cfg, risk=brk_cfg)
                        eng = BacktestEngine(profiles[pid], cfg)
                        res = eng.run({"USDJPY": df_oos}, mod.FX_SessionORB(**kw))
                        eq = [
                            p for p in res.equity_curve if pd.Timestamp(p.ts) >= oos_ts
                        ]
                        tr = [
                            t for t in res.trades if pd.Timestamp(t.entry_ts) >= oos_ts
                        ]
                        sk = [s for s in res.skipped if pd.Timestamp(s.ts) >= oos_ts]
                        row = {
                            "instrument": "USDJPY",
                            "profile": pid,
                            "timeframe": tf,
                            "strategy": spec_id,
                            "version": version,
                            "breaker": brk,
                            "cost_mult": mult,
                            "oos_start": oos_start,
                            "oos_end": "2024-12-31",
                            "rolling_halt_events": len(
                                res.metadata.get("rolling_dd_halt_events", [])
                            ),
                            **summarize(eq, tr, sk, bpy, True),
                        }
                        rows.append(row)
                        trials.append({**row, "stage": "fixes_dev_oos"})
                        print(
                            "fx",
                            spec_id,
                            pid,
                            version,
                            brk,
                            mult,
                            row["sharpe"],
                            row["trades"],
                            row["max_drawdown"],
                            flush=True,
                        )
    return rows


def main() -> None:
    trials: list[dict[str, Any]] = []
    out: dict[str, Any] = {
        "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "holdout_evaluated": False,
    }
    out["metals"] = run_metals(trials)
    out["fx_majors"] = run_fx(trials)
    (FIX / "results_dev_rerun.json").write_text(json.dumps(out, indent=2, default=str))
    with (FIX / "trials_fixes.jsonl").open("w") as fh:
        for t in trials:
            fh.write(json.dumps(t, default=str) + "\n")
    print("trials logged:", len(trials))


if __name__ == "__main__":
    main()

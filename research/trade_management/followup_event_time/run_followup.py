"""Follow-up trade-management evaluation: event_risk and time_stop.

Uses the canonical harness (canonical_eval.py) unchanged for candidates,
costs, windows, folds and metrics. Adds the configurations pre-registered in
PREREGISTRATION.md. Research only; no orders; trade management stays off.
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))

from research.trade_management.reconciliation import canonical_eval as ce  # noqa: E402
from research.trade_management.reconciliation.run_canonical import (  # noqa: E402
    folds_for,
    strip,
)

from apex.domain.trade_management import ManagementAction  # noqa: E402
from apex.domain.trade_management_invariants import (  # noqa: E402
    cost_buffered_breakeven,
)
from apex.trade_management.apexbt_adapter import (  # noqa: E402
    ApexBtTradeManagementHook,
)
from apex.trade_management.calendar import EventRiskWindow  # noqa: E402
from apex.trade_management.rules import (  # noqa: E402
    EventRiskRule,
    TimeStopRule,
    _build_proposal,
)

BAR = {
    "M15": pd.Timedelta(minutes=15),
    "H1": pd.Timedelta(hours=1),
    "H4": pd.Timedelta(hours=4),
    "D1": pd.Timedelta(days=1),
}
TIME_STOP_N = {
    "D1": (10, 20, 40),
    "H4": (30, 60, 120),
    "H1": (48, 96, 192),
    "M15": (16, 32, 64),
}
BOOK_CCY = {
    "BTCUSD": ("USD",),
    "XAUUSD": ("USD",),
    "USDJPY": ("USD", "JPY"),
    "NZDJPY": ("NZD", "JPY"),
}
N_FOLLOWUP = 63
N_TM_FAMILY = 324 + N_FOLLOWUP
PRIOR_CUMULATIVE = 43063 + 324  # scalping R3 chain + canonical TM trials
N_CUMULATIVE = PRIOR_CUMULATIVE + N_FOLLOWUP
PRIOR_VAR_SR_ANN = 1.7548


@dataclass(frozen=True)
class Config:
    variant_id: str
    rule: str  # baseline | time_stop | event_risk
    params: dict[str, Any]


def configs_for(tf: str) -> list[Config]:
    out = [Config(ce.BASELINE, "baseline", {})]
    for n in TIME_STOP_N[tf]:
        out.append(Config(f"time_stop_n{n}", "time_stop", {"max_bars": n}))
    for w in ("1bar", "1bar+60m"):
        for action in ("exit", "be"):
            out.append(
                Config(
                    f"event_risk_{w}_{action}",
                    "event_risk",
                    {"window": w, "action": action},
                )
            )
    return out


class _Policy:
    def __init__(self, policy_id: str, rule: object) -> None:
        self.policy_id = policy_id
        self.rule = rule

    def evaluate(self, ctx: object) -> tuple[Any, ...]:
        p = self.rule.evaluate(ctx, policy_id=self.policy_id, policy_version="1.0.0")
        return () if p is None else (p,)


@dataclass(frozen=True)
class EventBreakEvenRule:
    """Pre-registered event_risk 'be' action: cost-buffered break-even in window."""

    rule_id: str = "event_risk"
    priority: int = 22

    def evaluate(self, ctx: object, *, policy_id: str, policy_version: str) -> object:
        if ctx.event_calendar is None:
            return None
        if not ctx.event_calendar.active_windows(ctx.position.symbol, ctx.now):
            return None
        pos = ctx.position
        sl = cost_buffered_breakeven(pos, pos.accrued_cost_price)
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.MOVE_STOP,
            requested_stop=sl,
            reason_code="EVENT_RISK_BREAKEVEN",
            priority=self.priority,
        )


class PreEventCalendar:
    """Calendar queried at bar close: active if an event is in [close, close+W).

    next_open maps each bar open to the next bar open of the same series,
    which is the bar close and the moment a queued action executes.
    """

    def __init__(
        self,
        events: dict[str, list[datetime]],
        next_open: dict[str, dict[datetime, datetime]],
        window: timedelta,
    ) -> None:
        self.events = events
        self.next_open = next_open
        self.window = window

    def active_windows(self, symbol: str, now: datetime) -> tuple[EventRiskWindow, ...]:
        close = self.next_open.get(symbol, {}).get(now)
        if close is None:
            return ()
        evs = self.events.get(symbol, [])
        i = bisect.bisect_left(evs, close)
        if i < len(evs) and evs[i] < close + self.window:
            t = evs[i]
            return (
                EventRiskWindow(
                    event_id=f"hist-{t.isoformat()}",
                    symbol_or_currency=symbol,
                    title="high-impact event",
                    starts_at=close,
                    ends_at=close + self.window,
                    impact="HIGH",
                ),
            )
        return ()


def load_events(path: Path) -> dict[str, list[datetime]]:
    cal = pd.read_csv(path)
    cal = cal[cal["time_method"] != "unresolved"]
    cal["ts"] = pd.to_datetime(cal["scheduled_at_utc"], utc=True, format="ISO8601")
    out: dict[str, list[datetime]] = {}
    for sym, ccys in BOOK_CCY.items():
        ts = cal[cal["currency"].isin(ccys)]["ts"].drop_duplicates().sort_values()
        out[sym] = [t.to_pydatetime() for t in ts]
    return out


def next_open_map(c: object) -> dict[str, dict[datetime, datetime]]:
    out: dict[str, dict[datetime, datetime]] = {}
    for sym, df in c.data.items():
        ts = pd.DatetimeIndex(df["ts"])
        if ts.tz is None:
            ts = ts.tz_localize("UTC")
        py = [t.to_pydatetime() for t in ts]
        out[sym] = {py[i]: py[i + 1] for i in range(len(py) - 1)}
    return out


_C: dict[str, Any] = {}


def _init(gate3: str, exness: str, calendar: str) -> None:
    cands, prov = ce.load_candidates(Path(gate3), Path(exness), "gate3")
    _C["cands"] = {c.candidate_id: c for c in cands}
    _C["prov"] = prov
    _C["events"] = load_events(Path(calendar))
    _C["next"] = {c.candidate_id: next_open_map(c) for c in cands}


def simulate(
    c: object, cfg: Config, *, cost_mult: float, end: pd.Timestamp | None
) -> dict[str, Any]:
    from apexbt.engine import BacktestEngine

    data = {}
    for sym, df in c.data.items():
        data[sym] = df if end is None else df[df["ts"] < end].reset_index(drop=True)
    conf = replace(
        c.config, costs=replace(c.config.costs, spread_stress_mult=cost_mult)
    )
    hook = None
    if cfg.rule == "time_stop":
        hook = ApexBtTradeManagementHook(
            _Policy(cfg.variant_id, TimeStopRule(max_bars=int(cfg.params["max_bars"])))
        )
    elif cfg.rule == "event_risk":
        w = BAR[c.timeframe]
        if cfg.params["window"] == "1bar+60m":
            w = w + pd.Timedelta(minutes=60)
        cal = PreEventCalendar(
            {c.symbol: _C["events"][c.symbol]},
            {c.symbol: _C["next"][c.candidate_id].get(c.symbol, {})},
            w.to_pytimedelta(),
        )
        rule: object = (
            EventRiskRule(close_on_event=True)
            if cfg.params["action"] == "exit"
            else EventBreakEvenRule()
        )
        hook = ApexBtTradeManagementHook(
            _Policy(cfg.variant_id, rule), event_calendar=cal
        )
    res = BacktestEngine(c.profile, conf).run(
        data, c.factory(), trade_management_hook=hook
    )
    eq = pd.Series(
        [
            p.equity_usd if hasattr(p, "equity_usd") else p.balance_usd
            for p in res.equity_curve
        ],
        index=pd.DatetimeIndex([p.ts for p in res.equity_curve]),
    )
    trades = [
        {
            "position_id": int(t.position_id),
            "side": str(getattr(t.side, "value", t.side)),
            "entry_ts": pd.Timestamp(t.entry_ts),
            "exit_ts": pd.Timestamp(t.exit_ts),
            "net": float(t.net_pnl_usd),
            "gross": float(t.gross_pnl_usd),
            "risk": float(t.initial_risk_usd),
            "cost": float(t.spread_slippage_cost_usd)
            + float(t.commission_usd)
            - float(t.swap_usd),
            "reason": t.exit_reason,
            "bars": int(t.bars_held),
        }
        for t in res.trades
    ]
    applied = 0 if hook is None else len(hook.applied_proposals)
    reasons: dict[str, int] = {}
    for t in trades:
        reasons[str(t["reason"])] = reasons.get(str(t["reason"]), 0) + 1
    return {"equity": eq, "trades": trades, "applied": applied, "reasons": reasons}


def _task(args: tuple[str, str, float, bool]) -> tuple[Any, ...]:
    cid, vid, mult, full = args
    c = _C["cands"][cid]
    cfg = next(x for x in configs_for(c.timeframe) if x.variant_id == vid)
    t0 = time.time()
    sim = simulate(c, cfg, cost_mult=mult, end=None if full else ce.DEV_END)
    return cid, vid, mult, full, sim, time.time() - t0


def neighbours(cfg: Config, tf: str) -> list[str]:
    if cfg.rule == "time_stop":
        ns = list(TIME_STOP_N[tf])
        i = ns.index(int(cfg.params["max_bars"]))
        return [f"time_stop_n{ns[j]}" for j in (i - 1, i + 1) if 0 <= j < len(ns)]
    if cfg.rule == "event_risk":
        other = "1bar+60m" if cfg.params["window"] == "1bar" else "1bar"
        return [f"event_risk_{other}_{cfg.params['action']}"]
    return []


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gate3", default="/workspace/apex-research/gate3/data")
    ap.add_argument("--exness", default="/workspace/apex-research/exness-data/parquet")
    ap.add_argument(
        "--calendar",
        default=str(HERE / "calendar" / "historical_high_impact_calendar.csv"),
    )
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--candidates", default="")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    cands, prov = ce.load_candidates(Path(args.gate3), Path(args.exness), "gate3")
    if args.candidates:
        keep = set(args.candidates.split(","))
        cands = [c for c in cands if c.candidate_id in keep]
    tasks = []
    for c in cands:
        for cfg in configs_for(c.timeframe):
            for mult, full in ((1.0, False), (1.5, False), (2.0, False), (1.0, True)):
                tasks.append((c.candidate_id, cfg.variant_id, mult, full))
    weight = {"M15": 3, "H1": 2, "H4": 1, "D1": 0}
    tf = {c.candidate_id: c.timeframe for c in cands}
    tasks.sort(key=lambda t: -weight[tf[t[0]]])

    sims: dict[tuple[Any, ...], dict[str, Any]] = {}
    ledger: list[dict[str, Any]] = []
    t_all = time.time()
    with ProcessPoolExecutor(
        max_workers=args.workers,
        initializer=_init,
        initargs=(args.gate3, args.exness, args.calendar),
    ) as pool:
        for cid, vid, mult, full, sim, el in pool.map(_task, tasks):
            sims[(cid, vid, mult, full)] = sim
            ledger.append(
                {
                    "candidate_id": cid,
                    "variant_id": vid,
                    "cost_mult": mult,
                    "window": "full_incl_2025plus" if full else "development_lt_2025",
                    "elapsed_s": round(el, 2),
                    "positions": len(ce.positions_from_trades(sim["trades"])),
                    "applied_tm_proposals": sim["applied"],
                }
            )
            print(
                f"{cid} {vid} x{mult} {'full' if full else 'dev'} {el:.1f}s", flush=True
            )

    results: dict[str, Any] = {"candidates": {}}
    trial_sharpes_daily: list[float] = []
    for c in cands:
        folds = folds_for(c)
        cfgs = configs_for(c.timeframe)
        vids = [x.variant_id for x in cfgs]
        cres: dict[str, Any] = {
            "symbol": c.symbol,
            "timeframe": c.timeframe,
            "profile_id": c.profile_id,
            "oos_start": str(c.oos_start),
            "dev_end": str(ce.DEV_END),
            "folds": [[str(a), str(b)] for a, b in folds],
            "variants": {},
        }
        daily: dict[str, pd.Series] = {}
        for vid in vids:
            vres: dict[str, Any] = {}
            for mult, key in ((1.0, "cost_1x"), (1.5, "cost_1_5x"), (2.0, "cost_2x")):
                sim = sims[(c.candidate_id, vid, mult, False)]
                m = ce.window_metrics(sim, c.oos_start, ce.DEV_END, c.ann)
                vres[key] = strip(m)
                vres[key]["applied_tm_proposals"] = sim["applied"]
                if mult == 1.0:
                    vres["exit_reasons_full_dev_run"] = sim["reasons"]
                    daily[vid] = pd.Series(
                        m["daily_returns"],
                        index=pd.to_datetime(m["daily_index"], utc=True),
                    )
                    vres["folds"] = [
                        strip(ce.window_metrics(sim, a, b, c.ann)) for a, b in folds
                    ]
                    r = np.asarray(m["daily_returns"], dtype=float)
                    if vid != ce.BASELINE and len(r) > 2 and np.std(r, ddof=1) > 0:
                        trial_sharpes_daily.append(
                            float(np.mean(r) / np.std(r, ddof=1))
                        )
            full = sims[(c.candidate_id, vid, 1.0, True)]
            last = pd.Timestamp(full["equity"].index[-1]) + pd.Timedelta(days=1)
            vres["holdout_2025plus_consistency"] = strip(
                ce.window_metrics(full, ce.DEV_END, last, c.ann)
            )
            cres["variants"][vid] = vres
        base_daily = daily[ce.BASELINE]
        b = cres["variants"][ce.BASELINE]
        for cfg in cfgs:
            vid = cfg.variant_id
            v = cres["variants"][vid]
            if vid == ce.BASELINE:
                continue
            joined = pd.concat(
                [daily[vid], base_daily], axis=1, keys=["v", "b"]
            ).fillna(0.0)
            v["paired_sharpe_diff_vs_baseline"] = ce.stationary_bootstrap_diff(
                joined["v"].to_numpy(), joined["b"].to_numpy(), c.ann
            )
            v["folds_better"] = sum(
                1
                for fv, fb in zip(v["folds"], b["folds"], strict=True)
                if fv.get("sharpe", 0.0) > fb.get("sharpe", 0.0)
            )
            bs, vs = b["cost_1x"]["sharpe"], v["cost_1x"]["sharpe"]
            bdd, vdd = b["cost_1x"]["max_dd_pct"], v["cost_1x"]["max_dd_pct"]
            pd_ = v["paired_sharpe_diff_vs_baseline"]
            ci_low = pd_.get("lo")
            v["criteria"] = {
                "c1_sharpe_ge_base_plus_002": bool(vs >= bs + 0.02),
                "c2_expectancy_gt_base": bool(
                    v["cost_1x"]["expectancy_usd"] > b["cost_1x"]["expectancy_usd"]
                ),
                "c3_cost_1_5x": bool(
                    v["cost_1_5x"]["sharpe"] > b["cost_1_5x"]["sharpe"]
                    and v["cost_1_5x"]["sharpe"] > 0
                ),
                "c4_dd_guardrail": bool(vdd <= max(bdd * 1.10, bdd + 0.50)),
                "c5_paired_ci_above_zero": None if ci_low is None else bool(ci_low > 0),
                "c7_neighbour_beats_baseline": any(
                    cres["variants"][n]["cost_1x"]["sharpe"] > bs
                    for n in neighbours(cfg, c.timeframe)
                ),
            }
        mat = pd.DataFrame(daily).fillna(0.0)
        try:
            pbo = ce.cscv_pbo(mat, n_blocks=10).to_dict()
            cres["cscv_pbo"] = {
                k: v for k, v in pbo.items() if k not in ("logits", "oos_rank_pcts")
            }
        except Exception as exc:
            cres["cscv_pbo"] = {"error": repr(exc)}
        results["candidates"][c.candidate_id] = cres

    var_f = (
        float(np.var(trial_sharpes_daily, ddof=1))
        if len(trial_sharpes_daily) > 2
        else None
    )
    for c in cands:
        cres = results["candidates"][c.candidate_id]
        for vid, vres in cres["variants"].items():
            sim = sims[(c.candidate_id, vid, 1.0, False)]
            rets = ce.window_metrics(sim, c.oos_start, ce.DEV_END, c.ann)[
                "daily_returns"
            ]
            vres["dsr"] = {
                "n_obs_days": len(rets),
                "dsr_n_followup_63": round(ce.dsr(rets, N_FOLLOWUP, var_f), 6),
                "dsr_n_tm_family_387": round(ce.dsr(rets, N_TM_FAMILY, var_f), 6),
                "dsr_n_cumulative": round(
                    ce.dsr(rets, N_CUMULATIVE, PRIOR_VAR_SR_ANN / c.ann), 6
                ),
            }
            if vid != ce.BASELINE:
                cr = vres["criteria"]
                cr["c6_dsr_cumulative_ge_095"] = bool(
                    vres["dsr"]["dsr_n_cumulative"] >= 0.95
                )
                cr["adopted"] = all(x is True for x in cr.values())
    results["trial_counts"] = {
        "followup_new_trials": N_FOLLOWUP,
        "followup_simulations": len(ledger),
        "tm_family_after_followup": N_TM_FAMILY,
        "prior_cumulative_through_scalping_r3": 43063,
        "canonical_tm_trials_added": 324,
        "cumulative_before_followup": PRIOR_CUMULATIVE,
        "cumulative_after_followup": N_CUMULATIVE,
        "sr_variance_daily_across_followup_trials": var_f,
    }
    results["data_provenance"] = prov
    results["calendar_sha256"] = hashlib.sha256(
        Path(args.calendar).read_bytes()
    ).hexdigest()
    (out / "results.json").write_text(json.dumps(results, indent=1, default=str) + "\n")
    pd.DataFrame(ledger).to_csv(out / "trial_ledger.csv", index=False)
    hashes = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(out.iterdir())
        if p.is_file() and p.name != "output_hashes.json"
    }
    (out / "output_hashes.json").write_text(json.dumps(hashes, indent=1) + "\n")
    print("done", round(time.time() - t_all, 1), "s")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Monte Carlo simulation of the APEX 8-book Exness Pro demo portfolio.

Inputs: per-position baseline (initial stop only) trades re-extracted with
extract_trades.py from the canonical trade-management evaluation engine
(research/trade_management/reconciliation/canonical_eval.py), gate3 prices.

Research only. Does not touch the live runner, MT5 or any bridge.
"""

from __future__ import annotations

import math
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

BOOKS = [
    "T09_BTC_D1_CENT",
    "T09_BTC_H4_CENT",
    "T09_BTC_H1_CENT",
    "P2_BTCUSD_ROC_H4_CENT",
    "P3_BTCUSD_VOLEXP_H4_CENT",
    "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
    "P1_NZDJPY_SQZ_H4_STD",
    "P1_XAUUSD_T09_H4_CENT",
]
SYMBOL = {
    "T09_BTC_D1_CENT": "BTCUSD",
    "T09_BTC_H4_CENT": "BTCUSD",
    "T09_BTC_H1_CENT": "BTCUSD",
    "P2_BTCUSD_ROC_H4_CENT": "BTCUSD",
    "P3_BTCUSD_VOLEXP_H4_CENT": "BTCUSD",
    "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20": "USDJPY",
    "P1_NZDJPY_SQZ_H4_STD": "NZDJPY",
    "P1_XAUUSD_T09_H4_CENT": "XAUUSD",
}
BTC_BOOKS = {i for i, b in enumerate(BOOKS) if SYMBOL[b] == "BTCUSD"}
# Backtests ran on cent profiles (contract 1/100 of standard) except NZDJPY (standard).
# Exness Pro contract sizes equal standard, so cent lots x100 = Pro lots.
PRO_FACTOR = {b: (1.0 if b == "P1_NZDJPY_SQZ_H4_STD" else 100.0) for b in BOOKS}

START_EQUITY = 504.51
WINDOW_START = pd.Timestamp("2021-12-10 00:00:00+00:00")  # London ORB OOS start
WINDOW_END = pd.Timestamp("2026-11-03 20:00:00+00:00")  # earliest last exit (NZDJPY)
DAY = 86400.0
H_MONTHS = {m: m * 365.25 / 12 for m in range(1, 13)}
MEAN_BLOCK_DAYS = 20.0


def load_trades(trade_dir: Path, source: str = "gate3") -> tuple[pd.DataFrame, dict]:
    frames = []
    meta = {}
    for i, b in enumerate(BOOKS):
        d = pd.read_csv(
            trade_dir / f"{source}_{b}.csv", parse_dates=["entry_ts", "exit_ts"]
        )
        d = d[d.oos].copy()
        d["book"] = i
        dev = d[d.entry_ts < "2025-01-01"]
        meta[b] = {
            "oos_trades_all": len(d),
            "dev_trades": len(dev),
            "dev_expectancy_usd": float(dev.net_usd.mean()),
            "oos_expectancy_usd_all": float(d.net_usd.mean()),
            "holdout_2025plus_trades": int((d.entry_ts >= "2025-01-01").sum()),
            "holdout_2025plus_expectancy_usd": float(
                d[d.entry_ts >= "2025-01-01"].net_usd.mean()
            ),
        }
        w = d[(d.entry_ts >= WINDOW_START) & (d.entry_ts < WINDOW_END)].copy()
        frames.append(w)
        meta[b]["window_trades"] = len(w)
    df = pd.concat(frames, ignore_index=True)
    df["R"] = df.net_usd / df.initial_risk_usd
    df["risk_per_pro_lot"] = (
        df.initial_risk_usd / df.lots * df.book.map(lambda i: PRO_FACTOR[BOOKS[i]])
    )
    df["minlot_risk_usd"] = 0.01 * df.risk_per_pro_lot
    t0 = WINDOW_START
    df["entry_d"] = (df.entry_ts - t0).dt.total_seconds() / DAY
    df["exit_d"] = (df.exit_ts - t0).dt.total_seconds() / DAY
    df["exit_d"] = np.maximum(df.exit_d, df.entry_d + 1.0 / 24)
    df["side_i"] = np.where(df.side.str.upper().str.contains("LONG|BUY"), 1, -1)
    df = df.sort_values("entry_d").reset_index(drop=True)
    years = (WINDOW_END - WINDOW_START).days / 365.25
    for i, b in enumerate(BOOKS):
        s = df[df.book == i]
        meta[b].update(
            window_trades_per_year=float(len(s) / years),
            window_expectancy_R=float(s.R.mean()),
            window_sd_R=float(s.R.std()),
            window_win_rate=float((s.R > 0).mean()),
            window_minlot_risk_usd_median=float(s.minlot_risk_usd.median()),
            window_minlot_risk_pct_median=float(
                s.minlot_risk_usd.median() / START_EQUITY * 100
            ),
            window_share_minlot_le_1pct=float(
                (s.minlot_risk_usd <= 0.01 * START_EQUITY).mean()
            ),
            window_share_minlot_le_3_5pct=float(
                (s.minlot_risk_usd <= 0.035 * START_EQUITY).mean()
            ),
            median_hold_hours=float(
                ((s.exit_ts - s.entry_ts).dt.total_seconds() / 3600).median()
            ),
        )
    meta["_window"] = {
        "start": str(WINDOW_START),
        "end": str(WINDOW_END),
        "years": years,
        "trades": len(df),
    }
    return df, meta


# ---------------------------------------------------------------- path generation
def gen_block_path(
    df: pd.DataFrame, rng: np.random.Generator, horizon: float, mean_block: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Stationary bootstrap over calendar time: blocks of consecutive days keep
    cross-book co-timing and clustering."""
    total_days = (WINDOW_END - WINDOW_START).days
    ent = df.entry_d.to_numpy()
    parts = []
    t = 0.0
    p = 1.0 / mean_block
    while t < horizon:
        L = rng.geometric(p)
        s = rng.uniform(0, max(total_days - L, 1e-9))
        lo, hi = np.searchsorted(ent, s, "left"), np.searchsorted(ent, s + L, "left")
        if hi > lo:
            idx = np.arange(lo, hi)
            parts.append((idx, t - s))
        t += L
    if not parts:
        return np.array([], dtype=int), np.array([]), np.array([])
    idx = np.concatenate([a for a, _ in parts])
    shift = np.concatenate([np.full(len(a), sh) for a, sh in parts])
    e = ent[idx] + shift
    x = df.exit_d.to_numpy()[idx] + shift
    keep = e < horizon
    return idx[keep], e[keep], x[keep]


def gen_iid_path(
    df: pd.DataFrame, rng: np.random.Generator, horizon: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """iid bootstrap: each book keeps its own trade count distribution via a
    homogeneous Poisson process; trades are drawn independently, so clustering
    and cross-book co-timing are destroyed."""
    total_days = (WINDOW_END - WINDOW_START).days
    idx_all, e_all = [], []
    books = df.book.to_numpy()
    for i in range(len(BOOKS)):
        pool = np.flatnonzero(books == i)
        n = rng.poisson(len(pool) / total_days * horizon)
        if n == 0:
            continue
        idx_all.append(rng.choice(pool, n))
        e_all.append(rng.uniform(0, horizon, n))
    if not idx_all:
        return np.array([], dtype=int), np.array([]), np.array([])
    idx = np.concatenate(idx_all)
    e = np.concatenate(e_all)
    x = e + (df.exit_d.to_numpy()[idx] - df.entry_d.to_numpy()[idx])
    return idx, e, x


# ---------------------------------------------------------------- portfolio engine
def simulate_path(
    trades: list[tuple],
    horizon: float,
    risk_pct: float,
    r_override: np.ndarray | None = None,
) -> dict:
    """Simulate one portfolio path.

    trades: list of (entry_d, exit_d, book, side, R, minlot_risk_usd, k)
    sorted by entry.

    Rules: equity-based sizing floored to 0.01 lot; min-lot exception <= 3.5%
    and one at a time; max 4 positions; max 2 BTCUSD; no opposite side on a
    symbol; one position per book; aggregate open risk <= 2% (exception admitted
    while exception + other open risk <= 4.5%); daily 2.5% (22:00 UTC reset),
    rolling 5d 4% and 20d 6% halts pause new entries until the window clears.
    Equity is realized balance (P&L booked at exit).
    """
    eq = START_EQUITY
    peak = eq
    maxdd = 0.0
    open_pos: list[
        list
    ] = []  # [exit_d, book, symbol, side, risk_usd, exception, R, pnl_mult]
    realized_by_book = np.zeros(len(BOOKS))
    taken_by_book = np.zeros(len(BOOKS), dtype=int)
    skipped = {
        "minlot": 0,
        "concurrency": 0,
        "halt": 0,
        "aggregate": 0,
        "opposite": 0,
        "book_busy": 0,
        "exception_busy": 0,
    }
    # equity history for rolling windows
    hist_t = [0.0]
    hist_e = [eq]
    # daily tracker
    cur_day = None
    day_start = eq
    halt_counts = {"daily": 0, "5d": 0, "20d": 0}
    halt_active = {"daily": False, "5d": False, "20d": False}
    snaps = {}
    snap_points = sorted(H_MONTHS.items())
    si = 0
    min_eq = eq
    t_750 = math.nan
    t_1000 = math.nan
    t_double = math.nan
    t_ruin = math.nan
    n_taken = 0
    sum_r_taken = 0.0

    def day_key(t: float) -> int:
        return math.floor(t - 22.0 / 24.0)

    def close_until(t: float) -> None:
        nonlocal eq, peak, maxdd, min_eq, t_750, t_1000, t_double, t_ruin
        open_pos.sort(key=lambda p: p[0])
        while open_pos and open_pos[0][0] <= t:
            p = open_pos.pop(0)
            pnl = p[6] * p[4]
            eq += pnl
            realized_by_book[p[1]] += pnl
            hist_t.append(p[0])
            hist_e.append(eq)
            if eq > peak:
                peak = eq
            dd = (peak - eq) / peak
            if dd > maxdd:
                maxdd = dd
            if eq < min_eq:
                min_eq = eq
            if math.isnan(t_750) and eq >= 750:
                t_750 = p[0]
            if math.isnan(t_1000) and eq >= 1000:
                t_1000 = p[0]
            if math.isnan(t_double) and eq >= 2 * START_EQUITY:
                t_double = p[0]
            if math.isnan(t_ruin) and eq < 250:
                t_ruin = p[0]
            check_halts(p[0], record_episode=True)

    def window_peak(t: float, days: float) -> float:
        pk = eq
        for k in range(len(hist_t) - 1, -1, -1):
            if hist_t[k] < t - days:
                break
            if hist_e[k] > pk:
                pk = hist_e[k]
        return pk

    def check_halts(t: float, record_episode: bool) -> bool:
        nonlocal cur_day, day_start
        dk = day_key(t)
        if dk != cur_day:
            cur_day = dk
            day_start = eq
            halt_active["daily"] = False
        d_dd = (day_start - eq) / day_start if day_start > 0 else 0
        states = {
            "daily": d_dd >= 0.025,
            "5d": (lambda pk: (pk - eq) / pk >= 0.04)(window_peak(t, 5)),
            "20d": (lambda pk: (pk - eq) / pk >= 0.06)(window_peak(t, 20)),
        }
        for k, v in states.items():
            if v and not halt_active[k] and record_episode:
                halt_counts[k] += 1
            halt_active[k] = v
        return any(states.values())

    ti = 0
    n = len(trades)
    while ti < n or si < len(snap_points):
        # next snapshot time
        next_snap = snap_points[si][1] if si < len(snap_points) else math.inf
        if ti < n and trades[ti][0] <= next_snap:
            tr = trades[ti]
            ti += 1
            t = tr[0]
            close_until(t)
            halted = check_halts(t, record_episode=True)
            book, side, R, mlr = tr[2], tr[3], tr[4], tr[5]
            if r_override is not None:
                R = r_override[tr[6]]
            sym = SYMBOL[BOOKS[book]]
            if halted:
                skipped["halt"] += 1
                continue
            if any(p[1] == book for p in open_pos):
                skipped["book_busy"] += 1
                continue
            if len(open_pos) >= 4:
                skipped["concurrency"] += 1
                continue
            if sym == "BTCUSD" and sum(1 for p in open_pos if p[2] == "BTCUSD") >= 2:
                skipped["concurrency"] += 1
                continue
            if any(p[2] == sym and p[3] != side for p in open_pos):
                skipped["opposite"] += 1
                continue
            budget = risk_pct * eq
            exc_open = any(p[5] for p in open_pos)
            open_risk = sum(p[4] for p in open_pos)
            exception = False
            if mlr <= budget:
                lots = (
                    math.floor(budget / mlr + 1e-9) * 0.01
                )  # mlr = risk of one 0.01-lot
                risk_usd = lots * mlr / 0.01
            else:
                if mlr > 0.035 * eq:
                    skipped["minlot"] += 1
                    continue
                if exc_open:
                    skipped["exception_busy"] += 1
                    continue
                exception = True
                risk_usd = mlr
            if exception:
                if open_risk + risk_usd > 0.045 * eq + 1e-9:
                    skipped["aggregate"] += 1
                    continue
            else:
                cap = 0.02 * eq
                if exc_open:
                    cap = max(cap, 0.045 * eq)
                if open_risk + risk_usd > cap + 1e-9:
                    skipped["aggregate"] += 1
                    continue
            open_pos.append([tr[1], book, sym, side, risk_usd, exception, R])
            taken_by_book[book] += 1
            n_taken += 1
            sum_r_taken += R
        else:
            # snapshot: close everything up to the snapshot time
            close_until(next_snap)
            snaps[snap_points[si][0]] = eq
            si += 1
    close_until(horizon + 1e6)
    return {
        "snaps": snaps,
        "final": eq,
        "maxdd": maxdd,
        "min_eq": min_eq,
        "halt_counts": halt_counts,
        "t_750": t_750,
        "t_1000": t_1000,
        "t_double": t_double,
        "t_ruin": t_ruin,
        "by_book": realized_by_book,
        "taken_by_book": taken_by_book,
        "skipped": skipped,
        "n_taken": n_taken,
        "sum_r_taken": sum_r_taken,
    }


# ---------------------------------------------------------------- scenarios
DF: pd.DataFrame | None = None
BOOK_MEAN_R: np.ndarray | None = None


def build_trades(
    idx: np.ndarray, e: np.ndarray, x: np.ndarray, df: pd.DataFrame
) -> tuple[list[tuple], np.ndarray, np.ndarray, np.ndarray]:
    order = np.argsort(e, kind="stable")
    idx, e, x = idx[order], e[order], x[order]
    books = df.book.to_numpy()[idx]
    sides = df.side_i.to_numpy()[idx]
    R = df.R.to_numpy()[idx]
    mlr = df.minlot_risk_usd.to_numpy()[idx]
    trades = [
        (e[k], x[k], int(books[k]), int(sides[k]), float(R[k]), float(mlr[k]), k)
        for k in range(len(idx))
    ]
    return trades, books, e, R


def scenario_R(
    name: str, books: np.ndarray, e: np.ndarray, R: np.ndarray
) -> np.ndarray | None:
    if name in ("base",):
        return None
    mean_b = BOOK_MEAN_R[books]
    if name == "haircut50":
        return R - 0.5 * mean_b
    if name == "noedge":
        return R - mean_b
    if name == "btc_stress":
        # BTC books lose together: on any day where a BTC-book trade lost,
        # every BTC-book trade that day is forced to a loss of at least 1R
        # (stop-out), keeping worse outcomes as they were.
        Rn = R.copy()
        is_btc = np.isin(books, list(BTC_BOOKS))
        days = np.floor(e)
        losing_days = set(days[is_btc & (R < 0)].tolist())
        mask = is_btc & np.isin(days, list(losing_days))
        Rn[mask] = np.minimum(Rn[mask], -1.0)
        return Rn
    raise ValueError(name)


def run_chunk(args: tuple) -> list[dict]:
    scen, method, n_paths, seed, risk_pct, trade_dir = args
    df, _ = load_trades(Path(trade_dir))
    global DF, BOOK_MEAN_R
    DF = df
    BOOK_MEAN_R = np.array([df[df.book == i].R.mean() for i in range(len(BOOKS))])
    rng = np.random.default_rng(seed)
    horizon = H_MONTHS[12]
    out = []
    for _ in range(n_paths):
        if method == "block":
            idx, e, x = gen_block_path(df, rng, horizon, MEAN_BLOCK_DAYS)
        else:
            idx, e, x = gen_iid_path(df, rng, horizon)
        trades, books, ee, R = build_trades(idx, e, x, df)
        rov = scenario_R(scen, books, ee, R)
        res = simulate_path(trades, horizon, risk_pct, rov)
        out.append(res)
    return out


def run_scenario(
    scen: str,
    method: str,
    n_paths: int,
    risk_pct: float,
    trade_dir: str,
    workers: int = 8,
    seed0: int = 1000,
) -> list[dict]:
    per = math.ceil(n_paths / workers)
    args = [
        (scen, method, min(per, n_paths - k * per), seed0 + k, risk_pct, trade_dir)
        for k in range(workers)
        if n_paths - k * per > 0
    ]
    with Pool(workers) as pool:
        chunks = pool.map(run_chunk, args)
    return [r for c in chunks for r in c]


def pct(a: np.ndarray, q: float) -> float:
    return float(np.percentile(a, q))


def summarize(res: list[dict]) -> dict:
    n = len(res)
    fin = {m: np.array([r["snaps"][m] for r in res]) for m in (3, 6, 12)}
    maxdd = np.array([r["maxdd"] for r in res])
    s = {"paths": n}
    for m in (3, 6, 12):
        ret = fin[m] / START_EQUITY - 1
        s[f"m{m}"] = {
            "equity_pct": {f"p{q}": pct(fin[m], q) for q in (5, 25, 50, 75, 95)},
            "return_pct": {f"p{q}": pct(ret, q) * 100 for q in (5, 25, 50, 75, 95)},
            "mean_return_pct": float(ret.mean() * 100),
            "prob_loss": float((fin[m] < START_EQUITY).mean()),
            "prob_reach_750": float(np.mean([r["snaps"][m] >= 750 for r in res])),
            "prob_reach_1000": float(np.mean([r["snaps"][m] >= 1000 for r in res])),
        }
    s["maxdd_pct"] = {f"p{q}": pct(maxdd, q) * 100 for q in (5, 25, 50, 75, 95, 99)}
    s["prob_maxdd_ge"] = {
        f"{k}pct": float((maxdd >= k / 100).mean()) for k in (5, 10, 20, 30, 50)
    }
    for k in ("daily", "5d", "20d"):
        c = np.array([r["halt_counts"][k] for r in res])
        s[f"halt_{k}"] = {
            "prob_any": float((c > 0).mean()),
            "expected_per_year": float(c.mean()),
        }
    anyhalt = np.array([sum(r["halt_counts"].values()) for r in res])
    s["halt_any"] = {
        "prob_any": float((anyhalt > 0).mean()),
        "expected_episodes_per_year": float(anyhalt.mean()),
    }
    td = np.array([r["t_double"] for r in res])
    reached = ~np.isnan(td)
    s["double_within_12m"] = {
        "prob": float(reached.mean()),
        "days_pct_if_reached": {
            f"p{q}": pct(td[reached], q) for q in (5, 25, 50, 75, 95)
        }
        if reached.any()
        else None,
    }
    s["prob_below_250_anytime"] = float(
        np.mean([not math.isnan(r["t_ruin"]) for r in res])
    )
    s["prob_below_250_at_12m"] = float((fin[12] < 250).mean())
    bb = np.array([r["by_book"] for r in res])
    tb = np.array([r["taken_by_book"] for r in res])
    mean_pnl = bb.mean(axis=0)
    total = mean_pnl.sum()
    s["by_book"] = {
        BOOKS[i]: {
            "mean_pnl_usd_12m": float(mean_pnl[i]),
            "share_of_net_pnl": float(mean_pnl[i] / total) if total != 0 else None,
            "mean_trades_taken_12m": float(tb[:, i].mean()),
            "prob_book_loses_12m": float((bb[:, i] < 0).mean()),
        }
        for i in range(len(BOOKS))
    }
    btc_idx = sorted(BTC_BOOKS)
    s["btc_share_of_net_pnl"] = (
        float(mean_pnl[btc_idx].sum() / total) if total != 0 else None
    )
    # risk concentration: share of paths' P&L variance from BTC books
    btc_p = bb[:, btc_idx].sum(axis=1)
    oth_p = bb[:, [i for i in range(len(BOOKS)) if i not in BTC_BOOKS]].sum(axis=1)
    vb, vo, cov = btc_p.var(), oth_p.var(), np.cov(btc_p, oth_p)[0, 1]
    s["btc_variance_contribution"] = float((vb + cov) / (vb + vo + 2 * cov))
    s["corr_btc_vs_other_pnl"] = float(np.corrcoef(btc_p, oth_p)[0, 1])
    sk = {k: float(np.mean([r["skipped"][k] for r in res])) for k in res[0]["skipped"]}
    s["mean_skipped_signals_12m"] = sk
    s["mean_trades_taken_12m"] = float(np.mean([r["n_taken"] for r in res]))
    s["mean_R_taken"] = float(
        sum(r["sum_r_taken"] for r in res) / max(sum(r["n_taken"] for r in res), 1)
    )
    return s


def fan(res: list[dict]) -> dict:
    return {
        str(m): {
            f"p{q}": pct(np.array([r["snaps"][m] for r in res]), q)
            for q in (5, 25, 50, 75, 95)
        }
        for m in range(1, 13)
    }

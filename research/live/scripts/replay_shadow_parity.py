"""Replay 2025-01-01 -> latest history bar by bar through the live shadow loop and compare
with apexbt.BacktestEngine for every P1-P3 candidate and the equal-weight portfolio.

Data: Exness MT5 export (/workspace/apex-research/exness-data/parquet) when it covers the
symbol/timeframe, otherwise the HistData research set. Offline; no network, no orders.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd
from apexbt.engine import BacktestEngine

from apexlive.engine import ShadowDecisionLoop
from apexlive.feed import FeedBar
from apexlive.ledger import HashChainLedger
from apexlive.portfolio_runtime import build_portfolio_book
from apexlive.registry import (
    build_config_backtest_config,
    build_shadow_candidates_registry,
    load_profile_for_spec,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_shadow_candidates_parity import _bars  # noqa: E402

DATA = Path("/workspace/apex-research/gate3/data/parquet")
EXNESS = Path("/workspace/apex-research/exness-data/parquet")
START = pd.Timestamp("2025-01-01", tz="UTC")
WARMUP = {"H4": 400, "M15": 700}

CANDS: dict[str, tuple[str, str, str | None]] = {
    "P1_NZDJPY_SQZ_H4_STD": ("NZDJPY", "H4", "USDJPY"),
    "P1_XAUUSD_T09_H4_CENT": ("XAUUSD", "H4", None),
    "P2_BTCUSD_ROC_H4_CENT": ("BTCUSD", "H4", None),
    "P3_BTCUSD_VOLEXP_H4_CENT": ("BTCUSD", "H4", None),
    "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20": ("USDJPY", "M15", None),
    "P3_USDJPY_ORBASIA_M15_STD": ("USDJPY", "M15", None),
}


def load_series(symbol: str, tf: str) -> tuple[pd.DataFrame, str]:
    ex = EXNESS / symbol / f"{symbol}_{tf}.parquet"
    if ex.exists():
        df = pd.read_parquet(ex)
        src = "exness_mt5_export"
    elif symbol == "BTCUSD":
        df = pd.read_parquet(DATA / "binance" / "BTCUSD" / f"BTCUSD_{tf}.parquet")
        src = "binance"
    else:
        df = pd.read_parquet(DATA / "histdata" / symbol / f"{symbol}_{tf}.parquet")
        src = "histdata"
    df = df.copy()
    df["ts"] = pd.to_datetime(df["ts"], utc=True).astype("datetime64[ns, UTC]")
    if "volume" not in df:
        df["volume"] = df["n_m1"].astype(float) if "n_m1" in df else 0.0
    # Replay uses modelled profile spreads (spread column ignored) for both engines.
    df["spread"] = float("nan")
    idx = int(df["ts"].searchsorted(START))
    df = df.iloc[max(0, idx - WARMUP[tf]) :].reset_index(drop=True)
    return df[["ts", "open", "high", "low", "close", "volume", "spread"]], src


def compare(
    bt_eq: list[Any], live_eq: list[Any], bt_tr: list[Any], live_tr: list[Any]
) -> dict[str, Any]:
    eq_match = sum(
        1
        for a, b in zip(bt_eq, live_eq, strict=False)
        if a.ts == b.ts and math.isclose(a.equity_usd, b.equity_usd, abs_tol=1e-9)
    )
    tr_match = sum(
        1
        for a, b in zip(bt_tr, live_tr, strict=False)
        if a.entry_ts == b.entry_ts
        and a.exit_ts == b.exit_ts
        and a.side == b.side
        and math.isclose(a.net_pnl_usd, b.net_pnl_usd, abs_tol=1e-9)
    )
    return {
        "bars": len(bt_eq),
        "live_bars": len(live_eq),
        "equity_points_matched": eq_match,
        "equity_match_rate": round(eq_match / max(1, max(len(bt_eq), len(live_eq))), 6),
        "trades_backtest": len(bt_tr),
        "trades_live": len(live_tr),
        "trades_matched": tr_match,
        "trade_match_rate": round(tr_match / max(1, max(len(bt_tr), len(live_tr))), 6),
    }


def replay_candidate(cid: str, tmp: Path) -> dict[str, Any]:
    sym, tf, aux = CANDS[cid]
    spec = build_shadow_candidates_registry().get(cid)
    df, src = load_series(sym, tf)
    data = {sym: df}
    aux_df = None
    if aux:
        aux_df, _ = load_series(aux, tf)
        data[aux] = aux_df
    prof = load_profile_for_spec(spec)
    cfg = build_config_backtest_config(spec)
    bt = BacktestEngine(profile=prof, config=cfg).run(data, spec.builder(), run_id="bt")
    # The backtest timeline is the union of symbol timestamps; keep the traded symbol's bars
    # (conversion-only USDJPY bars add flat equity points the single-symbol live loop never sees).
    primary_ts = set(pd.DatetimeIndex(df["ts"]).to_pydatetime())
    bt_curve = [p for p in bt.equity_curve if pd.Timestamp(p.ts).to_pydatetime() in primary_ts]
    ledger = HashChainLedger(tmp / f"{cid}.jsonl")
    ledger.write_header(
        config_id=cid,
        strategy_name=spec.strategy_id,
        profile_id=spec.profile_id,
        symbol=sym,
        timeframe=tf,
        params=spec.params,
        initial_equity_usd=500.0,
        forecast_commit_sha="replay",
    )
    loop = ShadowDecisionLoop(profile=prof, config=cfg, strategy=spec.builder(), ledger=ledger)
    primary = _bars(df, sym, tf)
    warm_until = START.to_pydatetime()
    aux_map: dict[Any, FeedBar] = {}
    if aux_df is not None and aux:
        aux_map = {b.open_time: b for b in _bars(aux_df, aux, tf)}
    aux_times = sorted(aux_map)
    ai = 0
    decisions = 0
    for bar in primary:
        if bar.open_time < warm_until:
            while ai < len(aux_times) and aux_times[ai] <= bar.open_time:
                loop.ingest_context_bar(aux_map[aux_times[ai]])
                ai += 1
            loop.warmup_bar(bar)
            continue
        while ai < len(aux_times) and aux_times[ai] < bar.open_time:
            loop.ingest_context_bar(aux_map[aux_times[ai]])
            ai += 1
        sl = [bar]
        if bar.open_time in aux_map:
            sl.append(aux_map[bar.open_time])
            if ai < len(aux_times) and aux_times[ai] == bar.open_time:
                ai += 1
        loop.on_closed_bars(sl, record_to_ledger=True)
        decisions += 1
    live = loop.to_backtest_result()
    # Backtest reference: fresh strategy over the same bars, trading from the warmup start;
    # compare the post-2025 portion only where both traded (see note).
    bt_eq = [p for p in bt_curve if pd.Timestamp(p.ts) >= START]
    bt_tr = [t for t in bt.trades if pd.Timestamp(t.entry_ts) >= START]
    live_tr = [t for t in live.trades if pd.Timestamp(t.entry_ts) >= START]
    res = compare(bt_eq, live.equity_curve, bt_tr, live_tr)

    # Second reference: backtest that starts flat at 2025-01-01 on the same warmed history is
    # not directly expressible, so also run the backtest engine on bars from 2025 only with the
    # same warmup prefix but signals gated... Instead, run live loop from the warmup start
    # trading throughout, which must match the backtest exactly.
    loop2 = ShadowDecisionLoop(profile=prof, config=cfg, strategy=spec.builder())
    ai = 0
    for bar in primary:
        while ai < len(aux_times) and aux_times[ai] < bar.open_time:
            loop2.ingest_context_bar(aux_map[aux_times[ai]])
            ai += 1
        sl = [bar]
        if bar.open_time in aux_map:
            sl.append(aux_map[bar.open_time])
            if ai < len(aux_times) and aux_times[ai] == bar.open_time:
                ai += 1
        loop2.on_closed_bars(sl, record_to_ledger=False)
    full = loop2.to_backtest_result()
    full_cmp = compare(bt_curve, full.equity_curve, bt.trades, full.trades)
    res.update(
        {
            "config_id": cid,
            "data_source": src,
            "first_replay_bar": str(live.equity_curve[0].ts) if live.equity_curve else None,
            "last_bar": str(live.equity_curve[-1].ts) if live.equity_curve else None,
            "decisions_logged": decisions,
            "continuous_from_warmup_equity_match_rate": full_cmp["equity_match_rate"],
            "continuous_from_warmup_trade_match_rate": full_cmp["trade_match_rate"],
            "continuous_trades": len(bt.trades),
        }
    )
    return res


def replay_portfolio(tmp: Path) -> dict[str, Any]:
    series: dict[str, dict[Any, FeedBar]] = {}
    sources: dict[str, str] = {}
    for sym in ("BTCUSD", "XAUUSD", "NZDJPY", "USDJPY"):
        df, src = load_series(sym, "H4")
        sources[sym] = src
        series[sym] = {b.open_time: b for b in _bars(df, sym, "H4")}
    timeline = sorted(set().union(*[set(v) for v in series.values()]))
    books = []
    for i in range(2):
        led = HashChainLedger(tmp / f"PORTFOLIO_{i}.jsonl")
        led.write_header(
            config_id="PORTFOLIO_EQW_M6",
            strategy_name="M6_EQUAL_WEIGHT",
            profile_id="mixed",
            symbol="PORTFOLIO",
            timeframe="H4",
            params={},
            initial_equity_usd=500.0,
            forecast_commit_sha="replay",
        )
        books.append(build_portfolio_book(led))
    start = START.to_pydatetime()
    for ts in timeline:
        sl = [series[s][ts] for s in ("BTCUSD", "XAUUSD", "NZDJPY", "USDJPY") if ts in series[s]]
        if not any(b.symbol != "USDJPY" for b in sl):
            continue
        for bk in books:
            if ts < start:
                bk.warmup(sl)
            else:
                bk.on_bars(sl, record_to_ledger=True)
    a, b = books
    res = compare(
        a.equity_curve, b.equity_curve, [t for _, t in a.trades], [t for _, t in b.trades]
    )
    by_slot: dict[str, int] = {}
    for sid, _ in a.trades:
        by_slot[sid] = by_slot.get(sid, 0) + 1
    res.update(
        {
            "config_id": "PORTFOLIO_EQW_M6",
            "data_sources": sources,
            "comparison": "two independent live portfolio books (determinism)",
            "trades_by_slot": by_slot,
            "skipped_orders": len(a.skipped),
            "final_equity_usd": round(a.equity_curve[-1].equity_usd, 4),
            "first_replay_bar": str(a.equity_curve[0].ts),
            "last_bar": str(a.equity_curve[-1].ts),
        }
    )
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    tmp = Path(tempfile.mkdtemp())
    results = [replay_candidate(cid, tmp) for cid in CANDS]
    results.append(replay_portfolio(tmp))
    text = json.dumps(results, indent=2, default=str)
    print(text)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

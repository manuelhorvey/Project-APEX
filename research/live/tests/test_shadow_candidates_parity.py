"""Offline live/backtest parity tests for the pre-registered P1-P3 shadow candidates."""

from __future__ import annotations

import json
import math
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from apexbt.engine import BacktestEngine
from apexbt.types import BacktestResult

from apexlive import research_strategies as rs
from apexlive.engine import ShadowDecisionLoop
from apexlive.feed import FeedBar, get_timeframe_spec
from apexlive.ledger import HashChainLedger, verify_ledger
from apexlive.registry import (
    StrategySpec,
    build_config_backtest_config,
    build_shadow_candidates_registry,
    load_profile_for_spec,
)

FIX = Path(__file__).resolve().parent / "fixtures"
FORECAST = (
    Path(__file__).resolve().parents[1] / "forecasts" / "shadow_candidates_p1_p3_forecast.json"
)

CASES = {
    "P1_NZDJPY_SQZ_H4_STD": ("nzdjpy_h4_fixture.csv", "usdjpy_h4_fixture.csv"),
    "P1_XAUUSD_T09_H4_CENT": ("xauusd_h4_fixture.csv", None),
    "P2_BTCUSD_ROC_H4_CENT": ("btcusd_h4_fixture.csv", None),
    "P3_BTCUSD_VOLEXP_H4_CENT": ("btcusd_h4_fixture.csv", None),
    "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20": ("usdjpy_m15_fixture.csv", None),
    "P3_USDJPY_ORBASIA_M15_STD": ("usdjpy_m15_fixture.csv", None),
}


def _load(name: str) -> pd.DataFrame:
    df = pd.read_csv(FIX / name)
    df["ts"] = pd.to_datetime(df["ts"], utc=True).astype("datetime64[ns, UTC]")
    if "volume" not in df:
        df["volume"] = 0.0
    df["spread"] = float("nan")
    return df


def _bars(df: pd.DataFrame, symbol: str, tf: str) -> list[FeedBar]:
    step = timedelta(seconds=get_timeframe_spec(tf).duration_seconds)
    out: list[FeedBar] = []
    ts_list = [pd.Timestamp(t).to_pydatetime() for t in pd.DatetimeIndex(df["ts"])]
    cols = {c: df[c].to_numpy(dtype=float) for c in ("open", "high", "low", "close", "volume")}
    for i, t in enumerate(ts_list):
        out.append(
            FeedBar(
                symbol=symbol,
                timeframe=tf,
                open_time=t,
                close_time=t + step - timedelta(milliseconds=1),
                open=float(cols["open"][i]),
                high=float(cols["high"][i]),
                low=float(cols["low"][i]),
                close=float(cols["close"][i]),
                volume=float(cols["volume"][i]),
                spread=None,
                source="fixture",
            )
        )
    return out


def replay(
    spec: StrategySpec, df: pd.DataFrame, aux: pd.DataFrame | None, ledger_path: Path
) -> tuple[BacktestResult, BacktestResult]:
    profile = load_profile_for_spec(spec)
    cfg = build_config_backtest_config(spec)
    data = {spec.symbol: df}
    if aux is not None:
        for a in spec.aux_symbols:
            data[a] = aux
    bt = BacktestEngine(profile=profile, config=cfg).run(data, spec.builder(), run_id="bt")

    ledger = HashChainLedger(ledger_path)
    ledger.write_header(
        config_id=spec.config_id,
        strategy_name=spec.strategy_id,
        profile_id=spec.profile_id,
        symbol=spec.symbol,
        timeframe=spec.timeframe,
        params=spec.params,
        initial_equity_usd=500.0,
        forecast_commit_sha="fixture",
    )
    loop = ShadowDecisionLoop(profile=profile, config=cfg, strategy=spec.builder(), ledger=ledger)
    primary = _bars(df, spec.symbol, spec.timeframe)
    aux_by_t: dict[datetime, FeedBar] = {}
    if aux is not None and spec.aux_symbols:
        for b in _bars(aux, spec.aux_symbols[0], spec.timeframe):
            aux_by_t[b.open_time] = b
    aux_sorted = sorted(aux_by_t)
    ai = 0
    for bar in primary:
        # ingest aux bars strictly before this bar, then pass same-timestamp aux in the slice
        while ai < len(aux_sorted) and aux_sorted[ai] < bar.open_time:
            loop.ingest_context_bar(aux_by_t[aux_sorted[ai]])
            ai += 1
        sl = [bar]
        if bar.open_time in aux_by_t:
            sl.append(aux_by_t[bar.open_time])
            if ai < len(aux_sorted) and aux_sorted[ai] == bar.open_time:
                ai += 1
        loop.on_closed_bars(sl, record_to_ledger=True)
    return bt, loop.to_backtest_result(run_id="live")


def assert_parity(bt: BacktestResult, live: BacktestResult) -> None:
    assert len(bt.equity_curve) == len(live.equity_curve)
    for e1, e2 in zip(bt.equity_curve, live.equity_curve, strict=True):
        assert e1.ts == e2.ts
        assert math.isclose(e1.equity_usd, e2.equity_usd, abs_tol=1e-9)
        assert math.isclose(e1.balance_usd, e2.balance_usd, abs_tol=1e-9)
        assert e1.open_positions == e2.open_positions
        assert e1.halted == e2.halted
    assert len(bt.trades) == len(live.trades)
    for t1, t2 in zip(bt.trades, live.trades, strict=True):
        assert t1.side == t2.side
        assert t1.entry_ts == t2.entry_ts and t1.exit_ts == t2.exit_ts
        assert math.isclose(t1.lots, t2.lots, abs_tol=1e-9)
        assert math.isclose(t1.net_pnl_usd, t2.net_pnl_usd, abs_tol=1e-9)
        assert t1.exit_reason == t2.exit_reason
    assert len(bt.skipped) == len(live.skipped)
    for s1, s2 in zip(bt.skipped, live.skipped, strict=True):
        assert s1.reason == s2.reason and s1.ts == s2.ts


@pytest.mark.parametrize("config_id", sorted(CASES))
def test_candidate_live_parity(config_id: str, tmp_path: Path) -> None:
    spec = build_shadow_candidates_registry().get(config_id)
    main, aux_name = CASES[config_id]
    df = _load(main)
    aux = _load(aux_name) if aux_name else None
    ledger_path = tmp_path / f"{config_id}.jsonl"
    bt, live = replay(spec, df, aux, ledger_path)
    assert len(bt.trades) >= 1, f"{config_id} fixture produced no trades"
    assert_parity(bt, live)
    ver = verify_ledger(ledger_path)
    assert ver.valid


def test_registered_params_match_forecast() -> None:
    fc = json.loads(FORECAST.read_text())["configs"]
    reg = build_shadow_candidates_registry()
    for cid in CASES:
        spec = reg.get(cid)
        f = fc[cid]
        assert spec.symbol == f["symbol"]
        assert spec.timeframe == f["timeframe"]
        assert spec.profile_id == f["profile_id"]
        assert spec.strategy_id == f["strategy_id"]
        assert spec.params == f["params"], cid
        assert spec.forecast_commit_sha == "74e68a40f4222f19bae60e06b44c57ab2f75d4fa"


def test_research_code_unchanged_since_forecast() -> None:
    fc = json.loads(FORECAST.read_text())["configs"]
    for cid in CASES:
        for ref in fc[cid]["code"]:
            path = rs.REPO_ROOT / ref["path"]
            if not path.exists():
                pytest.skip("research sources not present")
            out = subprocess.run(
                ["git", "log", "-1", "--format=%H", "--", ref["path"]],
                cwd=rs.REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            if out.returncode != 0 or not out.stdout.strip():
                pytest.skip("git history unavailable")
            assert out.stdout.strip() == ref["git_sha"], ref["path"]

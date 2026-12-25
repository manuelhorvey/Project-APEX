"""Offline live/backtest parity tests using a committed BTC fixture (no network)."""

from __future__ import annotations

import math
from datetime import UTC, timedelta
from pathlib import Path

import pandas as pd
from apexbt.broker import load_profile
from apexbt.config import ResearchOverrides
from apexbt.engine import BacktestEngine

from apexlive.engine import ShadowDecisionLoop
from apexlive.feed import FeedBar, get_timeframe_spec
from apexlive.ledger import HashChainLedger, verify_ledger
from apexlive.registry import build_btc_cent_backtest_config, default_registry

REPO_ROOT = Path(__file__).resolve().parents[3]
PROFILE_PATH = REPO_ROOT / "research" / "brokers" / "profiles" / "exness-standard-cent.json"
FIXTURE_D1 = Path(__file__).resolve().parent / "fixtures" / "btc_d1_2025_fixture.csv"


def test_t09_d1_live_shadow_exact_parity_with_apexbt(tmp_path: Path) -> None:
    df = pd.read_csv(FIXTURE_D1)
    df["ts"] = pd.to_datetime(df["ts"], utc=True).astype("datetime64[ns, UTC]")
    df["spread"] = float("nan")

    reg = default_registry()
    spec = reg.get("T09_BTC_D1_CENT")
    profile = load_profile(PROFILE_PATH, overrides=ResearchOverrides(volume_step_fallback=0.01))
    bt_cfg = build_btc_cent_backtest_config("D1")

    bt_engine = BacktestEngine(profile=profile, config=bt_cfg)
    bt_res = bt_engine.run({"BTCUSD": df}, spec.builder(), run_id="bt_fixture")

    ledger_path = tmp_path / "decisions_d1.jsonl"
    ledger = HashChainLedger(ledger_path)
    ledger.write_header(
        config_id=spec.config_id,
        strategy_name=spec.strategy_id,
        profile_id=spec.profile_id,
        symbol=spec.symbol,
        timeframe=spec.timeframe,
        params=spec.params,
        initial_equity_usd=bt_cfg.risk.initial_equity_usd,
        forecast_commit_sha="test-fixture-sha",
    )

    shadow = ShadowDecisionLoop(
        profile=profile,
        config=bt_cfg,
        strategy=spec.builder(),
        ledger=ledger,
    )
    step = timedelta(seconds=get_timeframe_spec("D1").duration_seconds)
    ts_list = [t.to_pydatetime() for t in pd.DatetimeIndex(df["ts"]).tz_convert(UTC)]
    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    vols = df["volume"].to_numpy(dtype=float)

    for i, open_dt in enumerate(ts_list):
        bar = FeedBar(
            symbol="BTCUSD",
            timeframe="D1",
            open_time=open_dt,
            close_time=open_dt + step - timedelta(milliseconds=1),
            open=float(opens[i]),
            high=float(highs[i]),
            low=float(lows[i]),
            close=float(closes[i]),
            volume=float(vols[i]),
            spread=None,
            source="fixture",
        )
        shadow.on_closed_bar(bar, record_to_ledger=True)

    live_res = shadow.to_backtest_result(run_id="live_fixture")

    assert len(bt_res.trades) >= 3, "Fixture must exercise multiple trades"
    assert len(bt_res.equity_curve) == len(live_res.equity_curve)
    for e1, e2 in zip(bt_res.equity_curve, live_res.equity_curve, strict=True):
        assert e1.ts == e2.ts
        assert math.isclose(e1.balance_usd, e2.balance_usd, abs_tol=1e-9)
        assert math.isclose(e1.equity_usd, e2.equity_usd, abs_tol=1e-9)
        assert e1.open_positions == e2.open_positions
        assert e1.halted == e2.halted

    assert len(bt_res.trades) == len(live_res.trades)
    for t1, t2 in zip(bt_res.trades, live_res.trades, strict=True):
        assert t1.position_id == t2.position_id
        assert t1.side == t2.side
        assert math.isclose(t1.lots, t2.lots, abs_tol=1e-9)
        assert t1.entry_ts == t2.entry_ts
        assert t1.exit_ts == t2.exit_ts
        assert math.isclose(t1.entry_price, t2.entry_price, abs_tol=1e-9)
        assert math.isclose(t1.exit_price, t2.exit_price, abs_tol=1e-9)
        assert math.isclose(t1.net_pnl_usd, t2.net_pnl_usd, abs_tol=1e-9)
        assert math.isclose(t1.swap_usd, t2.swap_usd, abs_tol=1e-9)
        assert t1.exit_reason == t2.exit_reason
        assert t1.bars_held == t2.bars_held

    assert len(bt_res.skipped) == len(live_res.skipped)

    ver = verify_ledger(ledger_path)
    assert ver.valid
    assert ver.decision_count == len(df)

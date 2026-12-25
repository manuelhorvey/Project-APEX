"""Replay 2025-01-01 -> latest BTC history bar-by-bar and verify exact apexbt parity."""

from __future__ import annotations

import argparse
import math
from datetime import UTC, timedelta
from pathlib import Path

import pandas as pd
from apexbt.broker import load_profile
from apexbt.config import ResearchOverrides
from apexbt.engine import BacktestEngine
from apexbt.types import BacktestResult

from apexlive.engine import ShadowDecisionLoop
from apexlive.feed import FeedBar, get_timeframe_spec
from apexlive.registry import build_btc_cent_backtest_config, default_registry

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PROFILE = REPO_ROOT / "research" / "brokers" / "profiles" / "exness-standard-cent.json"
DEFAULT_BTC_DIR = Path("/workspace/apex-research/gate3/data/parquet/binance/BTCUSD")


def assert_exact_parity(bt: BacktestResult, live: BacktestResult, *, tol: float = 1e-9) -> None:
    """Assert exact bar-by-bar, trade-by-trade, and skip-by-skip parity."""
    assert len(bt.equity_curve) == len(live.equity_curve), (
        f"Equity length mismatch: bt={len(bt.equity_curve)} vs live={len(live.equity_curve)}"
    )
    for i, (e1, e2) in enumerate(zip(bt.equity_curve, live.equity_curve, strict=True)):
        assert e1.ts == e2.ts, f"Bar {i} ts mismatch: {e1.ts} != {e2.ts}"
        assert math.isclose(e1.balance_usd, e2.balance_usd, abs_tol=tol), (
            f"Bar {i} balance mismatch: {e1.balance_usd} != {e2.balance_usd}"
        )
        assert math.isclose(e1.equity_usd, e2.equity_usd, abs_tol=tol), (
            f"Bar {i} equity mismatch: {e1.equity_usd} != {e2.equity_usd}"
        )
        assert e1.open_positions == e2.open_positions, f"Bar {i} open_positions mismatch"
        assert e1.halted == e2.halted, f"Bar {i} halted mismatch"

    assert len(bt.trades) == len(live.trades), (
        f"Trade count mismatch: bt={len(bt.trades)} vs live={len(live.trades)}"
    )
    for i, (t1, t2) in enumerate(zip(bt.trades, live.trades, strict=True)):
        assert t1.position_id == t2.position_id, f"Trade {i} position_id mismatch"
        assert t1.side == t2.side, f"Trade {i} side mismatch"
        assert math.isclose(t1.lots, t2.lots, abs_tol=tol), f"Trade {i} lots mismatch"
        assert t1.entry_ts == t2.entry_ts, f"Trade {i} entry_ts mismatch"
        assert t1.exit_ts == t2.exit_ts, f"Trade {i} exit_ts mismatch"
        assert math.isclose(t1.entry_price, t2.entry_price, abs_tol=tol), (
            f"Trade {i} entry_price mismatch"
        )
        assert math.isclose(t1.exit_price, t2.exit_price, abs_tol=tol), (
            f"Trade {i} exit_price mismatch"
        )
        assert math.isclose(t1.net_pnl_usd, t2.net_pnl_usd, abs_tol=tol), (
            f"Trade {i} net_pnl_usd mismatch"
        )
        assert math.isclose(t1.swap_usd, t2.swap_usd, abs_tol=tol), f"Trade {i} swap_usd mismatch"
        assert t1.exit_reason == t2.exit_reason, f"Trade {i} exit_reason mismatch"
        assert t1.bars_held == t2.bars_held, f"Trade {i} bars_held mismatch"

    assert len(bt.skipped) == len(live.skipped), (
        f"Skipped count mismatch: bt={len(bt.skipped)} vs live={len(live.skipped)}"
    )
    for i, (s1, s2) in enumerate(zip(bt.skipped, live.skipped, strict=True)):
        assert s1.ts == s2.ts and s1.reason == s2.reason, f"Skipped {i} mismatch"


def run_replay(
    *,
    config_id: str,
    df: pd.DataFrame,
    profile_path: Path,
) -> tuple[BacktestResult, BacktestResult]:
    reg = default_registry()
    spec = reg.get(config_id)
    tf_spec = get_timeframe_spec(spec.timeframe)
    profile = load_profile(profile_path, overrides=ResearchOverrides(volume_step_fallback=0.01))
    bt_cfg = build_btc_cent_backtest_config(spec.timeframe)

    df_clean = df.copy()
    df_clean["ts"] = pd.to_datetime(df_clean["ts"], utc=True).astype("datetime64[ns, UTC]")
    if "spread" not in df_clean.columns:
        df_clean["spread"] = float("nan")

    bt_engine = BacktestEngine(profile=profile, config=bt_cfg)
    bt_res = bt_engine.run({"BTCUSD": df_clean}, spec.builder(), run_id=f"bt_{config_id}")

    shadow = ShadowDecisionLoop(
        profile=profile, config=bt_cfg, strategy=spec.builder(), ledger=None
    )
    step = timedelta(seconds=tf_spec.duration_seconds)
    ts_list = [t.to_pydatetime() for t in pd.DatetimeIndex(df_clean["ts"]).tz_convert(UTC)]
    opens = df_clean["open"].to_numpy(dtype=float)
    highs = df_clean["high"].to_numpy(dtype=float)
    lows = df_clean["low"].to_numpy(dtype=float)
    closes = df_clean["close"].to_numpy(dtype=float)
    vols = df_clean["volume"].to_numpy(dtype=float)
    spreads = df_clean["spread"].to_numpy(dtype=float)

    for i, open_dt in enumerate(ts_list):
        sp_val = float(spreads[i])
        bar = FeedBar(
            symbol="BTCUSD",
            timeframe=spec.timeframe,
            open_time=open_dt,
            close_time=open_dt + step - timedelta(milliseconds=1),
            open=float(opens[i]),
            high=float(highs[i]),
            low=float(lows[i]),
            close=float(closes[i]),
            volume=float(vols[i]),
            spread=sp_val if math.isfinite(sp_val) else None,
            source="replay",
        )
        shadow.on_closed_bar(bar, record_to_ledger=False)

    live_res = shadow.to_backtest_result(run_id=f"live_{config_id}")
    assert_exact_parity(bt_res, live_res)
    return bt_res, live_res


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify exact live/backtest parity on BTC history."
    )
    parser.add_argument("--btc-dir", type=Path, default=DEFAULT_BTC_DIR)
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    parser.add_argument("--start", type=str, default="2025-01-01T00:00:00Z")
    args = parser.parse_args()

    start_ts = pd.Timestamp(args.start)
    configs = [
        ("T09_BTC_D1_CENT", "BTCUSD_D1.parquet"),
        ("T09_BTC_H4_CENT", "BTCUSD_H4.parquet"),
        ("T09_BTC_H1_CENT", "BTCUSD_H1.parquet"),
    ]
    for config_id, fname in configs:
        pq = args.btc_dir / fname
        df = pd.read_parquet(pq)
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
        sub = df[df["ts"] >= start_ts].reset_index(drop=True)
        bt_res, live_res = run_replay(config_id=config_id, df=sub, profile_path=args.profile)
        print(
            f"[PASS] {config_id}: bars={len(sub)} "
            f"({sub['ts'].iloc[0].date()} -> {sub['ts'].iloc[-1].date()}) "
            f"trades={len(bt_res.trades)} skipped={len(bt_res.skipped)} "
            f"final_equity_usd={live_res.metrics['final_equity_usd']:.4f} "
            f"return_pct={live_res.metrics['total_return'] * 100.0:.2f}% "
            f"max_dd_pct={live_res.metrics['max_drawdown'] * 100.0:.2f}% (EXACT PARITY)"
        )


if __name__ == "__main__":
    main()

"""Offline unit tests for apexlive.monitor alarms and forecast-band comparisons."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from apexlive.ledger import HashChainLedger
from apexlive.monitor import evaluate_config_ledger, render_daily_summary_markdown

SAMPLE_FORECAST: dict[str, Any] = {
    "initial_equity_usd": 500.0,
    "configs": {
        "T09_BTC_D1_CENT": {
            "timeframe": "D1",
            "horizons": {
                "30d": {
                    "return_pct": {"p05": -1.5, "p50": 0.2, "p95": 3.0, "mean": 0.3, "std": 1.3},
                    "max_dd_pct": {"p05": 0.2, "p50": 0.7, "p95": 2.4, "mean": 0.9, "std": 0.7},
                    "trade_count": {"p05": 0.0, "p50": 1.0, "p95": 3.0, "mean": 1.0, "std": 0.9},
                    "win_rate_pct": {
                        "p05": 0.0,
                        "p50": 33.0,
                        "p95": 100.0,
                        "mean": 35.0,
                        "std": 40.0,
                    },
                }
            },
        }
    },
}


def test_monitor_detects_drawdown_breach_and_feed_staleness(tmp_path: Path) -> None:
    ledger_path = tmp_path / "T09_BTC_D1_CENT.jsonl"
    ledger = HashChainLedger(ledger_path)
    ledger.write_header(
        config_id="T09_BTC_D1_CENT",
        strategy_name="T09",
        profile_id="exness-standard-cent",
        symbol="BTCUSD",
        timeframe="D1",
        params={},
        initial_equity_usd=500.0,
        forecast_commit_sha="sha123",
    )
    t0 = datetime(2026, 12, 20, 0, 0, tzinfo=UTC)
    ledger.append_decision(
        {
            "bar_open_time_utc": t0.isoformat(),
            "bar_close_time_utc": (t0 + timedelta(days=1)).isoformat(),
            "equity_usd": 500.0,
            "rolling_5d_dd_pct": 0.0,
            "rolling_20d_dd_pct": 0.0,
            "open_positions_count": 0,
            "closed_trades": [],
        }
    )
    t1 = t0 + timedelta(days=1)
    ledger.append_decision(
        {
            "bar_open_time_utc": t1.isoformat(),
            "bar_close_time_utc": (t1 + timedelta(days=1)).isoformat(),
            "equity_usd": 480.0,
            "rolling_5d_dd_pct": 0.04,
            "rolling_20d_dd_pct": 0.04,
            "open_positions_count": 0,
            "closed_trades": [{"net_pnl_usd": -20.0}],
        }
    )

    rep = evaluate_config_ledger(
        ledger_path=ledger_path,
        forecast_data=SAMPLE_FORECAST,
        config_id="T09_BTC_D1_CENT",
        now_utc=t1 + timedelta(days=5),
    )
    codes = {a.code for a in rep.alarms}
    assert rep.ledger_valid
    assert "DRAWDOWN_BREACH" in codes
    assert "FEED_STALENESS" in codes
    assert rep.max_dd_pct == 4.0

    md = render_daily_summary_markdown(
        {
            "generated_at_utc": (t1 + timedelta(days=5)).isoformat(),
            "shadow_dir": str(tmp_path),
            "overall_status": "CRITICAL",
            "critical_alarms": 2,
            "warn_alarms": 0,
            "configs": [
                {
                    "config_id": rep.config_id,
                    "timeframe": rep.timeframe,
                    "ledger_valid": rep.ledger_valid,
                    "decision_count": rep.decision_count,
                    "elapsed_days": rep.elapsed_days,
                    "equity_usd": rep.equity_usd,
                    "return_pct": rep.return_pct,
                    "max_dd_pct": rep.max_dd_pct,
                    "rolling_5d_dd_pct": rep.rolling_5d_dd_pct,
                    "rolling_20d_dd_pct": rep.rolling_20d_dd_pct,
                    "trade_count": rep.trade_count,
                    "open_positions_count": rep.open_positions_count,
                    "horizon_used": rep.horizon_used,
                    "comparisons": [],
                    "alarms": [{"severity": a.severity, "code": a.code} for a in rep.alarms],
                }
            ],
        }
    )
    assert "T09_BTC_D1_CENT" in md
    assert "DRAWDOWN_BREACH" in md

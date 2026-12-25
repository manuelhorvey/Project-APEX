"""Pre-register 30/60/90-day T09 BTC Cent forecast bands from Gate 3 OOS history (2019-2024)."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from apexbt.broker import load_profile
from apexbt.config import ResearchOverrides
from apexbt.engine import BacktestEngine
from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Signal

from apexlive.registry import build_btc_cent_backtest_config, default_registry

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PROFILE = REPO_ROOT / "research" / "brokers" / "profiles" / "exness-standard-cent.json"
DEFAULT_BTC_DIR = Path("/workspace/apex-research/gate3/data/parquet/binance/BTCUSD")
DEFAULT_OUT_DIR = Path(__file__).resolve().parents[1] / "forecasts"

OOS_START_STR = "2019-08-17T00:00:00Z"
OOS_END_STR = "2024-12-31T23:59:59Z"


class _WarmupGated(Strategy):
    """Causal warmup wrapper that updates inner state before active_from_ts without emitting."""

    name = "WARMUP_GATED"

    def __init__(self, inner: Strategy, active_from_ts: datetime) -> None:
        self.inner = inner
        self.name = inner.name
        self.active_from_ts = active_from_ts

    def params(self) -> dict[str, Any]:
        return self.inner.params()

    def generate_signals(self, ts: datetime, history: dict[str, BarHistoryView]) -> list[Signal]:
        if ts < self.active_from_ts:
            _ = self.inner.generate_signals(ts, history)
            return []
        return self.inner.generate_signals(ts, history)


def _quantiles(arr: np.ndarray) -> dict[str, float]:
    if len(arr) == 0:
        return {"mean": 0.0, "std": 0.0, "p05": 0.0, "p25": 0.0, "p50": 0.0, "p75": 0.0, "p95": 0.0}
    return {
        "mean": round(float(np.mean(arr)), 4),
        "std": round(float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0, 4),
        "p05": round(float(np.percentile(arr, 5)), 4),
        "p25": round(float(np.percentile(arr, 25)), 4),
        "p50": round(float(np.percentile(arr, 50)), 4),
        "p75": round(float(np.percentile(arr, 75)), 4),
        "p95": round(float(np.percentile(arr, 95)), 4),
    }


def _block_bootstrap_horizon(
    *,
    daily_returns: np.ndarray,
    daily_trade_counts: np.ndarray,
    daily_win_counts: np.ndarray,
    horizon_days: int,
    block_len: int,
    n_boot: int,
    rng: np.random.Generator,
) -> dict[str, dict[str, float]]:
    n = len(daily_returns)
    if n < block_len:
        raise ValueError(f"Insufficient OOS days ({n}) for block length {block_len}")
    n_blocks = int(np.ceil(horizon_days / block_len))
    max_start = n - block_len

    ret_samples = np.empty(n_boot, dtype=np.float64)
    dd_samples = np.empty(n_boot, dtype=np.float64)
    trades_samples = np.empty(n_boot, dtype=np.float64)
    win_rate_samples: list[float] = []

    for i in range(n_boot):
        starts = rng.integers(0, max_start + 1, size=n_blocks)
        idx = np.concatenate([np.arange(s, s + block_len) for s in starts])[:horizon_days]

        r = daily_returns[idx]
        eq = np.cumprod(1.0 + r)
        ret_samples[i] = (eq[-1] - 1.0) * 100.0
        peaks = np.maximum.accumulate(np.concatenate(([1.0], eq)))
        dds = (peaks[1:] - eq) / peaks[1:]
        dd_samples[i] = float(np.max(dds)) * 100.0 if len(dds) > 0 else 0.0

        tc = float(np.sum(daily_trade_counts[idx]))
        wc = float(np.sum(daily_win_counts[idx]))
        trades_samples[i] = tc
        if tc > 0.0:
            win_rate_samples.append((wc / tc) * 100.0)

    return {
        "return_pct": _quantiles(ret_samples),
        "max_dd_pct": _quantiles(dd_samples),
        "trade_count": _quantiles(trades_samples),
        "win_rate_pct": _quantiles(np.asarray(win_rate_samples, dtype=np.float64)),
    }


def _render_markdown(payload: dict[str, Any]) -> str:
    bt = payload["bootstrap"]
    win = payload["oos_window"]
    lines: list[str] = [
        "# Pre-Registered Live Shadow Forecast Bands — T09 BTC Donchian Ensemble (Cent)",
        "",
        f"- **Generated (UTC):** `{payload['generated_at_utc']}`",
        (
            f"- **OOS calibration window:** `{win['start']}` to `{win['end']}` "
            "(pre-2025, holdout untouched)"
        ),
        (
            f"- **Method:** Moving block bootstrap (`block_len={bt['block_len_days']}d`, "
            f"`n_boot={bt['n_boot']}`, `seed={bt['seed']}`)"
        ),
        (
            f"- **Profile:** `{payload['profile_id']}`, "
            f"virtual equity `${payload['initial_equity_usd']:.2f}`"
        ),
        "",
        (
            "These bands are committed to Git **before** live shadow execution starts. "
            "The commit SHA of this file is recorded in every Engine 02 shadow ledger header "
            "so live results are judged strictly against pre-registered expectations."
        ),
        "",
    ]
    for cfg_id, cfg_data in payload["configs"].items():
        oos = cfg_data["oos_summary"]
        lines.extend(
            [
                f"## {cfg_id} ({cfg_data['timeframe']})",
                "",
                f"- **Params:** `{json.dumps(cfg_data['params'])}`",
                (
                    f"- **OOS baseline (2019–2024):** return `{oos['total_return_pct']:.2f}%`, "
                    f"max DD `{oos['max_dd_pct']:.2f}%`, Sharpe `{oos['sharpe']:.2f}`, "
                    f"trades `{oos['trades']}`, win rate `{oos['win_rate_pct']:.1f}%`"
                ),
                "",
                "| Horizon | Metric | p05 | p25 | p50 (Median) | p75 | p95 | Mean | Std |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for h_key in ("30d", "60d", "90d"):
            h_bands = cfg_data["horizons"][h_key]
            for metric_name, label in (
                ("return_pct", "Return (%)"),
                ("max_dd_pct", "Max DD (%)"),
                ("trade_count", "Trades"),
                ("win_rate_pct", "Win Rate (%)"),
            ):
                q = h_bands[metric_name]
                lines.append(
                    f"| {h_key} | {label} | {q['p05']:.2f} | {q['p25']:.2f} | "
                    f"{q['p50']:.2f} | {q['p75']:.2f} | {q['p95']:.2f} | "
                    f"{q['mean']:.2f} | {q['std']:.2f} |"
                )
        lines.append("")
    lines.extend(
        [
            "## Alarm Rules Derived from Pre-Registered Bands",
            "",
            (
                "- **Drawdown alarm (CRITICAL):** realized live max drawdown exceeds "
                "horizon `p95` (or 30d `p95` while `< 30` days elapsed)."
            ),
            (
                "- **Return degradation alarm (WARN):** realized live return falls below "
                "horizon `p05` after at least 30 days elapsed."
            ),
            (
                "- **Trade frequency anomaly (WARN):** realized trade count outside "
                "`[p05, p95]` after at least 30 days elapsed."
            ),
            (
                "- **Feed staleness alarm (CRITICAL):** no closed bar received within "
                "`2.5x` the timeframe bar duration."
            ),
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build pre-registered T09 BTC Cent forecast bands."
    )
    parser.add_argument("--btc-dir", type=Path, default=DEFAULT_BTC_DIR)
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--n-boot", type=int, default=10_000)
    parser.add_argument("--block-len", type=int, default=5)
    parser.add_argument("--seed", type=int, default=20261225)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    reg = default_registry()
    profile = load_profile(args.profile, overrides=ResearchOverrides(volume_step_fallback=0.01))
    oos_start = pd.Timestamp(OOS_START_STR)
    oos_end = pd.Timestamp(OOS_END_STR)
    rng = np.random.default_rng(args.seed)

    configs_map = [
        ("T09_BTC_D1_CENT", "BTCUSD_D1.parquet"),
        ("T09_BTC_H4_CENT", "BTCUSD_H4.parquet"),
        ("T09_BTC_H1_CENT", "BTCUSD_H1.parquet"),
    ]

    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "profile_id": profile.profile_id,
        "initial_equity_usd": 500.0,
        "oos_window": {"start": OOS_START_STR, "end": OOS_END_STR},
        "bootstrap": {
            "method": "moving_block_bootstrap",
            "block_len_days": args.block_len,
            "n_boot": args.n_boot,
            "seed": args.seed,
        },
        "configs": {},
    }

    for cfg_id, fname in configs_map:
        spec = reg.get(cfg_id)
        df = pd.read_parquet(args.btc_dir / fname)
        df["ts"] = pd.to_datetime(df["ts"], utc=True).astype("datetime64[ns, UTC]")
        if "spread" not in df.columns:
            df["spread"] = float("nan")
        df = df[df["ts"] <= oos_end].reset_index(drop=True)

        oos_idx = df.index[df["ts"] >= oos_start]
        first_oos_pos = int(oos_idx[0])
        slice_start = max(0, first_oos_pos - spec.warmup_bars)
        sub = df.iloc[slice_start:].reset_index(drop=True)

        bt_cfg = build_btc_cent_backtest_config(spec.timeframe)
        gated = _WarmupGated(spec.builder(), active_from_ts=oos_start.to_pydatetime())
        res = BacktestEngine(profile=profile, config=bt_cfg).run(
            {"BTCUSD": sub}, gated, run_id=f"oos_{cfg_id}"
        )

        eq_df = pd.DataFrame(
            {
                "ts": pd.DatetimeIndex([e.ts for e in res.equity_curve], tz="UTC"),
                "equity": [e.equity_usd for e in res.equity_curve],
            }
        )
        eq_oos = eq_df[eq_df["ts"] >= oos_start].set_index("ts")
        daily_eq = eq_oos["equity"].resample("1D").last().ffill()
        daily_ret = daily_eq.pct_change().fillna(0.0).to_numpy(dtype=np.float64)

        day_index = pd.DatetimeIndex(daily_eq.index).normalize()
        trade_counts = np.zeros(len(day_index), dtype=np.float64)
        win_counts = np.zeros(len(day_index), dtype=np.float64)
        day_pos = {d: i for i, d in enumerate(day_index)}
        for tr in res.trades:
            exit_day = pd.Timestamp(tr.exit_ts).tz_convert("UTC").normalize()
            pos = day_pos.get(exit_day)
            if pos is not None:
                trade_counts[pos] += 1.0
                if tr.net_pnl_usd > 0.0:
                    win_counts[pos] += 1.0

        horizons_out: dict[str, Any] = {}
        for h_days in (30, 60, 90):
            horizons_out[f"{h_days}d"] = _block_bootstrap_horizon(
                daily_returns=daily_ret,
                daily_trade_counts=trade_counts,
                daily_win_counts=win_counts,
                horizon_days=h_days,
                block_len=args.block_len,
                n_boot=args.n_boot,
                rng=rng,
            )

        payload["configs"][cfg_id] = {
            "symbol": spec.symbol,
            "timeframe": spec.timeframe,
            "params": spec.params,
            "oos_days": int(len(daily_ret)),
            "oos_summary": {
                "total_return_pct": round(float(res.metrics["total_return"]) * 100.0, 4),
                "max_dd_pct": round(float(res.metrics["max_drawdown"]) * 100.0, 4),
                "sharpe": round(float(res.metrics["sharpe"]), 4),
                "trades": int(res.metrics["trade_count"]),
                "win_rate_pct": round(float(res.metrics["win_rate"]) * 100.0, 4),
            },
            "horizons": horizons_out,
        }
        print(
            f"[FORECAST] {cfg_id}: OOS days={len(daily_ret)} trades={res.metrics['trade_count']} "
            f"30d_ret_p05..p95=[{horizons_out['30d']['return_pct']['p05']:.2f}%, "
            f"{horizons_out['30d']['return_pct']['p95']:.2f}%] "
            f"30d_dd_p95={horizons_out['30d']['max_dd_pct']['p95']:.2f}%"
        )

    json_path = args.out_dir / "T09_btc_cent_forecast.json"
    md_path = args.out_dir / "T09_btc_cent_forecast.md"
    json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(_render_markdown(payload) + "\n", encoding="utf-8")
    print(f"Wrote {json_path} and {md_path}")


if __name__ == "__main__":
    main()

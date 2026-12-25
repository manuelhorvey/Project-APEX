"""Live shadow monitor, forecast-band comparison, z-scores, and degradation alarms."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from apexlive.feed import CRYPTO_24_7_SYMBOLS, get_timeframe_spec
from apexlive.ledger import HashChainLedger, verify_ledger


@dataclass(frozen=True, slots=True)
class Alarm:
    """Degradation or operational alarm raised by the shadow monitor."""

    severity: Literal["WARN", "CRITICAL"]
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class MetricComparison:
    """Comparison of a realized shadow metric against its pre-registered forecast band."""

    metric: str
    actual: float
    p05: float
    p50: float
    p95: float
    mean: float
    std: float
    z_score: float | None
    status: str


@dataclass(frozen=True, slots=True)
class ConfigMonitorReport:
    """Monitor report for a single strategy config ledger."""

    config_id: str
    timeframe: str
    ledger_path: str
    ledger_valid: bool
    ledger_error: str | None
    forecast_commit_sha: str | None
    decision_count: int
    elapsed_days: float
    horizon_used: str
    latest_bar_open_utc: str | None
    latest_bar_age_seconds: float | None
    equity_usd: float
    return_pct: float
    max_dd_pct: float
    rolling_5d_dd_pct: float
    rolling_20d_dd_pct: float
    trade_count: int
    win_rate_pct: float | None
    open_positions_count: int
    comparisons: tuple[MetricComparison, ...]
    alarms: tuple[Alarm, ...]


def _fx_market_closed(
    last_close: datetime,
    now: datetime,
    *,
    symbol: str = "",
    feed_alive: bool | None = None,
) -> bool:
    """True only when an FX/metals feed is stale due to a weekend or Dec 25 / Jan 1 closure.

    Never returns True for 24/7 crypto symbols, and never masks a confirmed feed outage
    (``feed_alive is False``) as MARKET_CLOSED. On Dec 25 / Jan 1, requires ``last_close``
    to come from the immediately preceding pre-holiday session (< 2.5 days old).
    """
    if symbol.upper() in CRYPTO_24_7_SYMBOLS:
        return False
    if feed_alive is False:
        return False
    wd = now.weekday()
    if wd == 5 or (wd == 6 and now.hour < 23) or (wd == 4 and now.hour >= 22):
        # Weekend window; require the last bar to be from the preceding Thu/Fri session.
        return (now - last_close).total_seconds() < 3.2 * 86400 and last_close.weekday() in (
            3,
            4,
        )
    holiday_today = (now.month, now.day) in ((12, 25), (1, 1))
    holiday_last = (last_close.month, last_close.day) in ((12, 24), (12, 25), (12, 31), (1, 1))
    recent = (now - last_close).total_seconds() < 2.5 * 86400
    # Require a recent pre-holiday last bar AND holiday/immediate-reopen day
    return recent and holiday_last and (holiday_today or (now.month, now.day) in ((12, 26), (1, 2)))


def _select_horizon(elapsed_days: float) -> str:
    if elapsed_days < 45.0:
        return "30d"
    if elapsed_days < 75.0:
        return "60d"
    return "90d"


def _compare_metric(
    metric: str,
    actual: float,
    band: dict[str, float],
    *,
    require_min_days: bool,
    elapsed_days: float,
) -> MetricComparison:
    p05 = float(band["p05"])
    p50 = float(band["p50"])
    p95 = float(band["p95"])
    mean = float(band["mean"])
    std = float(band["std"])
    z = round((actual - mean) / std, 3) if std > 1e-12 else None

    if require_min_days and elapsed_days < 30.0:
        status = "EARLY_WINDOW"
    elif actual < p05:
        status = "BELOW_P05"
    elif actual > p95:
        status = "ABOVE_P95"
    else:
        status = "INSIDE"

    return MetricComparison(
        metric=metric,
        actual=round(actual, 4),
        p05=p05,
        p50=p50,
        p95=p95,
        mean=mean,
        std=std,
        z_score=z,
        status=status,
    )


def evaluate_config_ledger(
    *,
    ledger_path: Path,
    forecast_data: dict[str, Any],
    config_id: str,
    now_utc: datetime | None = None,
    feed_alive: bool | None = None,
) -> ConfigMonitorReport:
    """Evaluate a single hash-chained shadow ledger against its pre-registered forecast bands."""
    now = (now_utc or datetime.now(UTC)).astimezone(UTC)
    cfg_forecast = forecast_data["configs"][config_id]
    timeframe = str(cfg_forecast["timeframe"])
    tf_spec = get_timeframe_spec(timeframe)
    initial_equity = float(forecast_data.get("initial_equity_usd", 500.0))

    ver = verify_ledger(ledger_path)
    alarms: list[Alarm] = []
    if not ver.valid:
        alarms.append(
            Alarm(
                severity="CRITICAL",
                code="LEDGER_INVALID",
                message=f"Hash-chain verification failed: {ver.error}",
            )
        )
        return ConfigMonitorReport(
            config_id=config_id,
            timeframe=timeframe,
            ledger_path=str(ledger_path),
            ledger_valid=False,
            ledger_error=ver.error,
            forecast_commit_sha=ver.forecast_commit_sha,
            decision_count=ver.decision_count,
            elapsed_days=0.0,
            horizon_used="30d",
            latest_bar_open_utc=None,
            latest_bar_age_seconds=None,
            equity_usd=initial_equity,
            return_pct=0.0,
            max_dd_pct=0.0,
            rolling_5d_dd_pct=0.0,
            rolling_20d_dd_pct=0.0,
            trade_count=0,
            win_rate_pct=None,
            open_positions_count=0,
            comparisons=(),
            alarms=tuple(alarms),
        )

    records = HashChainLedger(ledger_path).read_records()
    decisions = [r for r in records if r.get("record_type") == "decision"]
    if not decisions:
        alarms.append(
            Alarm(
                severity="WARN",
                code="NO_DECISIONS_YET",
                message="Ledger has header only; no closed-bar decisions logged yet.",
            )
        )
        return ConfigMonitorReport(
            config_id=config_id,
            timeframe=timeframe,
            ledger_path=str(ledger_path),
            ledger_valid=True,
            ledger_error=None,
            forecast_commit_sha=ver.forecast_commit_sha,
            decision_count=0,
            elapsed_days=0.0,
            horizon_used="30d",
            latest_bar_open_utc=None,
            latest_bar_age_seconds=None,
            equity_usd=initial_equity,
            return_pct=0.0,
            max_dd_pct=0.0,
            rolling_5d_dd_pct=0.0,
            rolling_20d_dd_pct=0.0,
            trade_count=0,
            win_rate_pct=None,
            open_positions_count=0,
            comparisons=(),
            alarms=tuple(alarms),
        )

    first_bar = datetime.fromisoformat(str(decisions[0]["bar_open_time_utc"])).astimezone(UTC)
    last_bar = datetime.fromisoformat(str(decisions[-1]["bar_open_time_utc"])).astimezone(UTC)
    last_close = datetime.fromisoformat(str(decisions[-1]["bar_close_time_utc"])).astimezone(UTC)
    elapsed_days = max(0.0, (last_close - first_bar).total_seconds() / 86400.0)
    age_s = max(0.0, (now - last_close).total_seconds())

    peak_eq = initial_equity
    max_dd_pct = 0.0
    trade_count = 0
    wins = 0
    for d in decisions:
        eq = float(d["equity_usd"])
        if eq > peak_eq:
            peak_eq = eq
        if peak_eq > 0.0:
            dd = ((peak_eq - eq) / peak_eq) * 100.0
            if dd > max_dd_pct:
                max_dd_pct = dd
        for tr in d.get("closed_trades", []):
            trade_count += 1
            if float(tr.get("net_pnl_usd", 0.0)) > 0.0:
                wins += 1

    latest = decisions[-1]
    latest_eq = float(latest["equity_usd"])
    ret_pct = ((latest_eq / initial_equity) - 1.0) * 100.0 if initial_equity > 0.0 else 0.0
    win_rate_pct = (wins / trade_count) * 100.0 if trade_count > 0 else None

    horizon = _select_horizon(elapsed_days)
    h_bands = cfg_forecast["horizons"][horizon]

    comparisons = [
        _compare_metric(
            "return_pct",
            ret_pct,
            h_bands["return_pct"],
            require_min_days=True,
            elapsed_days=elapsed_days,
        ),
        _compare_metric(
            "max_dd_pct",
            max_dd_pct,
            h_bands["max_dd_pct"],
            require_min_days=False,
            elapsed_days=elapsed_days,
        ),
        _compare_metric(
            "trade_count",
            float(trade_count),
            h_bands["trade_count"],
            require_min_days=True,
            elapsed_days=elapsed_days,
        ),
    ]
    if win_rate_pct is not None:
        comparisons.append(
            _compare_metric(
                "win_rate_pct",
                win_rate_pct,
                h_bands["win_rate_pct"],
                require_min_days=True,
                elapsed_days=elapsed_days,
            )
        )

    header_sym = str(records[0].get("symbol", "")).upper() if records else ""
    stale_threshold_s = 2.5 * tf_spec.duration_seconds
    if age_s > stale_threshold_s and _fx_market_closed(
        last_close, now, symbol=header_sym, feed_alive=feed_alive
    ):
        alarms.append(
            Alarm(
                severity="WARN",
                code="MARKET_CLOSED",
                message=(
                    f"Latest closed {timeframe} bar is {age_s / 3600.0:.2f}h old, but the "
                    "FX/metals market is in its weekend/holiday closure; not a feed failure."
                ),
            )
        )
    elif age_s > stale_threshold_s:
        alarms.append(
            Alarm(
                severity="CRITICAL",
                code="FEED_STALENESS",
                message=(
                    f"Latest closed {timeframe} bar is {age_s / 3600.0:.2f}h old "
                    f"(threshold {stale_threshold_s / 3600.0:.2f}h)."
                ),
            )
        )

    dd_p95 = float(h_bands["max_dd_pct"]["p95"])
    if max_dd_pct > dd_p95:
        alarms.append(
            Alarm(
                severity="CRITICAL",
                code="DRAWDOWN_BREACH",
                message=f"Realized max DD {max_dd_pct:.2f}% exceeds {horizon} p95 ({dd_p95:.2f}%).",
            )
        )

    if elapsed_days >= 30.0:
        ret_p05 = float(h_bands["return_pct"]["p05"])
        if ret_pct < ret_p05:
            alarms.append(
                Alarm(
                    severity="WARN",
                    code="RETURN_DEGRADATION",
                    message=(
                        f"Realized return {ret_pct:.2f}% is below {horizon} p05 ({ret_p05:.2f}%)."
                    ),
                )
            )
        tc_p05 = float(h_bands["trade_count"]["p05"])
        tc_p95 = float(h_bands["trade_count"]["p95"])
        if trade_count < tc_p05 or trade_count > tc_p95:
            alarms.append(
                Alarm(
                    severity="WARN",
                    code="TRADE_FREQ_ANOMALY",
                    message=(
                        f"Realized trades ({trade_count}) outside {horizon} "
                        f"[{tc_p05:.1f}, {tc_p95:.1f}]."
                    ),
                )
            )

    return ConfigMonitorReport(
        config_id=config_id,
        timeframe=timeframe,
        ledger_path=str(ledger_path),
        ledger_valid=True,
        ledger_error=None,
        forecast_commit_sha=ver.forecast_commit_sha,
        decision_count=ver.decision_count,
        elapsed_days=round(elapsed_days, 3),
        horizon_used=horizon,
        latest_bar_open_utc=last_bar.isoformat(),
        latest_bar_age_seconds=round(age_s, 1),
        equity_usd=round(latest_eq, 4),
        return_pct=round(ret_pct, 4),
        max_dd_pct=round(max_dd_pct, 4),
        rolling_5d_dd_pct=round(float(latest.get("rolling_5d_dd_pct", 0.0)) * 100.0, 4),
        rolling_20d_dd_pct=round(float(latest.get("rolling_20d_dd_pct", 0.0)) * 100.0, 4),
        trade_count=trade_count,
        win_rate_pct=round(win_rate_pct, 2) if win_rate_pct is not None else None,
        open_positions_count=int(latest.get("open_positions_count", 0)),
        comparisons=tuple(comparisons),
        alarms=tuple(alarms),
    )


def evaluate_shadow_dir(
    *,
    shadow_dir: Path,
    forecast_path: Path,
    config_ids: list[str] | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Evaluate all configured shadow ledgers and return a serializable summary dictionary."""
    now = (now_utc or datetime.now(UTC)).astimezone(UTC)
    forecast_data: dict[str, Any] = json.loads(forecast_path.read_text(encoding="utf-8"))
    ids = config_ids or sorted(forecast_data["configs"].keys())

    reports: list[dict[str, Any]] = []
    critical_count = 0
    warn_count = 0
    for cid in ids:
        ledger_path = shadow_dir / "ledgers" / f"{cid}.jsonl"
        rep = evaluate_config_ledger(
            ledger_path=ledger_path,
            forecast_data=forecast_data,
            config_id=cid,
            now_utc=now,
        )
        for al in rep.alarms:
            if al.severity == "CRITICAL":
                critical_count += 1
            else:
                warn_count += 1
        reports.append(asdict(rep))

    overall_status = "CRITICAL" if critical_count > 0 else ("WARN" if warn_count > 0 else "OK")
    return {
        "generated_at_utc": now.isoformat(),
        "shadow_dir": str(shadow_dir),
        "forecast_path": str(forecast_path),
        "overall_status": overall_status,
        "critical_alarms": critical_count,
        "warn_alarms": warn_count,
        "next_review_utc": (now + timedelta(days=1)).isoformat(),
        "configs": reports,
    }


def render_daily_summary_markdown(summary: dict[str, Any]) -> str:
    """Render a concise Markdown daily summary report from evaluate_shadow_dir output."""
    lines: list[str] = [
        "# Project APEX Engine 02 — Live Shadow Daily Summary",
        "",
        f"- **Generated (UTC):** `{summary['generated_at_utc']}`",
        (
            f"- **Overall Status:** **{summary['overall_status']}** "
            f"(critical={summary['critical_alarms']}, warn={summary['warn_alarms']})"
        ),
        f"- **Shadow Dir:** `{summary['shadow_dir']}`",
        "",
        (
            "| Config | TF | Chain | Decisions | Elapsed (d) | Equity ($) | Return (%) | "
            "Max DD (%) | 5d DD (%) | 20d DD (%) | Trades | Open Pos | Alarms |"
        ),
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for c in summary["configs"]:
        chain = "OK" if c["ledger_valid"] else "INVALID"
        alarm_str = (
            ", ".join(f"{a['severity']}:{a['code']}" for a in c["alarms"])
            if c["alarms"]
            else "none"
        )
        lines.append(
            f"| {c['config_id']} | {c['timeframe']} | {chain} | {c['decision_count']} | "
            f"{c['elapsed_days']:.2f} | {c['equity_usd']:.2f} | {c['return_pct']:+.2f} | "
            f"{c['max_dd_pct']:.2f} | {c['rolling_5d_dd_pct']:.2f} | "
            f"{c['rolling_20d_dd_pct']:.2f} | {c['trade_count']} | "
            f"{c['open_positions_count']} | {alarm_str} |"
        )
    lines.append("")
    for c in summary["configs"]:
        if c["comparisons"]:
            lines.append(f"## {c['config_id']} vs Pre-Registered {c['horizon_used']} Band")
            lines.append("")
            lines.append("| Metric | Actual | p05 | p50 | p95 | z-score | Status |")
            lines.append("|---|---:|---:|---:|---:|---:|---|")
            for cmp_item in c["comparisons"]:
                z_str = f"{cmp_item['z_score']:+.2f}" if cmp_item["z_score"] is not None else "n/a"
                lines.append(
                    f"| {cmp_item['metric']} | {cmp_item['actual']:.2f} | "
                    f"{cmp_item['p05']:.2f} | {cmp_item['p50']:.2f} | "
                    f"{cmp_item['p95']:.2f} | {z_str} | {cmp_item['status']} |"
                )
            lines.append("")
    return "\n".join(lines)

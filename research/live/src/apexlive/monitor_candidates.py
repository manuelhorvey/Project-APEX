"""Monitor extension: compare every shadow config and the portfolio with its own forecast.

Applies the pre-registered alarm/disable rules from
``forecasts/shadow_candidates_p1_p3_forecast.md`` and records a recommended action per alarm.
The monitor never places orders; "disable" means the shadow candidate is flagged for review.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from apexlive.ledger import HashChainLedger, verify_ledger
from apexlive.monitor import evaluate_config_ledger

FORECAST_DIR = Path(__file__).resolve().parents[2] / "forecasts"
T09_FILE = FORECAST_DIR / "T09_btc_cent_forecast.json"
CAND_FILE = FORECAST_DIR / "shadow_candidates_p1_p3_forecast.json"

ACTIONS = {
    "DRAWDOWN_BREACH": "Disable new entries for this candidate/portfolio pending review.",
    "RETURN_DEGRADATION": (
        "Flag. If still below p05 at the next horizon check (60d/90d), disable pending review."
    ),
    "TRADE_FREQ_ANOMALY": (
        "Flag and check the live implementation matches the registered code/params; disable if "
        "the mismatch is caused by an implementation or feed difference."
    ),
    "WIN_RATE_ANOMALY": "Record only; not a disable trigger on its own.",
    "ROLLING_DD_BREAKER": "Halt new entries until the rolling drawdown recovers.",
    "OWNER_DAILY_LIMIT": "Halt new entries for the rest of the trading day (owner limit).",
    "FEED_STALENESS": "Suspend decisions for the affected feed until it recovers.",
    "LEDGER_INVALID": "Stop the shadow run for that ledger and investigate.",
}

BREAKER_CONFIGS = {
    "PORTFOLIO_EQW_M6": ((5, 0.04), (20, 0.06)),
    "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20": ((20, 0.06),),
}


def _forecast_for(config_id: str) -> tuple[dict[str, Any], Path]:
    cand: dict[str, Any] = json.loads(CAND_FILE.read_text(encoding="utf-8"))
    if config_id in cand["configs"]:
        return cand, CAND_FILE
    t09: dict[str, Any] = json.loads(T09_FILE.read_text(encoding="utf-8"))
    return t09, T09_FILE


def _extra_rules(ledger_path: Path, config_id: str, rep: dict[str, Any]) -> list[dict[str, str]]:
    alarms: list[dict[str, str]] = []
    if not ledger_path.exists() or not verify_ledger(ledger_path).valid:
        return alarms
    records = HashChainLedger(ledger_path).read_records()
    decisions = [r for r in records if r.get("record_type") == "decision"]
    if not decisions:
        return alarms
    last = decisions[-1]
    windows = BREAKER_CONFIGS.get(config_id)
    if windows:
        for days, lim in windows:
            dd = float(last.get(f"rolling_{days}d_dd_pct", 0.0))
            if dd >= lim:
                alarms.append(
                    {
                        "severity": "RISK",
                        "code": "ROLLING_DD_BREAKER",
                        "message": f"Rolling {days}d drawdown {dd:.2%} >= {lim:.0%}.",
                    }
                )
    if float(last.get("daily_dd_pct", 0.0)) >= 0.025:
        alarms.append(
            {
                "severity": "RISK",
                "code": "OWNER_DAILY_LIMIT",
                "message": f"Daily drawdown {float(last['daily_dd_pct']):.2%} >= 2.5%.",
            }
        )
    # Win-rate anomaly (INFO) after >= 30 days and >= 10 closed trades.
    if rep.get("elapsed_days", 0.0) >= 30.0 and rep.get("trade_count", 0) >= 10:
        fc, _ = _forecast_for(config_id)
        band = fc["configs"][config_id]["horizons"][rep["horizon_used"]].get("win_rate_pct")
        wr = rep.get("win_rate_pct")
        if band and wr is not None and (wr < band["p05"] or wr > band["p95"]):
            alarms.append(
                {
                    "severity": "INFO",
                    "code": "WIN_RATE_ANOMALY",
                    "message": (
                        f"Win rate {wr:.1f}% outside {rep['horizon_used']} "
                        f"[{band['p05']:.1f}, {band['p95']:.1f}]."
                    ),
                }
            )
    # Return degradation persistence across horizon checks.
    codes = {a["code"] for a in rep.get("alarms", [])}
    if "RETURN_DEGRADATION" in codes and rep.get("horizon_used") in ("60d", "90d"):
        alarms.append(
            {
                "severity": "CRITICAL",
                "code": "RETURN_DEGRADATION_PERSISTENT",
                "message": (
                    "Return still below p05 at the "
                    f"{rep['horizon_used']} check: disable pending review."
                ),
            }
        )
    return alarms


def _load_heartbeat_feed_health(shadow_dir: Path, now: datetime) -> dict[str, bool]:
    hb_path = shadow_dir / "heartbeat.json"
    if not hb_path.exists():
        return {}
    try:
        hb = json.loads(hb_path.read_text(encoding="utf-8"))
        ts_raw = hb.get("timestamp_utc")
        if ts_raw:
            age = (now - datetime.fromisoformat(str(ts_raw)).astimezone(UTC)).total_seconds()
            if age > 600.0:
                return {}
        fh = hb.get("feed_health") or {}
        return {str(k): bool(v.get("ok", True)) for k, v in fh.items() if isinstance(v, dict)}
    except Exception:
        return {}


def evaluate_all(
    shadow_dir: Path,
    config_ids: list[str] | None = None,
    now_utc: datetime | None = None,
    feed_health: dict[str, bool] | None = None,
) -> dict[str, Any]:
    now = (now_utc or datetime.now(UTC)).astimezone(UTC)
    resolved_health = (
        feed_health if feed_health is not None else _load_heartbeat_feed_health(shadow_dir, now)
    )
    ledgers = sorted((shadow_dir / "ledgers").glob("*.jsonl"))
    ids = config_ids or [p.stem for p in ledgers if p.stem != "CHALLENGERS_M3_M4"]
    reports: list[dict[str, Any]] = []
    crit = warn = 0
    for cid in ids:
        path = shadow_dir / "ledgers" / f"{cid}.jsonl"
        fc, fc_path = _forecast_for(cid)
        if cid not in fc["configs"]:
            continue
        header_pre = HashChainLedger(path).read_records()[0] if path.exists() else {}
        feed_src = str((header_pre.get("extra") or {}).get("feed_source", ""))
        feed_key = "mt5" if "mt5" in feed_src.lower() else "binance"
        feed_alive = resolved_health.get(feed_key)
        rep = asdict(
            evaluate_config_ledger(
                ledger_path=path,
                forecast_data=fc,
                config_id=cid,
                now_utc=now,
                feed_alive=feed_alive,
            )
        )
        rep["forecast_file"] = fc_path.name
        header = HashChainLedger(path).read_records()[0] if path.exists() else {}
        rep["ledger_forecast_commit_sha"] = header.get("forecast_commit_sha")
        rep["price_source"] = (header.get("extra") or {}).get(
            "price_source", (header.get("extra") or {}).get("feed_source")
        )
        extra = _extra_rules(path, cid, rep)
        alarms = [dict(a) for a in rep["alarms"]] + extra
        for a in alarms:
            a["action"] = ACTIONS.get(a["code"], "")
            if a["code"] == "RETURN_DEGRADATION_PERSISTENT":
                a["action"] = "Disable the candidate pending review."
            if a["severity"] == "CRITICAL":
                crit += 1
            elif a["severity"] in ("WARN", "RISK"):
                warn += 1
        rep["alarms"] = alarms
        disable = any(
            a["code"] in ("DRAWDOWN_BREACH", "RETURN_DEGRADATION_PERSISTENT", "LEDGER_INVALID")
            for a in alarms
        )
        rep["recommended_state"] = "DISABLE_NEW_ENTRIES_PENDING_REVIEW" if disable else "ACTIVE"
        reports.append(rep)
    challenger = shadow_dir / "ledgers" / "CHALLENGERS_M3_M4.jsonl"
    challenger_log: list[dict[str, Any]] = []
    if challenger.exists():
        for rec in HashChainLedger(challenger).read_records():
            if rec.get("record_type") == "decision":
                challenger_log.append(
                    {
                        "decision_date": rec.get("decision_date"),
                        "choices": {m: c.get("chosen_per_inst") for m, c in rec["choices"].items()},
                    }
                )
    return {
        "generated_at_utc": now.isoformat(),
        "shadow_dir": str(shadow_dir),
        "overall_status": "CRITICAL" if crit else ("WARN" if warn else "OK"),
        "critical_alarms": crit,
        "warn_alarms": warn,
        "configs": reports,
        "challengers_logging_only": challenger_log,
    }


def render_markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# Project APEX Engine 02 — Live Shadow Monitor (all configs)",
        "",
        f"- **Generated (UTC):** `{summary['generated_at_utc']}`",
        f"- **Overall Status:** **{summary['overall_status']}** "
        f"(critical={summary['critical_alarms']}, warn={summary['warn_alarms']})",
        "",
        "| Config | Forecast | Chain | Decisions | Elapsed (d) | Horizon | Equity ($) | "
        "Return (%) | Max DD (%) | Trades | State | Alarms |",
        "|---|---|---|---:|---:|---|---:|---:|---:|---:|---|---|",
    ]
    for c in summary["configs"]:
        al = ", ".join(f"{a['severity']}:{a['code']}" for a in c["alarms"]) or "none"
        lines.append(
            f"| {c['config_id']} | {c['forecast_file']} | "
            f"{'OK' if c['ledger_valid'] else 'INVALID'} | {c['decision_count']} | "
            f"{c['elapsed_days']:.2f} | {c['horizon_used']} | {c['equity_usd']:.2f} | "
            f"{c['return_pct']:+.2f} | {c['max_dd_pct']:.2f} | {c['trade_count']} | "
            f"{c['recommended_state']} | {al} |"
        )
    if summary["challengers_logging_only"]:
        lines += ["", "## Challengers (logging only, zero capital authority)", ""]
        for ch in summary["challengers_logging_only"]:
            lines.append(f"- {ch['decision_date']}: {json.dumps(ch['choices'])}")
    lines.append("")
    return "\n".join(lines)

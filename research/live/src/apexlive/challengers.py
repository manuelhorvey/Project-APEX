"""Zero-authority challenger allocators (Gate 3C M3 BMA skeptical, M4 Thompson bandit).

They log what they WOULD choose for the equal-weight portfolio slots at each quarterly
decision, using the research implementation ``select_weights`` from
research/gate3c/selection/stage2_selection_engine.py unchanged. They never influence the
portfolio book: capital authority stays with equal weight (M6).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from apexlive.ledger import HashChainLedger
from apexlive.research_strategies import REPO_ROOT, load_module

HISTORY_PATH = Path(__file__).resolve().parents[2] / "challengers" / "portfolio_slot_history.json"
STAGE2_PATH = REPO_ROOT / "research" / "gate3c" / "selection" / "stage2_selection_engine.py"

SLOT_INSTRUMENT = {
    "BTC_T09_H4_STOP3": "BTCUSD",
    "XAU_T09_H4": "XAUUSD",
    "NZDJPY_SQZ_H4": "NZDJPY",
    "BTC_ROC_EXITS_H4": "BTCUSD",
}
# Standalone shadow ledger whose daily equity extends each slot's history.
SLOT_LEDGER = {
    "BTC_T09_H4_STOP3": "T09_BTC_H4_CENT",
    "XAU_T09_H4": "P1_XAUUSD_T09_H4_CENT",
    "NZDJPY_SQZ_H4": "P1_NZDJPY_SQZ_H4_STD",
    "BTC_ROC_EXITS_H4": "P2_BTCUSD_ROC_H4_CENT",
}
METHODS = ("M3_BMA_SKEPTICAL", "M4_BANDIT_THOMPSON")


def _ledger_daily_returns(path: Path) -> pd.Series:
    if not path.exists():
        return pd.Series(dtype=float)
    rows: list[tuple[str, float]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("record_type") != "decision":
            continue
        day = str(rec["bar_close_time_utc"])[:10]
        rows.append((day, float(rec["equity_usd"])))
    if not rows:
        return pd.Series(dtype=float)
    s = pd.Series([v for _, v in rows], index=[d for d, _ in rows])
    daily = s.groupby(level=0).last()
    return daily.pct_change().dropna()


def build_return_frame(shadow_dir: Path, history_path: Path = HISTORY_PATH) -> pd.DataFrame:
    hist = json.loads(history_path.read_text(encoding="utf-8"))
    cols: dict[str, pd.Series] = {}
    for slot, h in hist["slots"].items():
        base = pd.Series(h["daily_returns"], index=h["daily_dates"], dtype=float)
        live = _ledger_daily_returns(shadow_dir / "ledgers" / f"{SLOT_LEDGER[slot]}.jsonl")
        if len(live) and len(base):
            live = live[live.index > base.index[-1]]
        cols[slot] = pd.concat([base, live])
    return pd.DataFrame(cols).sort_index()


def regime_map(history_path: Path = HISTORY_PATH) -> dict[str, dict[str, str]]:
    hist = json.loads(history_path.read_text(encoding="utf-8"))
    return {
        inst: dict(zip(v["dates"], v["regimes_causal"], strict=True))
        for inst, v in hist["regimes"].items()
    }


def quarter_key(day: str) -> tuple[int, int]:
    return int(day[:4]), (int(day[5:7]) - 1) // 3 + 1


class ChallengerLogger:
    """Logs quarterly M3/M4 choices; zero capital authority."""

    def __init__(self, shadow_dir: Path, *, code_commit_sha: str | None = None) -> None:
        self.shadow_dir = Path(shadow_dir)
        self.path = self.shadow_dir / "ledgers" / "CHALLENGERS_M3_M4.jsonl"
        self.ledger = HashChainLedger(self.path)
        self.ledger.write_header(
            config_id="CHALLENGERS_M3_M4",
            strategy_name="M3_BMA_SKEPTICAL+M4_BANDIT_THOMPSON",
            profile_id="mixed",
            symbol="PORTFOLIO",
            timeframe="H4",
            params={"methods": list(METHODS), "slots": list(SLOT_INSTRUMENT)},
            initial_equity_usd=0.0,
            forecast_commit_sha="74e68a40f4222f19bae60e06b44c57ab2f75d4fa",
            code_commit_sha=code_commit_sha,
            extra={
                "capital_authority": "none (logging only)",
                "forecast_id": "PORTFOLIO_EQW_M6",
                "decision_rule": "first evaluation in each calendar quarter",
            },
        )

    def _logged_quarters(self) -> set[tuple[int, int]]:
        out: set[tuple[int, int]] = set()
        for rec in self.ledger.read_records():
            if rec.get("record_type") == "decision":
                q = rec["quarter"]
                out.add((int(q[0]), int(q[1])))
        return out

    def _prev_choice(self, method: str) -> dict[str, str]:
        prev: dict[str, str] = {i: "NO_TRADE" for i in set(SLOT_INSTRUMENT.values())}
        for rec in self.ledger.read_records():
            if rec.get("record_type") == "decision" and method in rec.get("choices", {}):
                prev.update(rec["choices"][method]["chosen_per_inst"])
        return prev

    def maybe_log(self, now: datetime | None = None) -> dict[str, Any] | None:
        now = (now or datetime.now(UTC)).astimezone(UTC)
        day = now.strftime("%Y-%m-%d")
        q = quarter_key(day)
        if q in self._logged_quarters():
            return None
        s2 = load_module("apexlive_g3c_stage2", STAGE2_PATH)
        ret_df = build_return_frame(self.shadow_dir)
        regimes = regime_map()
        instruments = sorted(set(SLOT_INSTRUMENT.values()))
        inst_to_cands: dict[str, list[str]] = {i: [] for i in instruments}
        for slot, inst in SLOT_INSTRUMENT.items():
            inst_to_cands[inst].append(slot)
        for inst in instruments:
            inst_to_cands[inst].sort()
        choices: dict[str, Any] = {}
        for method in METHODS:
            w, sr, chosen = s2.select_weights(
                method=method,
                decision_date=day,
                instruments=instruments,
                inst_to_cands=inst_to_cands,
                ret_df=ret_df,
                regime_map=regimes,
                prev_choice=self._prev_choice(method),
                hysteresis=0.15,
                seed=42,
            )
            choices[method] = {
                "weights": {k: round(float(v), 6) for k, v in w.items()},
                "expected_sharpe": {k: round(float(v), 6) for k, v in sr.items()},
                "chosen_per_inst": dict(chosen),
            }
        last_hist = {c: str(ret_df[c].dropna().index[-1]) for c in ret_df.columns}
        return self.ledger.append_decision(
            {
                "written_at_utc": now.isoformat(),
                "decision_date": day,
                "quarter": list(q),
                "bar_open_time_utc": now.isoformat(),
                "bar_close_time_utc": now.isoformat(),
                "capital_authority": "none",
                "history_last_date": last_hist,
                "choices": choices,
                "closed_trades": [],
                "equity_usd": 0.0,
            }
        )

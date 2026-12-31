"""Read-only live paper-tracking daemon for APEX scalping leaders.

Connects strictly to the read-only MT5 RPyC data bridge (127.0.0.1:18812).
Never imports any write bridge or order-execution module and refuses any
non-whitelisted RPC method or non-18812 port by construction.

Logs every paper entry and exit to a persistent SHA-256 hash-chained
append-only JSONL ledger and computes live forward expectancy, profit factor,
Sharpe ratio, and running Deflated Sharpe Ratio (DSR) vs the 0.95 bar.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
import statistics
import sys
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "paper_tracker_config.json"
DEFAULT_LEDGER_DIR = Path("/workspace/apex-scalp-paper")
READ_ONLY_BRIDGE_PORT = 18812
READ_ONLY_RPC_WHITELIST: frozenset[str] = frozenset(
    {
        "account_info",
        "copy_rates_from_pos",
        "symbol_info",
        "symbol_info_tick",
    }
)
TF_M15 = 15
TF_H4 = 16388
EULER_MASCHERONI = 0.5772156649015329


class ReadOnlyRpycClient:
    """Strictly read-only RPyC client for the MT5 data bridge on port 18812."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = READ_ONLY_BRIDGE_PORT,
        timeout_s: float = 10.0,
    ) -> None:
        if port != READ_ONLY_BRIDGE_PORT:
            msg = (
                f"Paper tracker refuses port {port}; "
                f"only read-only port {READ_ONLY_BRIDGE_PORT} is allowed"
            )
            raise ValueError(msg)
        self._host = host
        self._port = port
        self._timeout_s = timeout_s

    def call_readonly(self, method: str, args: tuple[object, ...] = ()) -> object:
        if method not in READ_ONLY_RPC_WHITELIST:
            msg = f"RPC method {method!r} is not in READ_ONLY_RPC_WHITELIST"
            raise PermissionError(msg)
        rpyc = importlib.import_module("rpyc")
        conn = rpyc.connect(
            self._host,
            self._port,
            config={"sync_request_timeout": self._timeout_s},
        )

        def _materialize(obj: object) -> object:
            if obj is None or isinstance(obj, (bool, int, float, str)):
                return obj
            items_fn = getattr(obj, "items", None)
            if callable(items_fn):
                return {str(k): _materialize(v) for k, v in items_fn()}
            if isinstance(obj, (list, tuple)) or hasattr(obj, "__iter__"):
                return [_materialize(x) for x in obj]  # type: ignore[union-attr]
            return str(obj)

        try:
            return _materialize(conn.root.exposed_call(method, args))
        finally:
            conn.close()

    def fetch_tick(self, symbol: str) -> dict[str, float] | None:
        raw: Any = self.call_readonly("symbol_info_tick", (symbol,))
        if not raw:
            return None
        d = dict(raw)
        return {
            "time": float(d["time"]),
            "bid": float(d["bid"]),
            "ask": float(d["ask"]),
        }

    def fetch_closed_bars(
        self, symbol: str, timeframe_code: int, count: int
    ) -> list[dict[str, float]]:
        """Fetch closed bars only (drops the currently forming last bar)."""
        raw: Any = self.call_readonly(
            "copy_rates_from_pos", (symbol, timeframe_code, 0, count + 1)
        )
        if not raw:
            return []
        d = dict(raw)
        cols = list(d.get("columns", []))
        rows = list(d.get("rows", []))
        if len(rows) < 2:
            return []
        # Drop rows[-1] (currently forming bar) for strict causality
        closed = rows[:-1]
        out: list[dict[str, float]] = []
        for r in closed:
            row_vals = list(r)
            item = {str(cols[i]): float(row_vals[i]) for i in range(len(cols))}
            out.append(item)
        return out


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    if p <= 0.0:
        return -10.0
    if p >= 1.0:
        return 10.0
    # Acklam rational approximation
    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        num = ((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]
        den = (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        return num / den
    if p <= phigh:
        q = p - 0.5
        r = q * q
        num = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q
        den = ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0
        return num / den
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    num = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5])
    den = (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
    return num / den


def compute_running_dsr(net_rs: list[float], n_trials: int) -> float:
    """Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio on forward trade R."""
    n = len(net_rs)
    if n < 5:
        return 0.0
    mean_r = statistics.fmean(net_rs)
    std_r = statistics.stdev(net_rs)
    if std_r <= 1e-12:
        return 0.0
    sr = mean_r / std_r
    z = [(x - mean_r) / std_r for x in net_rs]
    skew = sum(v**3 for v in z) / n
    kurt = sum(v**4 for v in z) / n
    n_eff = max(int(n_trials), 2)
    sr0 = math.sqrt(1.0 / max(n - 1, 1)) * (
        (1.0 - EULER_MASCHERONI) * _norm_ppf(1.0 - 1.0 / n_eff)
        + EULER_MASCHERONI * _norm_ppf(1.0 - 1.0 / (n_eff * math.e))
    )
    denom_sq = max(1.0 - skew * sr + ((kurt - 1.0) / 4.0) * (sr**2), 1e-9)
    z_stat = (sr - sr0) * math.sqrt(n - 1) / math.sqrt(denom_sq)
    return float(_norm_cdf(z_stat))


class HashChainedLedger:
    """Append-only SHA-256 hash-chained JSONL ledger for paper trades."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _last_state(self) -> tuple[int, str]:
        if not self.path.exists():
            return 0, "GENESIS"
        last_seq = 0
        last_hash = "GENESIS"
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s:
                    continue
                rec = json.loads(s)
                last_seq = int(rec["seq"])
                last_hash = str(rec["entry_hash"])
        return last_seq, last_hash

    def append(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        last_seq, prev_hash = self._last_state()
        body = {
            "seq": last_seq + 1,
            "ts_utc": datetime.now(tz=UTC).isoformat(),
            "event_type": event_type,
            "prev_hash": prev_hash,
            "payload": payload,
        }
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
        entry_hash = hashlib.sha256(canonical).hexdigest()
        record = {**body, "entry_hash": entry_hash}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
            fh.flush()
        return record

    def verify_chain(self) -> tuple[bool, int, str]:
        if not self.path.exists():
            return True, 0, "EMPTY"
        expected_prev = "GENESIS"
        expected_seq = 1
        count = 0
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s:
                    continue
                rec = json.loads(s)
                if (
                    rec.get("seq") != expected_seq
                    or rec.get("prev_hash") != expected_prev
                ):
                    return False, count, f"Chain break at seq {expected_seq}"
                claimed = rec.get("entry_hash")
                body = {k: v for k, v in rec.items() if k != "entry_hash"}
                canonical = json.dumps(
                    body, sort_keys=True, separators=(",", ":")
                ).encode("utf-8")
                actual = hashlib.sha256(canonical).hexdigest()
                if claimed != actual:
                    return False, count, f"Hash mismatch at seq {expected_seq}"
                expected_prev = actual
                expected_seq += 1
                count += 1
        return True, count, "OK"

    def read_events(self, event_type: str | None = None) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        out: list[dict[str, Any]] = []
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s:
                    continue
                rec = json.loads(s)
                if event_type is None or rec.get("event_type") == event_type:
                    out.append(rec)
        return out


@dataclass
class PaperPosition:
    position_id: str
    strategy_id: str
    symbol: str
    side: str
    entry_bar_time: float
    entry_time_utc: str
    entry_price: float
    sl_price: float
    tp_price: float
    stop_distance: float
    spread_at_entry: float
    slippage_side: float
    risk_usd: float


def _ema(vals: list[float], period: int) -> list[float]:
    alpha = 2.0 / (period + 1.0)
    out = [vals[0]]
    for v in vals[1:]:
        out.append(alpha * v + (1.0 - alpha) * out[-1])
    return out


def _atr14(bars: list[dict[str, float]]) -> float:
    if len(bars) < 15:
        return 0.0
    trs: list[float] = []
    for i in range(1, len(bars)):
        hi = bars[i]["high"]
        lo = bars[i]["low"]
        pc = bars[i - 1]["close"]
        trs.append(max(hi - lo, abs(hi - pc), abs(lo - pc)))
    atr = sum(trs[:14]) / 14.0
    for tr in trs[14:]:
        atr = (atr * 13.0 + tr) / 14.0
    return atr


def _classify_h4_regime_and_bias(h4_bars: list[dict[str, float]]) -> tuple[str, int]:
    """Causal H4 trend/range classification + EMA20/EMA50 bias sign."""
    if len(h4_bars) < 80:
        return "UNKNOWN", 0
    closes = [b["close"] for b in h4_bars]
    ema20 = _ema(closes, 20)
    ema50 = _ema(closes, 50)
    bias = 1 if ema20[-1] > ema50[-1] else (-1 if ema20[-1] < ema50[-1] else 0)
    # Trend score |SMA20 - SMA60| / ATR20 vs trailing median (CausalTrendVol parity)
    scores: list[float] = []
    for idx in range(60, len(h4_bars)):
        sma20 = sum(closes[idx - 19 : idx + 1]) / 20.0
        sma60 = sum(closes[idx - 59 : idx + 1]) / 60.0
        trs = [
            max(
                h4_bars[k]["high"] - h4_bars[k]["low"],
                abs(h4_bars[k]["high"] - h4_bars[k - 1]["close"]),
                abs(h4_bars[k]["low"] - h4_bars[k - 1]["close"]),
            )
            for k in range(idx - 19, idx + 1)
        ]
        atr20 = max(sum(trs) / 20.0, 1e-12)
        scores.append(abs(sma20 - sma60) / atr20)
    if len(scores) < 20:
        return "UNKNOWN", bias
    med = statistics.median(scores[-252:])
    label = "TRENDING" if scores[-1] >= med else "RANGING"
    return label, bias


def _is_rollover(dt: datetime, symbol: str) -> bool:
    if symbol.startswith("BTC"):
        return False
    mins = dt.hour * 60 + dt.minute
    return (21 * 60 + 55) <= mins <= (22 * 60 + 15)


def detect_live_signal(
    strategy_id: str,
    symbol: str,
    m15_bars: list[dict[str, float]],
    h4_regime: str,
    h4_bias: int,
    htf_filter: str,
) -> tuple[str | None, float]:
    """Return (side or None, atr14) strictly from closed M15 bars."""
    if len(m15_bars) < 60:
        return None, 0.0
    atr = _atr14(m15_bars)
    if atr <= 0.0:
        return None, 0.0

    last = m15_bars[-1]
    dt = datetime.fromtimestamp(last["time"], tz=UTC)
    if _is_rollover(dt, symbol):
        return None, atr

    closes = [b["close"] for b in m15_bars]
    ema9 = _ema(closes, 9)
    ema20 = _ema(closes, 20)
    ema50 = _ema(closes, 50)
    o, h, lo, c = last["open"], last["high"], last["low"], last["close"]
    rng = max(h - lo, 1e-12)
    hr = dt.hour
    side: str | None = None

    if "VWAP_REV" in strategy_id or "VWAP_REVERSION" in strategy_id:
        if 7 <= hr < 20 and abs(ema20[-1] - ema50[-1]) <= 1.5 * atr:
            day = dt.date()
            cum_pv = 0.0
            cum_v = 0.0
            for b in m15_bars:
                bdt = datetime.fromtimestamp(b["time"], tz=UTC)
                if bdt.date() == day:
                    v = max(b.get("tick_volume", 1.0), 1.0)
                    tp_b = (b["high"] + b["low"] + b["close"]) / 3.0
                    cum_pv += tp_b * v
                    cum_v += v
            vwap = cum_pv / max(cum_v, 1e-9)
            dist = c - vwap
            if dist <= -2.0 * atr and c > o and (c - lo) >= 0.5 * rng:
                side = "LONG"
            elif dist >= 2.0 * atr and c < o and (h - c) >= 0.5 * rng:
                side = "SHORT"
    elif "TOD_MR" in strategy_id or "TOD_MEAN_REVERSION" in strategy_id:
        if (hr < 7 or 16 <= hr < 21) and abs(ema20[-1] - ema50[-1]) <= 1.2 * atr:
            win_c = closes[-20:]
            mean20 = statistics.fmean(win_c)
            std20 = statistics.stdev(win_c) if len(win_c) > 1 else 0.0
            if std20 > 0.0:
                z = (c - mean20) / std20
                if z <= -2.0 and c > o:
                    side = "LONG"
                elif z >= 2.0 and c < o:
                    side = "SHORT"
    elif "EMA_PB" in strategy_id:
        if (
            ema9[-1] > ema20[-1] > ema50[-1]
            and lo <= ema20[-1]
            and c > ema9[-1]
            and c > o
        ):
            side = "LONG"
        elif (
            ema9[-1] < ema20[-1] < ema50[-1]
            and h >= ema20[-1]
            and c < ema9[-1]
            and c < o
        ):
            side = "SHORT"
    elif "BRK_RET" in strategy_id:
        prev_hi = max(b["high"] for b in m15_bars[-21:-1])
        prev_lo = min(b["low"] for b in m15_bars[-21:-1])
        if c > prev_hi and c > o and (c - o) >= 0.5 * rng:
            side = "LONG"
        elif c < prev_lo and c < o and (o - c) >= 0.5 * rng:
            side = "SHORT"

    if side is None:
        return None, atr
    if htf_filter == "ranging" and h4_regime != "RANGING":
        return None, atr
    if htf_filter == "trending_bias":
        if h4_regime != "TRENDING":
            return None, atr
        if (side == "LONG" and h4_bias <= 0) or (side == "SHORT" and h4_bias >= 0):
            return None, atr
    return side, atr


def poll_once(
    client: ReadOnlyRpycClient,
    cfg: dict[str, Any],
    ledger_dir: Path,
) -> dict[str, Any]:
    """Execute one non-blocking read-only poll cycle and update paper ledger."""
    ledger = HashChainedLedger(ledger_dir / "paper_ledger.jsonl")
    pos_path = ledger_dir / "open_positions.json"
    state_path = ledger_dir / "tracker_state.json"

    open_positions: dict[str, dict[str, Any]] = (
        json.loads(pos_path.read_text(encoding="utf-8")) if pos_path.exists() else {}
    )
    state: dict[str, Any] = (
        json.loads(state_path.read_text(encoding="utf-8"))
        if state_path.exists()
        else {"polls": 0, "last_bar_by_pair": {}}
    )
    if state["polls"] == 0 and not ledger.path.exists():
        ledger.append(
            "TRACKER_START",
            {
                "frozen_at_utc": cfg["frozen_at_utc"],
                "tracked_pairs": len(cfg["tracked_pairs"]),
                "bridge_port": cfg["bridge_port"],
            },
        )

    sym_specs = cfg["symbols"]
    slip_pts = float(cfg["slippage_points_per_side"])
    risk_usd = float(cfg["reference_balance_usd"]) * float(cfg["risk_fraction"])
    max_hold_s = float(cfg["max_hold_hours"]) * 3600.0
    entries_opened = 0
    exits_closed = 0
    errors: list[str] = []

    # Fetch live tick + closed M15 & H4 bars once per unique symbol
    ticks: dict[str, dict[str, float]] = {}
    m15_map: dict[str, list[dict[str, float]]] = {}
    h4_map: dict[str, tuple[str, int]] = {}
    for sym in sym_specs:
        try:
            tk = client.fetch_tick(sym)
            m15 = client.fetch_closed_bars(sym, TF_M15, 200)
            h4 = client.fetch_closed_bars(sym, TF_H4, 300)
            if tk and m15:
                ticks[sym] = tk
                m15_map[sym] = m15
                h4_map[sym] = _classify_h4_regime_and_bias(h4)
        except Exception as exc:
            errors.append(f"{sym}: {exc}")

    now_epoch = time.time()
    # 1. Check exits on open paper positions (worst-case SL before TP)
    for pair_key, p_dict in list(open_positions.items()):
        sym = p_dict["symbol"]
        if sym not in ticks:
            continue
        tk = ticks[sym]
        bid, ask = tk["bid"], tk["ask"]
        slip = float(p_dict["slippage_side"])
        is_long = p_dict["side"] == "LONG"
        sl = float(p_dict["sl_price"])
        tp = float(p_dict["tp_price"])
        entry_px = float(p_dict["entry_price"])
        stop_dist = float(p_dict["stop_distance"])
        exit_reason: str | None = None
        exit_px: float | None = None

        if is_long:
            if bid <= sl:
                exit_reason, exit_px = "SL", sl - slip
            elif bid >= tp:
                exit_reason, exit_px = "TP", tp - slip
        elif ask >= sl:
            exit_reason, exit_px = "SL", sl + slip
        elif ask <= tp:
            exit_reason, exit_px = "TP", tp + slip

        if (
            exit_reason is None
            and (now_epoch - float(p_dict["entry_bar_time"])) >= max_hold_s
        ):
            exit_reason = "MAX_HOLD_24H"
            exit_px = (bid - slip) if is_long else (ask + slip)

        if exit_reason is not None and exit_px is not None:
            move = (exit_px - entry_px) if is_long else (entry_px - exit_px)
            net_r = move / max(stop_dist, 1e-12)
            net_pnl_usd = float(p_dict["risk_usd"]) * net_r
            ledger.append(
                "PAPER_EXIT",
                {
                    "position_id": p_dict["position_id"],
                    "strategy_id": p_dict["strategy_id"],
                    "symbol": sym,
                    "side": p_dict["side"],
                    "entry_price": entry_px,
                    "exit_price": exit_px,
                    "exit_reason": exit_reason,
                    "net_r": round(net_r, 5),
                    "net_pnl_usd": round(net_pnl_usd, 4),
                },
            )
            del open_positions[pair_key]
            exits_closed += 1

    # 2. Check new entries on freshly closed M15 bars
    for pair in cfg["tracked_pairs"]:
        sid = pair["strategy_id"]
        sym = pair["symbol"]
        pair_key = f"{sid}|{sym}"
        if pair_key in open_positions or sym not in ticks:
            continue
        m15 = m15_map[sym]
        bar_t = m15[-1]["time"]
        if state["last_bar_by_pair"].get(pair_key) == bar_t:
            continue
        state["last_bar_by_pair"][pair_key] = bar_t

        h4_reg, h4_bias = h4_map[sym]
        side, atr = detect_live_signal(
            sid, sym, m15, h4_reg, h4_bias, pair["htf_filter"]
        )
        if side is None or atr <= 0.0:
            continue

        tk = ticks[sym]
        sp = max(tk["ask"] - tk["bid"], 0.0)
        if (sp / atr) > 0.25:
            continue
        pt = float(sym_specs[sym]["point_size"])
        slip = slip_pts * pt
        stop_dist = max(atr * float(pair["stop_atr_mult"]), sp * 4.0)
        target_dist = stop_dist * float(pair["target_rr_mult"])
        rt_cost = sp + 2.0 * slip
        net_rr = (target_dist - rt_cost) / (stop_dist + rt_cost)
        c2r = rt_cost / max(target_dist, 1e-12)
        if net_rr < float(cfg["min_net_rr"]) or c2r > float(
            cfg["max_cost_to_reward_ratio"]
        ):
            continue

        is_long = side == "LONG"
        entry_px = (tk["ask"] + slip) if is_long else (tk["bid"] - slip)
        sl = (entry_px - stop_dist) if is_long else (entry_px + stop_dist)
        tp = (entry_px + target_dist) if is_long else (entry_px - target_dist)
        pos = PaperPosition(
            position_id=f"{sid}_{sym}_{int(bar_t)}",
            strategy_id=sid,
            symbol=sym,
            side=side,
            entry_bar_time=bar_t,
            entry_time_utc=datetime.now(tz=UTC).isoformat(),
            entry_price=entry_px,
            sl_price=sl,
            tp_price=tp,
            stop_distance=stop_dist,
            spread_at_entry=sp,
            slippage_side=slip,
            risk_usd=risk_usd,
        )
        open_positions[pair_key] = asdict(pos)
        ledger.append("PAPER_ENTRY", asdict(pos))
        entries_opened += 1

    state["polls"] = int(state.get("polls", 0)) + 1
    state["last_poll_utc"] = datetime.now(tz=UTC).isoformat()
    state["symbols_ok"] = sorted(ticks.keys())
    state["last_errors"] = errors
    state["open_positions_count"] = len(open_positions)

    pos_path.write_text(json.dumps(open_positions, indent=2) + "\n", encoding="utf-8")
    state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    return {
        "poll": state["polls"],
        "symbols_ok": len(ticks),
        "entries_opened": entries_opened,
        "exits_closed": exits_closed,
        "open_positions": len(open_positions),
        "errors": errors,
    }


def format_status_summary(cfg: dict[str, Any], ledger_dir: Path) -> str:
    """Verify ledger hash-chain and format forward-tracking summary."""
    ledger = HashChainedLedger(ledger_dir / "paper_ledger.jsonl")
    chain_ok, n_records, chain_msg = ledger.verify_chain()
    exits = ledger.read_events("PAPER_EXIT")
    pos_path = ledger_dir / "open_positions.json"
    state_path = ledger_dir / "tracker_state.json"
    open_pos = (
        json.loads(pos_path.read_text(encoding="utf-8")) if pos_path.exists() else {}
    )
    state = (
        json.loads(state_path.read_text(encoding="utf-8"))
        if state_path.exists()
        else {}
    )

    by_pair: dict[tuple[str, str], list[float]] = {}
    all_rs: list[float] = []
    for ev in exits:
        p = ev["payload"]
        r = float(p["net_r"])
        by_pair.setdefault((p["strategy_id"], p["symbol"]), []).append(r)
        all_rs.append(r)

    def _metrics(rs: list[float]) -> tuple[int, float, float, float, float, float]:
        if not rs:
            return 0, 0.0, 0.0, 0.0, 0.0, 0.0
        n = len(rs)
        exp_r = statistics.fmean(rs)
        wins = sum(x for x in rs if x > 0)
        losses = sum(abs(x) for x in rs if x < 0)
        pf = (wins / losses) if losses > 1e-12 else (99.0 if wins > 0 else 0.0)
        dsr_fwd = compute_running_dsr(rs, int(cfg["n_trials_forward"]))
        dsr_cum = compute_running_dsr(rs, int(cfg["n_trials_cumulative"]))
        wr = sum(1 for x in rs if x > 0) / n
        return n, exp_r, wr, pf, dsr_fwd, dsr_cum

    p_n, p_exp, p_wr, p_pf, p_dsr_f, p_dsr_c = _metrics(all_rs)
    lines = [
        "=== APEX Scalping Forward Paper-Tracker Status ===",
        f"Mode:           PAPER_ONLY (127.0.0.1:{cfg['bridge_port']}, NO ORDERS)",
        f"Ledger dir:     {ledger_dir}",
        f"Hash chain:     {'VALID' if chain_ok else 'CORRUPT'} "
        f"({n_records} records, {chain_msg})",
        f"Tracked pairs:  {len(cfg['tracked_pairs'])} frozen leaders "
        f"(frozen {cfg['frozen_at_utc']})",
        f"Polls / Live:   {state.get('polls', 0)} polls | "
        f"last={state.get('last_poll_utc', 'never')} | "
        f"symbols_ok={state.get('symbols_ok', [])}",
        f"Open paper pos: {len(open_pos)}",
        f"Pooled closed:  n={p_n} | exp={p_exp:+.4f}R | wr={p_wr:.1%} | "
        f"PF={p_pf:.2f} | DSR(fwd10)={p_dsr_f:.4f} | "
        f"DSR(cum)={p_dsr_c:.4f} (bar={cfg['dsr_pass_bar']})",
    ]
    if state.get("last_errors"):
        lines.append(f"Last errors:    {state['last_errors']}")
    lines.append("")
    lines.append(
        "Strategy | Symbol | Closed | Exp(R) | WinRate | PF | DSR(fwd) | DSR(cum)"
    )
    for pair in cfg["tracked_pairs"]:
        sid, sym = pair["strategy_id"], pair["symbol"]
        n, exp_r, wr, pf, df, dc = _metrics(by_pair.get((sid, sym), []))
        lines.append(
            f"{sid} | {sym} | {n} | {exp_r:+.4f} | {wr:.1%} | "
            f"{pf:.2f} | {df:.4f} | {dc:.4f}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="APEX read-only scalping paper tracker"
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--ledger-dir", type=Path, default=DEFAULT_LEDGER_DIR)
    parser.add_argument("--poll-seconds", type=int, default=60)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--once", action="store_true")
    group.add_argument("--loop", action="store_true")
    group.add_argument("--status", action="store_true")
    args = parser.parse_args(argv)

    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    if args.status:
        print(format_status_summary(cfg, args.ledger_dir))
        return 0

    client = ReadOnlyRpycClient(
        host=str(cfg["bridge_host"]), port=int(cfg["bridge_port"])
    )
    if args.once:
        res = poll_once(client, cfg, args.ledger_dir)
        print(json.dumps(res, sort_keys=True))
        return 0

    while True:
        try:
            res = poll_once(client, cfg, args.ledger_dir)
            print(
                f"{datetime.now(tz=UTC).isoformat()} [paper-tracker] "
                f"{json.dumps(res, sort_keys=True)}",
                flush=True,
            )
        except Exception as exc:
            print(
                f"{datetime.now(tz=UTC).isoformat()} [paper-tracker] "
                f"WARN poll error (retry): {exc}",
                file=sys.stderr,
                flush=True,
            )
        time.sleep(max(args.poll_seconds, 15))


if __name__ == "__main__":
    raise SystemExit(main())

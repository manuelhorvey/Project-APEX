"""Pre-registered Round 3 scalping walk-forward edge test (Pro & Zero, $504.31).

Evaluates 4 disciplined hypotheses on the Round-2 leaders (88 new trials;
43,063 cumulative APEX trials):
  - H1: H4 CausalTrendVolRegimeClassifier + H4 EMA20/EMA50 bias filter (8 pairs)
  - H2: H1 + peak-liquidity session + tight spread/ATR (<=0.12) + ATR floor (8 pairs)
  - H3: Genuine M5 resampled from local Gate 3 M1 parquets (3 pairs)
  - H4: Cross-symbol pooled portfolios (3 portfolios)
"""

from __future__ import annotations

import csv
import hashlib
import itertools
import json
import math
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from research.scalping.run_walkforward import (
    EXNESS_DIR,
    FOLDS,
    GATE3_DIR,
    M15_UNIVERSE,
    InstrumentSpec,
    SimTrade,
    compute_cscv_pbo,
    deflated_sharpe_ratio,
    extract_signals,
    load_series,
    summarize_trades,
)
from research.scalping.run_walkforward_r2 import (
    ACCOUNT_BALANCE_USD,
    EXNESS_COST_TABLE,
    MAX_RISK_USD,
    GenericSignal,
    _compute_atr14,
    _compute_ema,
    extract_new_causal_signals,
    simulate_config_r2,
    transform_spread_series,
)

from apex.domain import Bar, Side, Timeframe
from apex.regimes.classifier import CausalTrendVolRegimeClassifier
from apex.regimes.interfaces import RegimeLabel

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS_R3_DIR = Path(__file__).resolve().parent / "results_r3"

PRIOR_CUMULATIVE_TRIALS_R3 = 42_975
R3_STOP_ATR_GRID: tuple[float, ...] = (1.2, 1.5)
R3_TARGET_RR_GRID: tuple[float, ...] = (2.8, 3.6)
R3_PARAM_GRID: tuple[tuple[float, float], ...] = tuple(
    itertools.product(R3_STOP_ATR_GRID, R3_TARGET_RR_GRID)
)
R3_ACCOUNTS: tuple[str, ...] = ("pro", "zero")
R3_NEW_STUDY_TRIALS = (8 + 8 + 3 + 3) * len(R3_PARAM_GRID)  # 88
CUMULATIVE_TRIALS_R3 = PRIOR_CUMULATIVE_TRIALS_R3 + R3_NEW_STUDY_TRIALS  # 43,063

TARGET_SYMBOLS: tuple[str, ...] = (
    "EURUSD",
    "XAUUSD",
    "AUDUSD",
    "BTCUSD",
    "GBPUSD",
    "USDJPY",
)
SPEC_BY_SYMBOL: dict[str, InstrumentSpec] = {s.symbol: s for s in M15_UNIVERSE}

RANGING_LABELS = frozenset({RegimeLabel.RANGING_LOW_VOL, RegimeLabel.RANGING_HIGH_VOL})
TRENDING_LABELS = frozenset(
    {RegimeLabel.TRENDING_LOW_VOL, RegimeLabel.TRENDING_HIGH_VOL}
)


def _load_h4_regime_and_bias(
    symbol: str,
) -> tuple[np.ndarray, list[RegimeLabel], np.ndarray]:
    """Return (h4_close_epochs, h4_regime_labels, h4_bias_sign) strictly causally."""
    candidates = [
        EXNESS_DIR / symbol / f"{symbol}_H4.parquet",
        GATE3_DIR / "histdata" / symbol / f"{symbol}_H4.parquet",
        GATE3_DIR / "binance" / symbol / f"{symbol}_H4.parquet",
    ]
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        msg = f"Missing H4 parquet for {symbol}"
        raise FileNotFoundError(msg)

    df = pd.read_parquet(path)
    ts_col = "ts" if "ts" in df.columns else "timestamp"
    df["ts"] = pd.to_datetime(df[ts_col], utc=True).astype("datetime64[ns, UTC]")
    df = df.sort_values("ts").reset_index(drop=True)
    # Use 2021-07-01+ so regime classifier has full 252-bar warm-up before 2022-12-20
    df = df[df["ts"] >= datetime(2021, 7, 1, tzinfo=UTC)].reset_index(drop=True)

    ts_list = [t.to_pydatetime().replace(tzinfo=UTC) for t in df["ts"]]
    # Closed H4 bar timestamp = open_ts + 4 hours
    close_epochs = np.array(
        [t.timestamp() + 4 * 3600.0 for t in ts_list], dtype=np.float64
    )
    opens = df["open"].to_numpy(dtype=np.float64)
    highs = df["high"].to_numpy(dtype=np.float64)
    lows = df["low"].to_numpy(dtype=np.float64)
    closes = df["close"].to_numpy(dtype=np.float64)
    vol_col = "tick_volume" if "tick_volume" in df.columns else "volume"
    vols = (
        df[vol_col].to_numpy(dtype=np.float64)
        if vol_col in df.columns
        else np.ones(len(df), dtype=np.float64)
    )

    bars = [
        Bar(
            symbol=symbol,
            timeframe=Timeframe.H4,
            timestamp=ts_list[i],
            open=float(opens[i]),
            high=float(highs[i]),
            low=float(lows[i]),
            close=float(closes[i]),
            volume=float(max(vols[i], 0.0)),
        )
        for i in range(len(df))
    ]
    clf = CausalTrendVolRegimeClassifier(shift_by_one=False)
    states = clf.classify_series(bars)
    labels = [st.label for st in states]

    ema20 = _compute_ema(closes, 20)
    ema50 = _compute_ema(closes, 50)
    bias = np.where(ema20 > ema50, 1, np.where(ema20 < ema50, -1, 0))
    return close_epochs, labels, bias


def _align_h4(
    bar_epochs: np.ndarray,
    h4_close_epochs: np.ndarray,
    h4_labels: list[RegimeLabel],
    h4_bias: np.ndarray,
) -> tuple[list[RegimeLabel], np.ndarray]:
    idx = np.searchsorted(h4_close_epochs, bar_epochs, side="right") - 1
    out_labels: list[RegimeLabel] = []
    out_bias = np.zeros(len(bar_epochs), dtype=np.int8)
    for i, j in enumerate(idx):
        if j < 0:
            out_labels.append(RegimeLabel.UNKNOWN)
        else:
            out_labels.append(h4_labels[int(j)])
            out_bias[i] = int(h4_bias[int(j)])
    return out_labels, out_bias


def _peak_session_ok(symbol: str, hour: int, is_mr: bool) -> bool:
    if symbol in ("EURUSD", "XAUUSD"):
        return 8 <= hour < 16
    if symbol == "AUDUSD" and is_mr:
        return hour < 6 or 16 <= hour < 20
    return 7 <= hour < 20


def _rolling_median_100(arr: np.ndarray) -> np.ndarray:
    return (
        pd.Series(arr)
        .rolling(window=100, min_periods=20)
        .median()
        .to_numpy(dtype=np.float64)
    )


def _eval_single_pair(
    *,
    hypothesis: str,
    strategy_id: str,
    timeframe: str,
    signals: list[GenericSignal],
    ts_epochs: np.ndarray,
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    spreads: np.ndarray,
    spec: InstrumentSpec,
    account_type: str,
    max_hold_bars: int,
) -> tuple[dict[str, Any], dict[tuple[float, float], list[SimTrade]]]:
    """Run 4-fold anchored WF + CSCV PBO and return summary + per-config trades."""
    cost_spec = EXNESS_COST_TABLE[account_type][spec.symbol]
    oos_trades_all: list[SimTrade] = []
    fold_reports: list[dict[str, Any]] = []

    for fold_name, is_s, is_e, oos_s, oos_e in FOLDS:
        is_start_ep = is_s.timestamp()
        is_end_ep = is_e.timestamp()
        oos_start_ep = oos_s.timestamp()
        oos_end_ep = oos_e.timestamp()

        best_cfg = R3_PARAM_GRID[0]
        best_score = -1e9
        best_is_n = 0
        for stop_m, rr_m in R3_PARAM_GRID:
            is_tr = simulate_config_r2(
                signals,
                ts_epochs=ts_epochs,
                opens=opens,
                highs=highs,
                lows=lows,
                closes=closes,
                spreads=spreads,
                spec=spec,
                commission_rt_usd=cost_spec.commission_rt_usd,
                stop_atr_mult=stop_m,
                target_rr_mult=rr_m,
                max_hold_bars=max_hold_bars,
                start_epoch=is_start_ep,
                end_epoch=is_end_ep,
            )
            if len(is_tr) < 15:
                continue
            s = summarize_trades(is_tr)
            if s["sharpe_annual"] > best_score:
                best_score = s["sharpe_annual"]
                best_cfg = (stop_m, rr_m)
                best_is_n = len(is_tr)

        oos_tr = simulate_config_r2(
            signals,
            ts_epochs=ts_epochs,
            opens=opens,
            highs=highs,
            lows=lows,
            closes=closes,
            spreads=spreads,
            spec=spec,
            commission_rt_usd=cost_spec.commission_rt_usd,
            stop_atr_mult=best_cfg[0],
            target_rr_mult=best_cfg[1],
            max_hold_bars=max_hold_bars,
            start_epoch=oos_start_ep,
            end_epoch=oos_end_ep,
        )
        oos_trades_all.extend(oos_tr)
        f_sum = summarize_trades(oos_tr)
        fold_reports.append(
            {
                "fold": fold_name,
                "selected_stop_atr": best_cfg[0],
                "selected_target_rr": best_cfg[1],
                "is_trades": best_is_n,
                "oos_trades": int(f_sum["trades"]),
                "oos_net_expectancy_r": round(f_sum["net_expectancy_r"], 5),
            }
        )

    # Full-span per-config trades for CSCV PBO & downstream H4 pooling
    full_start = FOLDS[0][1].timestamp()
    full_end = min(FOLDS[-1][4].timestamp(), float(ts_epochs[-1]))
    oos_span_start = FOLDS[0][3].timestamp()
    block_edges = np.linspace(oos_span_start, full_end, 9)
    block_mat = np.zeros((8, len(R3_PARAM_GRID)), dtype=np.float64)
    per_cfg_full: dict[tuple[float, float], list[SimTrade]] = {}
    for c_idx, cfg in enumerate(R3_PARAM_GRID):
        all_tr = simulate_config_r2(
            signals,
            ts_epochs=ts_epochs,
            opens=opens,
            highs=highs,
            lows=lows,
            closes=closes,
            spreads=spreads,
            spec=spec,
            commission_rt_usd=cost_spec.commission_rt_usd,
            stop_atr_mult=cfg[0],
            target_rr_mult=cfg[1],
            max_hold_bars=max_hold_bars,
            start_epoch=full_start,
            end_epoch=full_end,
        )
        per_cfg_full[cfg] = all_tr
        for tr in all_tr:
            if tr.entry_epoch < oos_span_start:
                continue
            b = int(np.searchsorted(block_edges, tr.entry_epoch, side="right") - 1)
            b = max(0, min(7, b))
            block_mat[b, c_idx] += tr.net_r
    pbo = compute_cscv_pbo(block_mat)

    agg = summarize_trades(oos_trades_all)
    net_rs = np.array([t.net_r for t in oos_trades_all], dtype=np.float64)
    dsr_study = deflated_sharpe_ratio(net_rs, n_trials=R3_NEW_STUDY_TRIALS)
    dsr_cum = deflated_sharpe_ratio(net_rs, n_trials=CUMULATIVE_TRIALS_R3)

    passed = (
        agg["trades"] >= 30
        and agg["net_expectancy_r"] > 0.0
        and agg["net_expectancy_usd_1pct"] > 0.0
        and agg["profit_factor"] > 1.0
        and dsr_cum >= 0.95
        and pbo < 0.50
        and agg["min_lot_feasibility_pct"] >= 50.0
    )

    row = {
        "hypothesis": hypothesis,
        "account_type": account_type,
        "strategy_id": strategy_id,
        "symbol": spec.symbol,
        "timeframe": timeframe,
        "oos_trades": int(agg["trades"]),
        "win_rate": round(agg["win_rate"], 4),
        "net_expectancy_r": round(agg["net_expectancy_r"], 5),
        "net_expectancy_usd_1pct": round(agg["net_expectancy_usd_1pct"], 4),
        "profit_factor": round(agg["profit_factor"], 4),
        "sharpe_ann": round(agg["sharpe_annual"], 4),
        "max_dd_pct": round(agg["max_drawdown_pct"], 2),
        "dsr_study": round(dsr_study, 4),
        "dsr_cumulative": round(dsr_cum, 4),
        "pbo": round(pbo, 4),
        "min_lot_feasibility_pct": round(agg["min_lot_feasibility_pct"], 2),
        "passed": bool(passed),
        "folds": fold_reports,
    }
    return row, per_cfg_full


def _worker_symbol(
    symbol: str,
) -> tuple[list[dict[str, Any]], dict[str, dict[tuple[float, float], list[SimTrade]]]]:
    """Evaluate H1, H2, H3 for one symbol on Pro/Zero and export pool streams."""
    spec = SPEC_BY_SYMBOL[symbol]
    h4_close, h4_labels, h4_bias = _load_h4_regime_and_bias(symbol)

    df = load_series(spec, "M15")
    r1_sigs, ts_epochs, opens, highs, lows, closes, pro_spreads = extract_signals(
        df, spec, "M15"
    )
    r2_sigs = extract_new_causal_signals(df, spec, r1_sigs)
    ts_list = [t.to_pydatetime().replace(tzinfo=UTC) for t in df["ts"]]
    atr14 = _compute_atr14(highs, lows, closes)
    atr_med100 = _rolling_median_100(atr14)
    bar_regimes, bar_bias = _align_h4(ts_epochs, h4_close, h4_labels, h4_bias)

    def _filter_h1(sigs: list[GenericSignal], is_mr: bool) -> list[GenericSignal]:
        out: list[GenericSignal] = []
        for s in sigs:
            reg = bar_regimes[s.bar_idx]
            if is_mr:
                if reg in RANGING_LABELS:
                    out.append(s)
            elif reg in TRENDING_LABELS:
                b = int(bar_bias[s.bar_idx])
                if (s.side is Side.LONG and b > 0) or (s.side is Side.SHORT and b < 0):
                    out.append(s)
        return out

    def _filter_h2(
        sigs: list[GenericSignal], is_mr: bool, acct_spreads: np.ndarray
    ) -> list[GenericSignal]:
        out: list[GenericSignal] = []
        for s in sigs:
            i = s.bar_idx
            hr = ts_list[i].hour
            if not _peak_session_ok(symbol, hr, is_mr):
                continue
            sp = float(acct_spreads[min(i + 1, len(acct_spreads) - 1)])
            a = float(atr14[i])
            am = float(atr_med100[i])
            if not math.isfinite(a) or not math.isfinite(am) or a <= 0.0:
                continue
            if (sp / a) <= 0.12 and a >= 0.85 * am:
                out.append(s)
        return out

    # Base M15 signal streams
    vwap_raw = r2_sigs.get("SCALP_VWAP_REVERSION_M15", [])
    tod_mr_raw = r2_sigs.get("SCALP_TOD_MEAN_REVERSION_M15", [])
    ema_pb_raw = [
        GenericSignal(
            s.bar_idx, s.ts_epoch, "EMA_PULLBACK_M15", s.side, s.atr, s.quote_to_usd
        )
        for s in r1_sigs
        if s.kind.value == "EMA_PULLBACK"
    ]
    brk_ret_raw = [
        GenericSignal(
            s.bar_idx, s.ts_epoch, "BREAKOUT_RETEST_M15", s.side, s.atr, s.quote_to_usd
        )
        for s in r1_sigs
        if s.kind.value == "BREAKOUT_RETEST"
    ]

    rows: list[dict[str, Any]] = []
    pool_streams: dict[str, dict[tuple[float, float], list[SimTrade]]] = {}

    for acct in R3_ACCOUNTS:
        acct_sp = transform_spread_series(pro_spreads, spec, acct)

        # Export raw VWAP stream for all 6 symbols for H4 POOL_VWAP_REV_M15
        _, vwap_cfg_trades = _eval_single_pair(
            hypothesis="H4_COMPONENT",
            strategy_id="SCALP_VWAP_REVERSION_M15",
            timeframe="M15",
            signals=vwap_raw,
            ts_epochs=ts_epochs,
            opens=opens,
            highs=highs,
            lows=lows,
            closes=closes,
            spreads=acct_sp,
            spec=spec,
            account_type=acct,
            max_hold_bars=96,
        )
        pool_streams[f"{acct}|vwap_all|{symbol}"] = vwap_cfg_trades

        # H1 & H2 pairs for the 4 leader symbols
        specs_h12: list[tuple[str, str, list[GenericSignal], bool, str]] = []
        if symbol in ("EURUSD", "XAUUSD"):
            specs_h12.append(
                (
                    "R3_HTF_VWAP_REV_M15",
                    "R3_LIQ_VWAP_REV_M15",
                    vwap_raw,
                    True,
                    "mr_lead",
                )
            )
        if symbol in ("AUDUSD", "BTCUSD"):
            specs_h12.append(
                ("R3_HTF_TOD_MR_M15", "R3_LIQ_TOD_MR_M15", tod_mr_raw, True, "mr_lead")
            )
        if symbol in ("XAUUSD", "BTCUSD"):
            specs_h12.append(
                ("R3_HTF_EMA_PB_M15", "R3_LIQ_EMA_PB_M15", ema_pb_raw, False, "tr_lead")
            )
            specs_h12.append(
                (
                    "R3_HTF_BRK_RET_M15",
                    "R3_LIQ_BRK_RET_M15",
                    brk_ret_raw,
                    False,
                    "tr_lead",
                )
            )

        for h1_id, h2_id, raw_sigs, is_mr, pool_tag in specs_h12:
            h1_sigs = _filter_h1(raw_sigs, is_mr)
            r_h1, cfg_h1 = _eval_single_pair(
                hypothesis="H1_HTF_REGIME",
                strategy_id=h1_id,
                timeframe="M15",
                signals=h1_sigs,
                ts_epochs=ts_epochs,
                opens=opens,
                highs=highs,
                lows=lows,
                closes=closes,
                spreads=acct_sp,
                spec=spec,
                account_type=acct,
                max_hold_bars=96,
            )
            rows.append(r_h1)
            pool_streams[f"{acct}|{pool_tag}|{h1_id}|{symbol}"] = cfg_h1

            h2_sigs = _filter_h2(h1_sigs, is_mr, acct_sp)
            r_h2, _ = _eval_single_pair(
                hypothesis="H2_LIQ_SPREAD_VOL",
                strategy_id=h2_id,
                timeframe="M15",
                signals=h2_sigs,
                ts_epochs=ts_epochs,
                opens=opens,
                highs=highs,
                lows=lows,
                closes=closes,
                spreads=acct_sp,
                spec=spec,
                account_type=acct,
                max_hold_bars=96,
            )
            rows.append(r_h2)

    # H3: Genuine M5 from local Gate 3 M1 parquet for EURUSD, XAUUSD, AUDUSD
    if symbol in ("EURUSD", "XAUUSD", "AUDUSD"):
        df_m5 = load_series(spec, "M5")
        r1_m5, ts_m5, o_m5, h_m5, l_m5, c_m5, sp_m5_pro = extract_signals(
            df_m5, spec, "M5"
        )
        r2_m5 = extract_new_causal_signals(df_m5, spec, r1_m5)
        reg_m5, _ = _align_h4(ts_m5, h4_close, h4_labels, h4_bias)
        if symbol in ("EURUSD", "XAUUSD"):
            m5_id = "R3_HTF_VWAP_REV_M5"
            m5_raw = r2_m5.get("SCALP_VWAP_REVERSION_M15", [])
        else:
            m5_id = "R3_HTF_TOD_MR_M5"
            m5_raw = r2_m5.get("SCALP_TOD_MEAN_REVERSION_M15", [])
        m5_filt = [s for s in m5_raw if reg_m5[s.bar_idx] in RANGING_LABELS]
        for acct in R3_ACCOUNTS:
            sp_m5 = transform_spread_series(sp_m5_pro, spec, acct)
            r_m5, _ = _eval_single_pair(
                hypothesis="H3_GENUINE_M5",
                strategy_id=m5_id,
                timeframe="M5",
                signals=m5_filt,
                ts_epochs=ts_m5,
                opens=o_m5,
                highs=h_m5,
                lows=l_m5,
                closes=c_m5,
                spreads=sp_m5,
                spec=spec,
                account_type=acct,
                max_hold_bars=288,
            )
            rows.append(r_m5)

    return rows, pool_streams


def _eval_pooled_portfolio(
    *,
    strategy_id: str,
    symbol_label: str,
    account_type: str,
    component_streams: list[dict[tuple[float, float], list[SimTrade]]],
) -> dict[str, Any]:
    """Evaluate H4 cross-symbol pooled portfolio across the 4 anchored OOS folds."""
    merged_by_cfg: dict[tuple[float, float], list[SimTrade]] = {}
    for cfg in R3_PARAM_GRID:
        combined: list[SimTrade] = []
        for comp in component_streams:
            combined.extend(comp.get(cfg, []))
        combined.sort(key=lambda t: t.entry_epoch)
        merged_by_cfg[cfg] = combined

    oos_all: list[SimTrade] = []
    fold_reports: list[dict[str, Any]] = []
    for fold_name, is_s, is_e, oos_s, oos_e in FOLDS:
        is_s_ep, is_e_ep = is_s.timestamp(), is_e.timestamp()
        oos_s_ep, oos_e_ep = oos_s.timestamp(), oos_e.timestamp()
        best_cfg = R3_PARAM_GRID[0]
        best_score = -1e9
        best_is_n = 0
        for cfg in R3_PARAM_GRID:
            is_tr = [
                t for t in merged_by_cfg[cfg] if is_s_ep <= t.entry_epoch <= is_e_ep
            ]
            if len(is_tr) < 15:
                continue
            s = summarize_trades(is_tr)
            if s["sharpe_annual"] > best_score:
                best_score = s["sharpe_annual"]
                best_cfg = cfg
                best_is_n = len(is_tr)
        oos_tr = [
            t for t in merged_by_cfg[best_cfg] if oos_s_ep <= t.entry_epoch <= oos_e_ep
        ]
        oos_all.extend(oos_tr)
        fs = summarize_trades(oos_tr)
        fold_reports.append(
            {
                "fold": fold_name,
                "selected_stop_atr": best_cfg[0],
                "selected_target_rr": best_cfg[1],
                "is_trades": best_is_n,
                "oos_trades": int(fs["trades"]),
                "oos_net_expectancy_r": round(fs["net_expectancy_r"], 5),
            }
        )

    oos_span_start = FOLDS[0][3].timestamp()
    oos_span_end = FOLDS[-1][4].timestamp()
    block_edges = np.linspace(oos_span_start, oos_span_end, 9)
    block_mat = np.zeros((8, len(R3_PARAM_GRID)), dtype=np.float64)
    for c_idx, cfg in enumerate(R3_PARAM_GRID):
        for tr in merged_by_cfg[cfg]:
            if tr.entry_epoch < oos_span_start:
                continue
            b = int(np.searchsorted(block_edges, tr.entry_epoch, side="right") - 1)
            b = max(0, min(7, b))
            block_mat[b, c_idx] += tr.net_r
    pbo = compute_cscv_pbo(block_mat)

    agg = summarize_trades(oos_all)
    net_rs = np.array([t.net_r for t in oos_all], dtype=np.float64)
    dsr_study = deflated_sharpe_ratio(net_rs, n_trials=R3_NEW_STUDY_TRIALS)
    dsr_cum = deflated_sharpe_ratio(net_rs, n_trials=CUMULATIVE_TRIALS_R3)
    passed = (
        agg["trades"] >= 30
        and agg["net_expectancy_r"] > 0.0
        and agg["net_expectancy_usd_1pct"] > 0.0
        and agg["profit_factor"] > 1.0
        and dsr_cum >= 0.95
        and pbo < 0.50
        and agg["min_lot_feasibility_pct"] >= 50.0
    )
    return {
        "hypothesis": "H4_POOLED_PORTFOLIO",
        "account_type": account_type,
        "strategy_id": strategy_id,
        "symbol": symbol_label,
        "timeframe": "M15",
        "oos_trades": int(agg["trades"]),
        "win_rate": round(agg["win_rate"], 4),
        "net_expectancy_r": round(agg["net_expectancy_r"], 5),
        "net_expectancy_usd_1pct": round(agg["net_expectancy_usd_1pct"], 4),
        "profit_factor": round(agg["profit_factor"], 4),
        "sharpe_ann": round(agg["sharpe_annual"], 4),
        "max_dd_pct": round(agg["max_drawdown_pct"], 2),
        "dsr_study": round(dsr_study, 4),
        "dsr_cumulative": round(dsr_cum, 4),
        "pbo": round(pbo, 4),
        "min_lot_feasibility_pct": round(agg["min_lot_feasibility_pct"], 2),
        "passed": bool(passed),
        "folds": fold_reports,
    }


def main() -> None:
    t0 = time.perf_counter()
    RESULTS_R3_DIR.mkdir(parents=True, exist_ok=True)
    generated_utc = datetime.now(tz=UTC).isoformat()

    all_rows: list[dict[str, Any]] = []
    all_pools: dict[str, dict[tuple[float, float], list[SimTrade]]] = {}
    with ProcessPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(_worker_symbol, sym) for sym in TARGET_SYMBOLS]
        for fut in futs:
            rows, p_streams = fut.result()
            all_rows.extend(rows)
            all_pools.update(p_streams)

    # Assemble H4 pooled portfolios on Pro & Zero
    for acct in R3_ACCOUNTS:
        all_rows.append(
            _eval_pooled_portfolio(
                strategy_id="R3_POOL_VWAP_REV_M15",
                symbol_label="POOL_6SYM",
                account_type=acct,
                component_streams=[
                    v for k, v in all_pools.items() if k.startswith(f"{acct}|vwap_all|")
                ],
            )
        )
        all_rows.append(
            _eval_pooled_portfolio(
                strategy_id="R3_POOL_MR_LEADERS_M15",
                symbol_label="POOL_4MR",
                account_type=acct,
                component_streams=[
                    v for k, v in all_pools.items() if k.startswith(f"{acct}|mr_lead|")
                ],
            )
        )
        all_rows.append(
            _eval_pooled_portfolio(
                strategy_id="R3_POOL_TREND_LEADERS_M15",
                symbol_label="POOL_2TREND",
                account_type=acct,
                component_streams=[
                    v for k, v in all_pools.items() if k.startswith(f"{acct}|tr_lead|")
                ],
            )
        )

    all_rows.sort(
        key=lambda r: (r["account_type"], -r["dsr_cumulative"], -r["net_expectancy_r"])
    )

    json_path = RESULTS_R3_DIR / "walkforward_r3_results.json"
    json_path.write_text(
        json.dumps(
            {
                "generated_utc": generated_utc,
                "reference_balance_usd": ACCOUNT_BALANCE_USD,
                "r3_new_study_trials": R3_NEW_STUDY_TRIALS,
                "cumulative_trials": CUMULATIVE_TRIALS_R3,
                "accounts": list(R3_ACCOUNTS),
                "rows": all_rows,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    csv_path = RESULTS_R3_DIR / "summary_r3_table.csv"
    fields = [
        "hypothesis",
        "account_type",
        "strategy_id",
        "symbol",
        "timeframe",
        "oos_trades",
        "win_rate",
        "net_expectancy_r",
        "net_expectancy_usd_1pct",
        "profit_factor",
        "sharpe_ann",
        "max_dd_pct",
        "dsr_study",
        "dsr_cumulative",
        "pbo",
        "min_lot_feasibility_pct",
        "passed",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in all_rows:
            w.writerow({k: r[k] for k in fields})

    passed = [r for r in all_rows if r["passed"]]
    verdict = (
        f"PASS — {len(passed)} PAIRS PASSED"
        if passed
        else "NO TRADE — ZERO PAIRS PASSED PRE-REGISTERED CRITERIA"
    )
    md_lines = [
        "# Scalping Edge Search Round 3 — Walk-Forward Results (Pro & Zero)",
        "",
        f"- **Generated (UTC):** {generated_utc}",
        f"- **Reference Balance:** `${ACCOUNT_BALANCE_USD:.2f}` "
        f"(1% risk = `${MAX_RISK_USD:.4f}`)",
        f"- **Verdict:** **{verdict}**",
        f"- **Evaluations:** {len(all_rows)} (22 hypotheses x 2 accounts)",
        f"- **Trials counted:** {R3_NEW_STUDY_TRIALS} new Round-3 trials; "
        f"{CUMULATIVE_TRIALS_R3:,} cumulative APEX trials",
        f"- **Passing ALL criteria:** **{len(passed)} / {len(all_rows)}**",
    ]
    for acct in R3_ACCOUNTS:
        sub = [r for r in all_rows if r["account_type"] == acct]
        sub.sort(
            key=lambda r: (r["dsr_cumulative"], r["net_expectancy_r"]), reverse=True
        )
        md_lines.extend(
            [
                "",
                f"## Top 10 Candidates — Exness `{acct}`",
                "",
                "| Hyp | Strategy | Symbol | TF | OOS Tr | Net Exp (R) | Net Exp ($) | "
                "PF | Sharpe | DSR (Study) | DSR (Cum) | PBO | $504 Feas% | Pass |",
                "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
            ]
        )
        for r in sub[:10]:
            md_lines.append(
                f"| {r['hypothesis'][:2]} | {r['strategy_id']} | {r['symbol']} | "
                f"{r['timeframe']} | {r['oos_trades']} | "
                f"{r['net_expectancy_r']:+.4f} | "
                f"${r['net_expectancy_usd_1pct']:+.3f} | {r['profit_factor']:.2f} | "
                f"{r['sharpe_ann']:+.2f} | {r['dsr_study']:.4f} | "
                f"{r['dsr_cumulative']:.4f} | {r['pbo']:.2f} | "
                f"{r['min_lot_feasibility_pct']:.1f}% | "
                f"{'PASS' if r['passed'] else 'FAIL'} |"
            )
    md_path = RESULTS_R3_DIR / "RESULTS_R3.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    sums_path = RESULTS_R3_DIR / "SHA256SUMS.txt"
    sums = [
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(REPO_ROOT)}"
        for p in (json_path, csv_path, md_path)
    ]
    sums_path.write_text("\n".join(sums) + "\n", encoding="utf-8")
    elapsed = time.perf_counter() - t0
    print(
        f"Round 3 complete in {elapsed:.1f}s | rows={len(all_rows)} | "
        f"new_trials={R3_NEW_STUDY_TRIALS} | cum_trials={CUMULATIVE_TRIALS_R3} | "
        f"passed={len(passed)}"
    )


if __name__ == "__main__":
    main()

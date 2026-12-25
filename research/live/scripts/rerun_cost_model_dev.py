"""WP-07d: re-run development OOS for the shadow candidates with the corrected cost model.

Development data only (through 2024-12-31). The 2025-2026 holdout is never evaluated here.
Each candidate is regenerated with the same code path as ``build_shadow_forecasts.py`` under:

* ``baseline``: the legacy cost model (must reproduce the pre-registered dev OOS Sharpe);
* ``bid_basis``: HistData symbols treated as bid prices (``price_basis_by_symbol`` = bid);
  BTCUSD (Binance last-trade bars) stays on the legacy mid basis;
* ``swap_fix``: legacy basis, seven-day swap fix active (the default after WP-07b);
* ``corrected``: bid basis for HistData + seven-day swap fix;
* ``corrected_median_live_spread``: corrected + median live Exness Pro H1 spreads where the
  bar has no spread and the profile has no published typical spread.

The legacy triple-swap behaviour is restored for the baseline by setting
``seven_day_swap_symbols=()``. Forecast files are only read, never written.

Usage (from research/live)::

    APEX_DATA_ROOT=/workspace/apex-research/gate3/data \
    APEX_PROFILES_DIR=<repo>/research/brokers/profiles \
    uv run python scripts/rerun_cost_model_dev.py --out /tmp/cost_model_rerun.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from apexbt.config import BacktestConfig  # noqa: E402
from apexbt.engine import BacktestEngine  # noqa: E402

import build_shadow_forecasts as bsf  # noqa: E402

HISTDATA_SYMBOLS = (
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "USDCHF",
    "AUDUSD",
    "NZDUSD",
    "USDCAD",
    "EURGBP",
    "GBPJPY",
    "EURJPY",
    "AUDJPY",
    "AUDCAD",
    "GBPCHF",
    "CHFJPY",
    "NZDJPY",
    "XAUUSD",
    "XAGUSD",
    "WTI",
    "BRENT",
    "NATGAS",
)

VARIANTS: dict[str, dict[str, Any]] = {
    "baseline": {"bid": False, "legacy_swap": True, "median_live": False},
    "bid_basis": {"bid": True, "legacy_swap": True, "median_live": False},
    "swap_fix": {"bid": False, "legacy_swap": False, "median_live": False},
    "corrected": {"bid": True, "legacy_swap": False, "median_live": False},
    "corrected_median_live_spread": {"bid": True, "legacy_swap": False, "median_live": True},
}

_ORIG_INIT = BacktestEngine.__init__
_STATE = {"variant": "baseline"}


def _patched_init(self: BacktestEngine, profile: Any, config: BacktestConfig | None = None) -> None:
    cfg = config or BacktestConfig()
    v = VARIANTS[_STATE["variant"]]
    costs = cfg.costs
    if v["bid"]:
        by_sym = dict(costs.price_basis_by_symbol)
        by_sym.update({s: "bid" for s in HISTDATA_SYMBOLS})
        costs = replace(costs, price_basis_by_symbol=by_sym)
    costs = replace(costs, seven_day_swap_symbols=() if v["legacy_swap"] else None)
    if v["median_live"]:
        costs = replace(costs, spread_source="median_live")
    _ORIG_INIT(self, profile, replace(cfg, costs=costs))


BacktestEngine.__init__ = _patched_init  # type: ignore[method-assign]


def _metrics(series: tuple[Any, ...]) -> dict[str, Any]:
    ts, eq, trades, rep = series
    sharpe = rep.get("reproduced_dev_oos_sharpe", rep.get("dev_oos_sharpe"))
    ret = (eq[-1] / eq[0] - 1.0) * 100.0 if eq and eq[0] else None
    peak = None
    mdd = 0.0
    for v in eq:
        peak = v if peak is None else max(peak, v)
        mdd = max(mdd, 1.0 - v / peak)
    n_tr = rep.get("reproduced_trades", rep.get("dev_oos_trades_by_entry", len(trades)))
    return {
        "sharpe": sharpe,
        "equity_change_pct": None if ret is None else round(ret, 4),
        "max_dd_pct_from_series": round(mdd * 100.0, 4),
        "trades": n_tr,
        "reported": rep,
    }


def run_variant(variant: str) -> dict[str, Any]:
    """Run every candidate under one variant (fresh process: research modules are cached)."""
    out: dict[str, Any] = {}
    _STATE["variant"] = variant
    if True:
        gens: dict[str, Callable[[], Any]] = {
            "P1_NZDJPY_SQZ_H4_STD": bsf.gen_nzdjpy_sqz,
            "P1_XAUUSD_T09_H4_CENT": bsf.gen_xau_t09,
            "P2_BTCUSD_ROC_H4_CENT": lambda: bsf.gen_btc_roc()[0],
            "P3_BTCUSD_VOLEXP_H4_CENT": lambda: bsf.gen_btc_volexp()[0],
            "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20": bsf.gen_usdjpy_london,
            "P3_USDJPY_ORBASIA_M15_STD": bsf.gen_usdjpy_asian,
            "PORTFOLIO_EQW_M6": lambda: bsf.gen_portfolio(3.0)[0],
        }
        for cid, gen in gens.items():
            m = _metrics(gen())
            out[cid] = m
            print(cid, variant, m["sharpe"], m["equity_change_pct"], m["trades"], flush=True)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    import subprocess

    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--variant", choices=sorted(VARIANTS), default=None)
    args = ap.parse_args()
    if args.variant is not None:
        args.out.write_text(json.dumps(run_variant(args.variant), indent=2, default=str) + "\n")
        return
    res: dict[str, Any] = {}
    for variant in VARIANTS:
        tmp = args.out.with_suffix(f".{variant}.json")
        subprocess.run(
            [sys.executable, __file__, "--out", str(tmp), "--variant", variant], check=True
        )
        for cid, m in json.loads(tmp.read_text()).items():
            res.setdefault(cid, {})[variant] = m
        tmp.unlink()
    args.out.write_text(json.dumps(res, indent=2, default=str) + "\n")


if __name__ == "__main__":
    main()

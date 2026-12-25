"""Load the Gate 3B research strategy implementations used by the pre-registered forecasts.

The shadow candidates P1-P3 must run EXACTLY the code recorded in
``forecasts/shadow_candidates_p1_p3_forecast.json``. Rather than porting the strategies, the
research modules are imported from their repository paths (the files are unchanged since the
recorded code SHAs). A parity test checks the loaded files' sha256 content hashes against
``forecasts/shadow_candidates_p1_p3_pinned_hashes.json`` (taken from those recorded commits).
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any

from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Signal

REPO_ROOT = Path(__file__).resolve().parents[4]
G3B = REPO_ROOT / "research" / "gate3b"

FXX_STRATEGIES = G3B / "fx-crosses" / "strategies.py"
METALS_STRATEGIES = G3B / "metals" / "strategies.py"
BTC_STRATEGIES = G3B / "btc" / "strategies_btc.py"
FXM_FIXED_STRATEGIES = G3B / "fixes" / "fx-majors" / "strategies.py"


def load_module(name: str, path: Path) -> ModuleType:
    """Import a research module from its file path under a unique module name."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class SymbolFilteredStrategy(Strategy):
    """Restrict the history passed to an inner strategy to one symbol.

    Mirrors ``WarmupGatedStrategy`` in research/gate3b/fx-crosses/strategies.py (without the
    trade-start gate, which is irrelevant once shadow trading has started): the inner strategy
    picks ``next(iter(history.items()))`` and must never see the USDJPY conversion series.
    """

    def __init__(self, inner: Strategy, target_symbol: str) -> None:
        self.inner = inner
        self.target_symbol = target_symbol
        self.name = inner.name

    def params(self) -> dict[str, Any]:
        p = dict(self.inner.params())
        p["target_symbol"] = self.target_symbol
        return p

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        if self.target_symbol not in history:
            return []
        return self.inner.generate_signals(ts, {self.target_symbol: history[self.target_symbol]})


def build_nzdjpy_squeeze() -> Strategy:
    s = load_module("apexlive_research_fxx_strategies", FXX_STRATEGIES)
    inner = s.FxxVolSqueezeStrategy(pct_win=60, bo_n=10, exit_mode="fixed_2p5r", stop_atr_mult=1.5)
    return SymbolFilteredStrategy(inner, "NZDJPY")


def build_xau_t09() -> Strategy:
    m = load_module("apexlive_research_metals_strategies", METALS_STRATEGIES)
    strat: Strategy = m.T09MetalsDonchian(
        target_symbol="XAUUSD",
        channels=((20, 10),),
        exit_mode="atr_trail",
        stop_atr_mult=2.0,
    )
    return strat


def build_btc_roc() -> Strategy:
    b = load_module("apexlive_research_btc_strategies", BTC_STRATEGIES)
    strat: Strategy = b.ROCTrend(
        "H4",
        roc_d=20,
        stop_atr_mult=2.0,
        mode="long_short",
        exit_mode="trail",
        trail_k=2.5,
    )
    strat.name = "ROC_EXITS"
    return strat


def build_btc_volexp() -> Strategy:
    b = load_module("apexlive_research_btc_strategies", BTC_STRATEGIES)
    strat: Strategy = b.VolExpansionBreakout(
        "H4",
        k=1.0,
        stop_atr_mult=2.0,
        mode="long_short",
        exit_mode="time",
        time_bars=120,
    )
    strat.name = "VOLEXP_EXITS"
    return strat


def build_btc_t09_replica_stop3() -> Strategy:
    """Gate 3C component BTC_T09_H4_STOP3 (portfolio slot), from btc/strategies_btc.py."""
    b = load_module("apexlive_research_btc_strategies", BTC_STRATEGIES)
    strat: Strategy = b.T09Replica(
        "H4", channels=(20, 40, 80, 160), stop_atr_mult=3.0, mode="long_short"
    )
    strat.name = "T09"
    return strat


def build_usdjpy_orb_london() -> Strategy:
    f = load_module("apexlive_research_fxm_fixed_strategies", FXM_FIXED_STRATEGIES)
    strat: Strategy = f.FX_SessionORB(
        session_name="ORB_LONDON",
        range_start_h=7,
        range_end_h=8,
        entry_end_h=12,
        flat_h=17,
        exit_mode="time_stop",
    )
    return strat


def build_usdjpy_orb_asian() -> Strategy:
    f = load_module("apexlive_research_fxm_fixed_strategies", FXM_FIXED_STRATEGIES)
    strat: Strategy = f.FX_SessionORB(
        session_name="ORB_ASIAN",
        range_start_h=0,
        range_end_h=6,
        entry_end_h=11,
        flat_h=17,
        exit_mode="time_stop",
    )
    return strat

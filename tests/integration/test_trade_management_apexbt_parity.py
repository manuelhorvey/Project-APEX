"""Regression & parity tests for apexbt BacktestEngine + ApexBtTradeManagementHook."""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.trade_management import (
    ApexBtTradeManagementHook,
    AtrTrailRule,
    BreakEvenRule,
    CompositeTradeManagementPolicy,
    NoOpTradeManagementPolicy,
    PartialCloseRule,
    RMultipleActivation,
    TimeStopRule,
)

pd = pytest.importorskip("pandas")

HARNESS_SRC = (
    Path(__file__).resolve().parents[2] / "research" / "gate3" / "harness" / "src"
)
if str(HARNESS_SRC) not in sys.path:
    sys.path.insert(0, str(HARNESS_SRC))

from apexbt.broker import BrokerProfile, SymbolSpec  # type: ignore[import-not-found]  # noqa: E402
from apexbt.config import BacktestConfig, RiskConfig  # type: ignore[import-not-found]  # noqa: E402
from apexbt.engine import BacktestEngine  # type: ignore[import-not-found]  # noqa: E402
from apexbt.strategy import BarHistoryView, Strategy  # type: ignore[import-not-found]  # noqa: E402
from apexbt.types import Signal  # type: ignore[import-not-found]  # noqa: E402


class _OneShotLongStrategy(Strategy):  # type: ignore[misc]
    name = "oneshot_long"

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        _ = ts
        view = history.get("XAUUSD")
        if view is not None and len(view) == 5:
            return [
                Signal(
                    symbol="XAUUSD",
                    direction=1,
                    strength=1.0,
                    stop_distance=5.0,
                    target_distance=25.0,
                    tag="oneshot",
                )
            ]
        return []

    def params(self) -> dict[str, object]:
        return {"entry_bar": 5}


def _make_profile() -> BrokerProfile:
    sym = SymbolSpec(
        canonical="XAUUSD",
        broker_symbol="XAUUSDm",
        offered=True,
        contract_size=100.0,
        volume_min=0.01,
        volume_step=0.01,
        volume_max=100.0,
        tick_size=0.01,
        tick_value=1.0,
        digits=2,
        spread_typical=0.20,
        swap_long=0.0,
        swap_short=0.0,
        swap_rollover_3days="wednesday",
        stops_level=10,
        currency_base="XAU",
        currency_profit="USD",
        commission_per_lot_per_side_acct=0.0,
    )
    return BrokerProfile(
        profile_id="test_prof",
        broker="TestBroker",
        account_type="standard",
        account_currency="USD",
        account_currency_unit_factor=1.0,
        commission_per_lot_per_side_acct=0.0,
        symbol_suffix="m",
        symbols={"XAUUSD": sym},
    )


def _make_trending_then_reversing_df() -> object:
    t0 = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
    rows = []
    # Bars 0..4 flat around 2000; bar 5 enters LONG ~2000, SL=1995, TP=2025
    # Bars 6..15 rally to 2014 (+2.8R), then pull back to 2001 (would NOT hit 1995 SL,
    # WILL hit BE/trailing stop!)
    closes = (
        [2000.0] * 6
        + [
            2003.0,
            2006.0,
            2009.0,
            2012.0,
            2014.0,
            2013.0,
            2010.0,
            2005.0,
            2001.0,
            1999.0,
        ]
        + [1998.0] * 10
    )
    for i, c in enumerate(closes):
        ts = t0 + timedelta(hours=4 * i)
        o = closes[i - 1] if i > 0 else c
        hi = max(o, c) + 1.0
        lo = min(o, c) - 1.0
        rows.append(
            {
                "ts": ts,
                "open": o,
                "high": hi,
                "low": lo,
                "close": c,
                "volume": 1000.0,
                "spread": 0.20,
            }
        )
    idx = pd.DatetimeIndex([t0 + timedelta(hours=4 * i) for i in range(len(closes))])
    return pd.DataFrame(rows, index=idx)


@pytest.mark.integration
def test_apexbt_default_off_reproduces_baseline_bit_for_bit() -> None:
    """Default trade_management_hook=None reproduces baseline results bit-for-bit."""
    df = _make_trending_then_reversing_df()
    prof = _make_profile()
    cfg = BacktestConfig(risk=RiskConfig(initial_equity_usd=5000.0))
    eng = BacktestEngine(prof, cfg)

    res_default = eng.run({"XAUUSD": df}, _OneShotLongStrategy(), run_id="r1")
    res_explicit_none = eng.run(
        {"XAUUSD": df},
        _OneShotLongStrategy(),
        run_id="r1",
        trade_management_hook=None,
    )
    res_noop = eng.run(
        {"XAUUSD": df},
        _OneShotLongStrategy(),
        run_id="r1",
        trade_management_hook=ApexBtTradeManagementHook(NoOpTradeManagementPolicy()),
    )

    assert res_default.trades == res_explicit_none.trades == res_noop.trades
    assert (
        res_default.equity_curve
        == res_explicit_none.equity_curve
        == res_noop.equity_curve
    )
    assert res_default.metrics == res_explicit_none.metrics == res_noop.metrics


@pytest.mark.integration
def test_apexbt_hook_executes_same_policy_causally() -> None:
    """Same CompositeTradeManagementPolicy runs in apexbt causally."""
    df = _make_trending_then_reversing_df()
    prof = _make_profile()
    cfg = BacktestConfig(risk=RiskConfig(initial_equity_usd=5000.0))
    eng = BacktestEngine(prof, cfg)

    policy = CompositeTradeManagementPolicy(
        policy_id="bt-parity",
        policy_version="1.0.0",
        rules=(
            BreakEvenRule(
                activation=RMultipleActivation(min_r=1.0), cost_buffered=True
            ),
            AtrTrailRule(atr_mult=1.5),
            PartialCloseRule(
                activation=RMultipleActivation(min_r=1.5), close_fraction=0.5
            ),
            TimeStopRule(max_bars=18),
        ),
    )
    hook = ApexBtTradeManagementHook(policy)
    res = eng.run(
        {"XAUUSD": df},
        _OneShotLongStrategy(),
        run_id="r-tm",
        trade_management_hook=hook,
    )
    assert len(hook.applied_proposals) >= 1
    assert len(res.trades) >= 1

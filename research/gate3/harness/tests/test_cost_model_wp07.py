"""WP-07 cost-model fixes: price basis (bid-only data), seven-day swap, median live spreads."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from apexbt.broker import BrokerProfile, load_profile
from apexbt.config import (
    BacktestConfig,
    CostConfig,
    ResearchOverrides,
    RiskConfig,
    SwapRateConfig,
    histdata_cost_config,
    with_price_basis,
)
from apexbt.costs import (
    apply_entry_fill_price,
    apply_exit_fill_price,
    daily_swap_usd,
    effective_spread_price,
    quote_offsets,
    trigger_offset,
)
from apexbt.data import default_profiles_dir
from apexbt.engine import BacktestEngine
from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Side, Signal

PROFILES_DIR = default_profiles_dir()
OV = ResearchOverrides(volume_step_fallback=0.01)
SPREAD = 0.0002


def _profile(name: str = "exness-standard-cent.json") -> BrokerProfile:
    return load_profile(PROFILES_DIR / name, overrides=OV)


class _Once(Strategy):
    """Emit one entry signal on the bar with index ``at`` and optionally exit later."""

    name = "ONCE"

    def __init__(
        self,
        symbol: str,
        direction: int,
        stop: float,
        at: int = 0,
        exit_at: int | None = None,
        target: float | None = None,
    ) -> None:
        self.symbol = symbol
        self.direction = direction
        self.stop = stop
        self.at = at
        self.exit_at = exit_at
        self.target = target

    def generate_signals(self, ts: datetime, history: dict[str, BarHistoryView]) -> list[Signal]:
        n = len(history[self.symbol]) - 1
        if n == self.at:
            return [
                Signal(
                    symbol=self.symbol,
                    direction=self.direction,
                    stop_distance=self.stop,
                    target_distance=self.target,
                )
            ]
        if self.exit_at is not None and n == self.exit_at:
            return [Signal(symbol=self.symbol, direction=0)]
        return []


def _bars(rows: list[tuple[float, float, float, float]], spread: float = SPREAD) -> pd.DataFrame:
    t0 = datetime(2025, 3, 3, 0, 0, tzinfo=UTC)  # Monday
    out = []
    for i, (o, h, lo, c) in enumerate(rows):
        out.append(
            {
                "ts": t0 + timedelta(days=i),
                "open": o,
                "high": h,
                "low": lo,
                "close": c,
                "volume": 0.0,
                "spread": spread,
            }
        )
    df = pd.DataFrame(out)
    df["ts"] = pd.to_datetime(df["ts"], utc=True).astype("datetime64[ns, UTC]")
    return df


def _cfg(basis: str) -> BacktestConfig:
    return BacktestConfig(
        risk=RiskConfig(include_costs_in_risk_budget=False),
        costs=CostConfig(price_basis=basis, default_slippage_spread_frac=0.0),
    )


# ---------------------------------------------------------------------------------------------
# (a) price basis
# ---------------------------------------------------------------------------------------------
def test_quote_offsets_and_fill_prices_by_basis() -> None:
    s = 0.0002
    assert quote_offsets("mid", s) == pytest.approx((-0.0001, 0.0001))
    assert quote_offsets("bid", s) == pytest.approx((0.0, 0.0002))
    assert quote_offsets("ask", s) == pytest.approx((-0.0002, 0.0))
    # Legacy mid: half spread each side
    assert apply_entry_fill_price(Side.LONG, 1.1, s, 0.0) == pytest.approx(1.1001)
    assert apply_exit_fill_price(Side.SHORT, 1.1, s, 0.0) == pytest.approx(1.1001)
    # Bid bars: long entry and short exit pay the ask = bid + spread; sells fill at bid
    assert apply_entry_fill_price(Side.LONG, 1.1, s, 0.0, "bid") == pytest.approx(1.1002)
    assert apply_entry_fill_price(Side.SHORT, 1.1, s, 0.0, "bid") == pytest.approx(1.1000)
    assert apply_exit_fill_price(Side.LONG, 1.1, s, 0.0, "bid") == pytest.approx(1.1000)
    assert apply_exit_fill_price(Side.SHORT, 1.1, s, 0.0, "bid") == pytest.approx(1.1002)
    # Ask bars: mirror
    assert apply_entry_fill_price(Side.SHORT, 1.1, s, 0.0, "ask") == pytest.approx(1.0998)
    assert apply_exit_fill_price(Side.LONG, 1.1, s, 0.0, "ask") == pytest.approx(1.0998)
    # Round-trip spread cost is one spread under every basis
    for basis in ("mid", "bid", "ask"):
        for side, other in ((Side.LONG, Side.LONG), (Side.SHORT, Side.SHORT)):
            e = apply_entry_fill_price(side, 1.1, s, 0.0, basis)
            x = apply_exit_fill_price(other, 1.1, s, 0.0, basis)
            rt = (e - x) if side == Side.LONG else (x - e)
            assert rt == pytest.approx(s), basis
    assert trigger_offset(Side.SHORT, "bid", s) == pytest.approx(s)
    assert trigger_offset(Side.LONG, "bid", s) == 0.0
    assert trigger_offset(Side.SHORT, "mid", s) == 0.0
    assert trigger_offset(Side.LONG, "ask", s) == pytest.approx(-s)
    with pytest.raises(ValueError):
        quote_offsets("last", s)


def test_histdata_default_basis_is_bid_and_global_default_is_legacy_mid() -> None:
    assert CostConfig().price_basis == "mid"
    assert histdata_cost_config().price_basis == "bid"
    cfg = with_price_basis(CostConfig(), "bid", symbols=("EURUSD",))
    assert cfg.price_basis == "mid" and cfg.price_basis_by_symbol == {"EURUSD": "bid"}
    with pytest.raises(ValueError):
        with_price_basis(CostConfig(), "last")


def test_short_stop_triggers_on_ask_with_bid_bars() -> None:
    # Short entered at bar 1 open (bid 1.1000), stop distance 0.0050 -> stop 1.1050.
    # Bar 2 bid high 1.1048: legacy stop (1.1049) and bid stop (1.1050) not reached on bid,
    # but ask = 1.1050 reaches the bid-basis stop.
    rows = [
        (1.1000, 1.1005, 1.0995, 1.1000),
        (1.1000, 1.1005, 1.0995, 1.1000),
        (1.1000, 1.1048, 1.0995, 1.1000),
        (1.1000, 1.1005, 1.0995, 1.1000),
    ]
    data = {"EURUSD": _bars(rows)}
    legacy = BacktestEngine(_profile(), _cfg("mid")).run(data, _Once("EURUSD", -1, 0.0050))
    assert legacy.trades == []  # bid-as-mid misses the stop
    bid = BacktestEngine(_profile(), _cfg("bid")).run(data, _Once("EURUSD", -1, 0.0050))
    assert len(bid.trades) == 1
    t = bid.trades[0]
    assert t.exit_reason == "stop"
    assert t.entry_price == pytest.approx(1.1000)  # short sells at bid
    assert t.stop_price == pytest.approx(1.1050)
    assert t.exit_price == pytest.approx(1.1050)  # bought back at the stop (ask level)


def test_short_stop_not_triggered_when_ask_below_stop() -> None:
    rows = [
        (1.1000, 1.1005, 1.0995, 1.1000),
        (1.1000, 1.1005, 1.0995, 1.1000),
        (1.1000, 1.1047, 1.0995, 1.1000),  # ask 1.1049 < 1.1050
        (1.1000, 1.1005, 1.0995, 1.1000),
    ]
    bid = BacktestEngine(_profile(), _cfg("bid")).run(
        {"EURUSD": _bars(rows)}, _Once("EURUSD", -1, 0.0050)
    )
    assert bid.trades == []


def test_long_entry_pays_ask_and_long_stop_triggers_on_bid() -> None:
    rows = [
        (1.1000, 1.1005, 1.0995, 1.1000),
        (1.1000, 1.1005, 1.0995, 1.1000),
        (1.1000, 1.1005, 1.0995, 1.1000),
        (1.1000, 1.1005, 1.0995, 1.1000),
    ]
    data = {"EURUSD": _bars(rows)}
    bid = BacktestEngine(_profile(), _cfg("bid")).run(data, _Once("EURUSD", 1, 0.0050, exit_at=2))
    legacy = BacktestEngine(_profile(), _cfg("mid")).run(
        data, _Once("EURUSD", 1, 0.0050, exit_at=2)
    )
    assert bid.trades[0].entry_price == pytest.approx(1.1000 + SPREAD)
    assert bid.trades[0].exit_price == pytest.approx(1.1000)  # long exits at bid
    # Same round-trip spread cost as legacy: net PnL identical for a flat signal exit
    assert bid.trades[0].net_pnl_usd == pytest.approx(legacy.trades[0].net_pnl_usd)
    assert bid.trades[0].spread_slippage_cost_usd == pytest.approx(
        legacy.trades[0].spread_slippage_cost_usd
    )

    # Long stop: entry 1.1002, stop 1.0952. Bid low 1.0951 hits it; fill at the stop on bid.
    rows2 = [
        (1.1000, 1.1005, 1.0995, 1.1000),
        (1.1000, 1.1005, 1.0995, 1.1000),
        (1.1000, 1.1005, 1.0951, 1.1000),
        (1.1000, 1.1005, 1.0995, 1.1000),
    ]
    res = BacktestEngine(_profile(), _cfg("bid")).run(
        {"EURUSD": _bars(rows2)}, _Once("EURUSD", 1, 0.0050)
    )
    assert res.trades[0].exit_reason == "stop"
    assert res.trades[0].exit_price == pytest.approx(1.0952)


def test_short_target_triggers_on_ask_with_bid_bars() -> None:
    # Short entry 1.1000, target distance 0.0125 -> target 1.0875 (ask level).
    # Bid low 1.0874 -> ask low 1.0876 > 1.0875: not reached on ask. Bid low 1.0873 -> ask 1.0875.
    base = [(1.1000, 1.1005, 1.0995, 1.1000)] * 2
    tail = [(1.1000, 1.1005, 1.0995, 1.1000)]
    miss = BacktestEngine(_profile(), _cfg("bid")).run(
        {"EURUSD": _bars([*base, (1.1000, 1.1005, 1.0874, 1.0950), *tail])},
        _Once("EURUSD", -1, 0.0050, target=0.0125),
    )
    assert miss.trades == []
    hit = BacktestEngine(_profile(), _cfg("bid")).run(
        {"EURUSD": _bars([*base, (1.1000, 1.1005, 1.0873, 1.0950), *tail])},
        _Once("EURUSD", -1, 0.0050, target=0.0125),
    )
    assert hit.trades[0].exit_reason == "target"
    assert hit.trades[0].exit_price == pytest.approx(1.0875)


def test_short_gap_stop_fills_at_ask_open_with_bid_bars() -> None:
    rows = [
        (1.1000, 1.1005, 1.0995, 1.1000),
        (1.1000, 1.1005, 1.0995, 1.1000),
        (1.1080, 1.1085, 1.1075, 1.1080),  # opens above the 1.1050 stop
        (1.1080, 1.1085, 1.1075, 1.1080),
    ]
    res = BacktestEngine(_profile(), _cfg("bid")).run(
        {"EURUSD": _bars(rows)}, _Once("EURUSD", -1, 0.0050)
    )
    assert res.trades[0].exit_reason in ("stop", "stop_gap")
    assert res.trades[0].exit_price == pytest.approx(1.1080 + SPREAD)


# ---------------------------------------------------------------------------------------------
# (b) seven-day swap
# ---------------------------------------------------------------------------------------------
def test_seven_day_symbols_detected_from_profiles() -> None:
    for name in (
        "exness-standard-cent.json",
        "exness-standard.json",
        "exness-pro.json",
        "icmarkets-standard.json",
    ):
        prof = _profile(name)
        btc = prof.get_symbol("BTCUSD")
        eur = prof.get_symbol("EURUSD")
        assert btc is not None and btc.trades_7_days, name
        assert eur is not None and not eur.trades_7_days, name


def test_triple_swap_not_applied_to_seven_day_btc() -> None:
    cent = _profile()
    cfg = CostConfig(
        swaps={
            "BTCUSD": SwapRateConfig(mode="rate_diff", broker_markup_annual=0.15),
            "EURUSD": SwapRateConfig(mode="fixed_points", long_points_per_day=-0.00005),
        }
    )
    fri = datetime(2025, 3, 7, 22, 0, tzinfo=UTC)
    thu = datetime(2025, 3, 6, 22, 0, tzinfo=UTC)
    wed = datetime(2025, 3, 5, 22, 0, tzinfo=UTC)
    val = 1.0
    btc_thu = daily_swap_usd("BTCUSD", Side.LONG, 1.0, 50000.0, val, thu, cent, cfg)
    btc_fri = daily_swap_usd("BTCUSD", Side.LONG, 1.0, 50000.0, val, fri, cent, cfg)
    assert btc_fri == pytest.approx(btc_thu)  # profile says Friday triple, but BTC trades 7 days
    # FX keeps its Wednesday triple
    eur_tue = daily_swap_usd(
        "EURUSD", Side.LONG, 1.0, 1.1, 100000.0, thu - timedelta(days=2), cent, cfg
    )
    eur_wed = daily_swap_usd("EURUSD", Side.LONG, 1.0, 1.1, 100000.0, wed, cent, cfg)
    assert eur_wed == pytest.approx(3.0 * eur_tue)
    # Explicit override can force legacy behaviour
    legacy = CostConfig(swaps=cfg.swaps, seven_day_swap_symbols=())
    assert daily_swap_usd("BTCUSD", Side.LONG, 1.0, 50000.0, val, fri, cent, legacy) == (
        pytest.approx(3.0 * btc_thu)
    )


def test_btc_week_of_rollovers_charges_seven_days() -> None:
    cent = _profile()
    cfg = CostConfig(swaps={"BTCUSD": SwapRateConfig(mode="rate_diff", broker_markup_annual=0.15)})
    start = datetime(2025, 3, 3, 22, 0, tzinfo=UTC)  # Monday
    one_day = abs(daily_swap_usd("BTCUSD", Side.LONG, 1.0, 50000.0, 1.0, start, cent, cfg))
    total = sum(
        abs(
            daily_swap_usd(
                "BTCUSD", Side.LONG, 1.0, 50000.0, 1.0, start + timedelta(days=i), cent, cfg
            )
        )
        for i in range(7)
    )
    assert total == pytest.approx(7.0 * one_day)


# ---------------------------------------------------------------------------------------------
# (c) median live spreads
# ---------------------------------------------------------------------------------------------
def test_median_live_spread_source() -> None:
    pro = _profile("exness-pro.json")
    eur = pro.get_symbol("EURUSD")
    assert eur is not None and eur.spread_observed_median == pytest.approx(0.00006)
    legacy = CostConfig()
    live = CostConfig(spread_source="median_live")
    assert effective_spread_price("EURUSD", None, pro, legacy) == pytest.approx(0.00010)
    assert effective_spread_price("EURUSD", None, pro, live) == pytest.approx(0.00006)
    assert effective_spread_price(
        "EURUSD", None, pro, CostConfig(spread_source="median_live", spread_stress_mult=2.0)
    ) == pytest.approx(0.00012)
    # A bar spread still takes priority
    assert effective_spread_price("EURUSD", 0.0003, pro, live) == pytest.approx(0.0003)
    # Profiles without live observations fall back to the legacy order
    cent = _profile()
    assert effective_spread_price("EURUSD", None, cent, live) == pytest.approx(
        effective_spread_price("EURUSD", None, cent, legacy)
    )

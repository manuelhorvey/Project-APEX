"""Unit, parity, and failure-mode tests for apex.simulation (WP-10)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from apex.brokers import SymbolSpec
from apex.domain import (
    AssetClass,
    Bar,
    BrokerError,
    Instrument,
    Order,
    OrderStatus,
    OrderType,
    Position,
    Side,
    Timeframe,
)
from apex.simulation import (
    FixedLatencyModel,
    InstrumentSimSpec,
    LocalSimulatedBrokerAdapter,
    LogNormalLatencyModel,
    PriceBasis,
    RealisticExecutionSimulator,
    SimulationConfig,
    SpreadSlippageModel,
    SwapCalculator,
    SwapRateSpec,
    apply_entry_fill_price,
    apply_exit_fill_price,
    is_weekend_bar,
    is_weekend_gap,
    quote_offsets,
    stop_or_target_fill_price,
    trigger_offset,
)

WED = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)  # Wednesday
SAT = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)  # Saturday


def _bar(
    symbol: str = "XAUUSD",
    ts: datetime = WED,
    open_: float = 2650.0,
    high: float = 2655.0,
    low: float = 2645.0,
    close: float = 2652.0,
    spread: float | None = 0.20,
) -> Bar:
    return Bar(
        symbol=symbol,
        timeframe=Timeframe.H4,
        timestamp=ts,
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=100.0,
        spread=spread,
    )


def _order(
    symbol: str = "XAUUSD",
    side: Side = Side.LONG,
    lots: float = 0.10,
    order_type: OrderType = OrderType.MARKET,
    stop: float | None = 2630.0,
    target: float | None = 2700.0,
) -> Order:
    return Order(
        order_id="sim-ord-1",
        intent_id="int-1",
        risk_decision_id="dec-1",
        symbol=symbol,
        side=side,
        order_type=order_type,
        lots=lots,
        status=OrderStatus.PENDING,
        created_at=WED,
        stop_price=stop,
        target_price=target,
    )


@pytest.mark.unit
def test_price_basis_parity_with_apexbt_costs() -> None:
    # MID: (-s/2, +s/2); BID: (0, +s); ASK: (-s, 0)
    assert quote_offsets(PriceBasis.MID, 0.20) == pytest.approx((-0.10, 0.10))
    assert quote_offsets(PriceBasis.BID, 0.20) == pytest.approx((0.0, 0.20))
    assert quote_offsets(PriceBasis.ASK, 0.20) == pytest.approx((-0.20, 0.0))

    # BID basis: LONG buys at open + spread + slip; SHORT sells at open - slip
    assert apply_entry_fill_price(
        Side.LONG, 100.0, 0.20, 0.05, PriceBasis.BID
    ) == pytest.approx(100.25)
    assert apply_entry_fill_price(
        Side.SHORT, 100.0, 0.20, 0.05, PriceBasis.BID
    ) == pytest.approx(99.95)
    assert apply_exit_fill_price(
        Side.LONG, 100.0, 0.20, 0.05, PriceBasis.BID
    ) == pytest.approx(99.95)
    assert apply_exit_fill_price(
        Side.SHORT, 100.0, 0.20, 0.05, PriceBasis.BID
    ) == pytest.approx(100.25)
    assert stop_or_target_fill_price(
        Side.LONG, 99.0, 0.20, 0.05, PriceBasis.BID
    ) == pytest.approx(98.95)
    assert stop_or_target_fill_price(
        Side.SHORT, 101.0, 0.20, 0.05, PriceBasis.MID
    ) == pytest.approx(101.15)
    assert trigger_offset(Side.LONG, PriceBasis.BID, 0.20) == pytest.approx(0.0)
    assert trigger_offset(Side.SHORT, PriceBasis.BID, 0.20) == pytest.approx(0.20)
    assert trigger_offset(Side.SHORT, PriceBasis.MID, 0.20) == pytest.approx(0.0)


@pytest.mark.unit
def test_simulator_determinism_spread_resolution_and_partial_fills() -> None:
    spec = InstrumentSimSpec(
        symbol="XAUUSD",
        pip_size=0.01,
        point_size=0.01,
        contract_size=1.0,
        min_lot=0.01,
        lot_step=0.01,
        typical_spread=0.25,
        commission_per_lot_per_side_usd=0.0,
        val_per_price_per_lot_usd=1.0,
        price_basis=PriceBasis.BID,
        max_fill_lots_per_bar=0.04,
    )
    bars = [
        _bar(ts=WED, spread=0.20),
        _bar(
            ts=WED + timedelta(hours=4),
            open_=2651.0,
            high=2656.0,
            low=2649.0,
            close=2654.0,
            spread=0.0,
        ),
        _bar(
            ts=WED + timedelta(hours=8),
            open_=2654.0,
            high=2658.0,
            low=2652.0,
            close=2655.0,
            spread=None,
        ),
    ]
    cfg = SimulationConfig(seed=123, base_latency_ms=40.0, partial_fill_enabled=True)
    sim1 = RealisticExecutionSimulator(cfg, specs={"XAUUSD": spec})
    sim2 = RealisticExecutionSimulator(cfg, specs={"XAUUSD": spec})

    res1 = sim1.simulate_order(_order(lots=0.10), bars)
    res2 = sim2.simulate_order(_order(lots=0.10), bars)

    assert res1 == res2  # deterministic seed!
    assert res1.order.status is OrderStatus.FILLED
    assert len(res1.fills) == 3  # 0.04 + 0.04 + 0.02
    assert [f.lots for f in res1.fills] == pytest.approx([0.04, 0.04, 0.02])
    # Bar 0 used bar.spread=0.20; bar 1 (spread=0.0) fell back to typical_spread=0.25
    assert sim1.effective_spread(bars[0], spec) == pytest.approx(0.20)
    assert sim1.effective_spread(bars[1], spec) == pytest.approx(0.25)
    assert sim1.effective_spread(bars[2], spec) == pytest.approx(0.25)


@pytest.mark.failure
def test_simulator_rejections_min_lot_stops_level_market_closed_and_stochastic() -> (
    None
):
    fx_spec = InstrumentSimSpec(
        symbol="USDJPY",
        pip_size=0.01,
        point_size=0.001,
        min_lot=0.01,
        lot_step=0.01,
        max_lot=5.0,
        stops_level_points=50,  # 0.05 price units
        typical_spread=0.012,
        trades_7_days=False,
        price_basis=PriceBasis.BID,
    )
    btc_spec = InstrumentSimSpec(
        symbol="BTCUSD",
        pip_size=0.1,
        point_size=0.01,
        min_lot=0.01,
        lot_step=0.01,
        typical_spread=20.0,
        trades_7_days=True,
        price_basis=PriceBasis.BID,
    )
    sim = RealisticExecutionSimulator(
        SimulationConfig(seed=7, base_latency_ms=25.0),
        specs={"USDJPY": fx_spec, "BTCUSD": btc_spec},
    )

    # Empty bars -> market_closed
    r_empty = sim.simulate_order(_order(symbol="USDJPY"), ())
    assert r_empty.order.status is OrderStatus.REJECTED
    assert r_empty.rejected_reason == "market_closed:no_bars"

    # Below min_lot
    r_min = sim.simulate_order(
        _order(symbol="USDJPY", lots=0.005, stop=150.0, target=160.0),
        [_bar(symbol="USDJPY", open_=155.0, high=156.0, low=154.0, close=155.5)],
    )
    assert r_min.order.status is OrderStatus.REJECTED
    assert r_min.rejected_reason is not None and r_min.rejected_reason.startswith(
        "min_lot:"
    )

    # Above max_lot
    r_max = sim.simulate_order(
        _order(symbol="USDJPY", lots=10.0, stop=150.0, target=160.0),
        [_bar(symbol="USDJPY", open_=155.0, high=156.0, low=154.0, close=155.5)],
    )
    assert r_max.order.status is OrderStatus.REJECTED
    assert r_max.rejected_reason is not None and r_max.rejected_reason.startswith(
        "max_lot:"
    )

    # Invalid lot_step
    r_step = sim.simulate_order(
        _order(symbol="USDJPY", lots=0.015, stop=150.0, target=160.0),
        [_bar(symbol="USDJPY", open_=155.0, high=156.0, low=154.0, close=155.5)],
    )
    assert r_step.order.status is OrderStatus.REJECTED
    assert r_step.rejected_reason is not None and r_step.rejected_reason.startswith(
        "lot_step:"
    )

    # Stops level too close
    r_stops = sim.simulate_order(
        _order(symbol="USDJPY", lots=0.05, stop=155.00, target=160.0),
        [
            _bar(
                symbol="USDJPY",
                open_=155.0,
                high=156.0,
                low=154.0,
                close=155.5,
                spread=0.01,
            )
        ],
    )
    assert r_stops.order.status is OrderStatus.REJECTED
    assert r_stops.rejected_reason is not None and r_stops.rejected_reason.startswith(
        "stops_level:"
    )

    # Weekend market_closed for FX, but 7-day BTCUSD fills on Saturday!
    r_wknd_fx = sim.simulate_order(
        _order(symbol="USDJPY", lots=0.05, stop=150.0, target=160.0),
        [
            _bar(
                symbol="USDJPY", ts=SAT, open_=155.0, high=156.0, low=154.0, close=155.5
            )
        ],
    )
    assert r_wknd_fx.order.status is OrderStatus.REJECTED
    assert r_wknd_fx.rejected_reason == "market_closed:weekend"

    r_wknd_btc = sim.simulate_order(
        _order(symbol="BTCUSD", lots=0.05, stop=90_000.0, target=100_000.0),
        [
            _bar(
                symbol="BTCUSD",
                ts=SAT,
                open_=95_000.0,
                high=95_500.0,
                low=94_500.0,
                close=95_200.0,
            )
        ],
    )
    assert r_wknd_btc.order.status is OrderStatus.FILLED

    # Stochastic reject_rate = 1.0 always rejects
    sim_rej = RealisticExecutionSimulator(
        SimulationConfig(seed=1, reject_rate=1.0),
        specs={"BTCUSD": btc_spec},
    )
    r_stoch = sim_rej.simulate_order(
        _order(symbol="BTCUSD", lots=0.05, stop=90_000.0, target=100_000.0),
        [
            _bar(
                symbol="BTCUSD",
                open_=95_000.0,
                high=95_500.0,
                low=94_500.0,
                close=95_200.0,
            )
        ],
    )
    assert r_stoch.order.status is OrderStatus.REJECTED
    assert r_stoch.rejected_reason == "broker_rejected:stochastic"


@pytest.mark.unit
def test_swap_calculator_7day_no_triple_swap_and_fx_triple_swap() -> None:
    calc = SwapCalculator()
    fx_spec = InstrumentSimSpec(
        symbol="NZDJPY",
        point_size=0.001,
        val_per_price_per_lot_usd=650.0,
        trades_7_days=False,
        triple_swap_weekday=2,  # Wednesday
        swap=SwapRateSpec(
            mode="points", long_points_per_day=-10.0, short_points_per_day=2.0
        ),
    )
    btc_spec = InstrumentSimSpec(
        symbol="BTCUSD",
        point_size=0.01,
        val_per_price_per_lot_usd=1.0,
        trades_7_days=True,
        triple_swap_weekday=2,
        swap=SwapRateSpec(
            mode="rate_diff",
            base_rate_annual=0.0,
            quote_rate_annual=0.0,
            broker_markup_annual=0.10,
        ),
    )

    thu = WED + timedelta(days=1)
    # FX Wednesday is 3x Thursday
    fx_wed = calc.daily_swap_usd(
        spec=fx_spec, side=Side.LONG, lots=0.1, mid_price=90.0, rollover_ts=WED
    )
    fx_thu = calc.daily_swap_usd(
        spec=fx_spec, side=Side.LONG, lots=0.1, mid_price=90.0, rollover_ts=thu
    )
    assert fx_wed == pytest.approx(3.0 * fx_thu)

    # 7-day BTCUSD Wednesday is 1x Thursday (NO triple swap!)
    btc_wed = calc.daily_swap_usd(
        spec=btc_spec, side=Side.LONG, lots=0.1, mid_price=95_000.0, rollover_ts=WED
    )
    btc_thu = calc.daily_swap_usd(
        spec=btc_spec, side=Side.LONG, lots=0.1, mid_price=95_000.0, rollover_ts=thu
    )
    assert btc_wed == pytest.approx(btc_thu)
    assert btc_wed < 0.0

    # Simulator overnight swap aggregation across 3 days
    sim = RealisticExecutionSimulator(specs={"BTCUSD": btc_spec})
    pos = Position("p1", "T09", "BTCUSD", Side.LONG, 0.1, 95_000.0, WED, 90_000.0)
    day_bars = [
        _bar(
            symbol="BTCUSD",
            ts=WED + timedelta(days=d),
            open_=95_000.0,
            high=96_000.0,
            low=94_000.0,
            close=95_000.0,
        )
        for d in range(4)
    ]
    total_swap = sim.simulate_overnight_swaps(pos, day_bars)
    assert total_swap == pytest.approx(3.0 * btc_thu)


@pytest.mark.unit
def test_limit_stop_orders_latency_slippage_and_local_sim_broker() -> None:
    inst = Instrument("XAUUSD", AssetClass.METAL, "XAU", "USD", 0.01, 1.0, 0.01, 0.01)
    sym_spec = SymbolSpec("XAUUSD", "XAUUSDc", inst, typical_spread_pips=25.0)
    sim_spec = InstrumentSimSpec.from_symbol_spec(sym_spec)
    assert sim_spec.typical_spread == pytest.approx(0.25)

    assert is_weekend_bar(SAT) is True
    assert is_weekend_bar(WED) is False
    assert is_weekend_gap(WED, WED + timedelta(days=4)) is True
    assert is_weekend_gap(WED, WED + timedelta(hours=4)) is False

    slip = SpreadSlippageModel(seed=5, spread_fraction=0.25, jitter_fraction=0.1)
    lat_fixed = FixedLatencyModel(30.0)
    lat_log = LogNormalLatencyModel(base_latency_ms=50.0, sigma=0.2, seed=5)
    assert lat_fixed.sample_latency_ms(_order()) == pytest.approx(30.0)
    assert 1.0 <= lat_log.sample_latency_ms(_order()) <= 2000.0

    sim = RealisticExecutionSimulator(
        SimulationConfig(seed=5, base_latency_ms=30.0),
        specs={"XAUUSD": sim_spec},
        slippage_model=slip,
        latency_model=lat_fixed,
    )
    broker = LocalSimulatedBrokerAdapter(sim, initial_equity_usd=500.0)
    broker.set_market_bars(
        "XAUUSD", [_bar(open_=2650.0, high=2655.0, low=2645.0, close=2652.0)]
    )

    # Unfilled resting LIMIT order can be cancelled
    lim_ord = _order(order_type=OrderType.LIMIT, target=2600.0, stop=2580.0)
    res_lim = broker.submit_order(lim_ord)
    assert res_lim.status is OrderStatus.SUBMITTED
    assert len(broker.fetch_open_orders()) == 1
    cancelled = broker.cancel_order(lim_ord.order_id)
    assert cancelled.status is OrderStatus.CANCELLED

    # Market order fills and opens position
    mkt_ord = replace(_order(lots=0.10), order_id="mkt-1")
    filled = broker.submit_order(mkt_ord)
    assert filled.status is OrderStatus.FILLED
    assert len(broker.fetch_fills("mkt-1")) == 1
    assert len(broker.fetch_open_positions()) == 1
    assert broker.last_simulation_result("mkt-1") is not None

    # Cancelling a filled or unknown order raises BrokerError
    with pytest.raises(BrokerError):
        broker.cancel_order("mkt-1")
    with pytest.raises(BrokerError):
        broker.cancel_order("does-not-exist")


@pytest.mark.unit
def test_simulator_stop_and_limit_triggers_and_broker_position_ops() -> None:
    sim = RealisticExecutionSimulator(SimulationConfig(seed=9, base_latency_ms=20.0))
    spec = InstrumentSimSpec(
        symbol="EURUSD",
        pip_size=0.0001,
        point_size=0.00001,
        min_lot=0.01,
        lot_step=0.01,
        typical_spread=0.00012,
        val_per_price_per_lot_usd=100_000.0,
        price_basis=PriceBasis.BID,
    )
    sim.register_spec(spec)
    bar = _bar(
        symbol="EURUSD",
        open_=1.1000,
        high=1.1050,
        low=1.0950,
        close=1.1020,
        spread=0.0001,
    )

    # Buy LIMIT triggered when low + spread <= target
    buy_lim = _order(
        symbol="EURUSD",
        side=Side.LONG,
        order_type=OrderType.LIMIT,
        target=1.0980,
        stop=1.0900,
    )
    assert sim.simulate_order(buy_lim, [bar]).order.status is OrderStatus.FILLED

    # Sell LIMIT triggered when high >= target
    sell_lim = _order(
        symbol="EURUSD",
        side=Side.SHORT,
        order_type=OrderType.LIMIT,
        target=1.1040,
        stop=1.1100,
    )
    assert sim.simulate_order(sell_lim, [bar]).order.status is OrderStatus.FILLED

    # Buy STOP triggered when high + spread >= stop_price
    buy_stop = _order(
        symbol="EURUSD",
        side=Side.LONG,
        order_type=OrderType.STOP,
        stop=1.1030,
        target=1.1100,
    )
    assert sim.simulate_order(buy_stop, [bar]).order.status is OrderStatus.FILLED

    # Sell STOP triggered when low <= stop_price
    sell_stop = _order(
        symbol="EURUSD",
        side=Side.SHORT,
        order_type=OrderType.STOP,
        stop=1.0970,
        target=1.0900,
    )
    assert sim.simulate_order(sell_stop, [bar]).order.status is OrderStatus.FILLED

    # LocalSimulatedBrokerAdapter scale, reduce, flip, close
    broker = LocalSimulatedBrokerAdapter(sim, initial_equity_usd=500.0)
    broker.set_market_bars("EURUSD", [bar])
    broker.submit_order(
        replace(_order(symbol="EURUSD", side=Side.LONG, lots=0.05), order_id="e1")
    )
    broker.submit_order(
        replace(_order(symbol="EURUSD", side=Side.LONG, lots=0.05), order_id="e2")
    )
    assert broker.fetch_open_positions()[0].lots == pytest.approx(0.10)
    broker.submit_order(
        replace(_order(symbol="EURUSD", side=Side.SHORT, lots=0.04), order_id="e3")
    )
    assert broker.fetch_open_positions()[0].lots == pytest.approx(0.06)
    broker.submit_order(
        replace(_order(symbol="EURUSD", side=Side.SHORT, lots=0.10), order_id="e4")
    )
    assert broker.fetch_open_positions()[0].side is Side.SHORT
    assert broker.fetch_open_positions()[0].lots == pytest.approx(0.04)
    broker.submit_order(
        replace(_order(symbol="EURUSD", side=Side.LONG, lots=0.04), order_id="e5")
    )
    assert broker.fetch_open_positions() == ()


@pytest.mark.failure
def test_model_validation_errors() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        SpreadSlippageModel(spread_fraction=-0.1)
    with pytest.raises(ValueError, match="non-negative"):
        FixedLatencyModel(-1.0)
    with pytest.raises(ValueError, match="strictly positive"):
        LogNormalLatencyModel(base_latency_ms=0.0)
    with pytest.raises(ValueError, match="non-negative"):
        LogNormalLatencyModel(base_latency_ms=10.0, sigma=-0.1)

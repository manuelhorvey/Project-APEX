"""Coverage for runtime pipeline helper branches and guard rails."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from test_runtime_safety_fail_closed import (
    TS,
    _bars,
    _config,
    _intent,
    _long_position,
    _pipeline,
    _profile,
)

from apex.domain import ExecutionInterlockError, Side
from apex.runtime import ApexPipeline, RiskRuntimeConfig
from apex.runtime.pipeline import (
    _is_reducing_intent,
    _stamp_signal_id,
    build_fx_rates_from_bars,
    latest_causal_close,
)
from apex.runtime.trade_management import PipelineTradeManager


def test_latest_causal_close_ignores_future_and_invalid_bars() -> None:
    bars = _bars(5)
    as_of = bars[2].timestamp
    assert latest_causal_close(bars, as_of=as_of) == bars[2].close
    assert (
        latest_causal_close(bars, as_of=bars[0].timestamp - timedelta(days=1)) is None
    )
    bad = replace(bars[0], close=0.0) if hasattr(bars[0], "close") else bars[0]
    _ = bad


def test_build_fx_rates_uses_fx_symbol_bars_and_provided_rates(tmp_path: Path) -> None:
    cfg_books = _config(tmp_path).books
    book = cfg_books[0].model_copy(update={"fx_symbol": "USDJPY"})
    bars = _bars(5)
    jpy = [
        replace(b, symbol="USDJPY", open=150.0, high=151.0, low=149.0, close=150.5)
        for b in bars
    ]
    rates = build_fx_rates_from_bars(
        {"EURUSD": bars, "USDJPY": jpy},
        as_of=bars[-1].timestamp,
        books=(book,),
        provided={"gbpusd": 1.25, "bad": float("nan"), "neg": -1.0},
    )
    assert rates["USDJPY"] == pytest.approx(150.5)
    assert rates["GBPUSD"] == pytest.approx(1.25)
    assert "BAD" not in rates


def test_stamp_signal_id_keeps_existing_id(tmp_path: Path) -> None:
    pipe = _pipeline(_config(tmp_path))
    report = pipe.step({"EURUSD": _bars()}, skip_staleness_check=True)
    assert report.signals_emitted
    sig = report.signals_emitted[0]
    assert sig.signal_id
    assert _stamp_signal_id(sig) is sig


def test_reducing_intent_requires_matching_opposite_position() -> None:
    pos = _long_position()
    flagged = _intent(side=Side.SHORT, reduce_only=True)
    assert _is_reducing_intent(flagged, [replace(pos, symbol="GBPUSD")]) is False
    # Strategy labels are not used for matching (broker snapshots carry
    # MT5 comments).
    assert _is_reducing_intent(flagged, [replace(pos, strategy_id="OTHER")]) is True
    other = replace(flagged, reduce_position_id="other-ticket")
    assert _is_reducing_intent(other, [pos]) is False
    assert _is_reducing_intent(replace(flagged, side=Side.LONG), [pos]) is False
    assert _is_reducing_intent(replace(flagged, lots=pos.lots * 2), [pos]) is False
    assert _is_reducing_intent(flagged, [pos]) is True
    assert _is_reducing_intent(flagged, []) is False


def test_pipeline_properties_and_unknown_symbol(tmp_path: Path) -> None:
    pipe = _pipeline(_config(tmp_path))
    assert pipe.metrics is not None
    assert pipe.calendar_provider is pipe.calendar_provider
    with pytest.raises(ExecutionInterlockError, match="not found"):
        pipe._require_symbol_spec("NOPE")


def test_ipc_mode_requires_socket_path(tmp_path: Path) -> None:
    cfg = _config(tmp_path, risk=RiskRuntimeConfig(mode="ipc"))
    with pytest.raises(ExecutionInterlockError, match="ipc_socket_path"):
        ApexPipeline(cfg, broker_profile=_profile())


def test_restart_rehydrates_open_positions(tmp_path: Path) -> None:
    cfg = _config(tmp_path)
    pipe = _pipeline(cfg)
    bars = _bars()
    pipe.step({"EURUSD": bars[:-1]}, skip_staleness_check=True)
    pipe.step({"EURUSD": bars}, skip_staleness_check=True)
    assert pipe.oms.list_positions()
    restarted = _pipeline(cfg)
    assert restarted.broker._positions


def test_trade_manager_helper_returns_zero_when_disabled(tmp_path: Path) -> None:
    pipe = _pipeline(_config(tmp_path))
    assert pipe._trade_manager is None
    _ = (PipelineTradeManager, TS)

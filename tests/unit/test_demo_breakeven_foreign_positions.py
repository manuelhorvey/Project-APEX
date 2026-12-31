"""Breakeven/profit-locking broker stops and foreign (manual) positions in demo mode."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from test_demo_trading_runner import (
    _demo_config,
    _FakeMt5Module,
    _make_bars,
    _make_bridge,
    _OneShotStrategy,
    _pro_profile,
)

from apex.domain import Bar, Position, Side
from apex.risk.sizing import compute_position_risk_usd
from apex.runtime.config import DemoExecutionRuntimeConfig
from apex.runtime.demo_execution import is_foreign_broker_position
from apex.runtime.pipeline import ApexPipeline, CycleReport
from apex.strategies import InMemoryStrategyRegistry


def _manual(
    ticket: int, symbol: str, side: int, entry: float, sl: float, lots: float = 0.1
) -> dict[str, Any]:
    return {
        "ticket": ticket,
        "symbol": symbol,
        "type": side,
        "volume": lots,
        "price_open": entry,
        "sl": sl,
        "tp": 0.0,
        "profit": 0.0,
        "swap": 0.0,
        "time": int(datetime(2026, 12, 31, 11, 53, tzinfo=UTC).timestamp()),
        "comment": "",
        "magic": 0,
    }


def _pipe(
    tmp_path: Path,
    fake: _FakeMt5Module,
    *,
    exclude: bool,
    unprotected_action: str | None = None,
) -> ApexPipeline:
    cfg = _demo_config(tmp_path)
    if unprotected_action is not None:
        cfg = cfg.model_copy(
            update={
                "demo_execution": cfg.demo_execution.model_copy(
                    update={"foreign_unprotected_action": unprotected_action}
                )
            }
        )
    if exclude:
        cfg = cfg.model_copy(
            update={
                "demo_execution": cfg.demo_execution.model_copy(
                    update={"foreign_positions": "exclude_from_limits"}
                )
            }
        )
    reg = InMemoryStrategyRegistry()
    reg.register(_OneShotStrategy("T09_BTC_H4_CENT", direction=1))
    return ApexPipeline(
        cfg,
        broker_profile=_pro_profile(),
        strategy_registry=reg,
        signing_key=b"demo-runner-test-signing-key-32b",
        demo_bridge=_make_bridge(fake),
        demo_env_getter=lambda k: "1" if k == "APEX_DEMO_ORDERS_ENABLED" else None,
    )


def _status(tmp_path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((tmp_path / "state" / "status.json").read_text())
    return data


def _step(pipe: ApexPipeline, bars: list[Bar]) -> CycleReport:
    return pipe.step(
        {"BTCUSD": bars}, as_of=bars[-1].timestamp, skip_staleness_check=True
    )


# --- breakeven / profit-locking stops must not crash the cycle ---------------


@pytest.mark.parametrize(
    ("side", "sl"),
    [
        (1, 2000.0),  # SHORT, SL == entry (breakeven)
        (1, 1990.0),  # SHORT, SL below entry (profit lock)
        (0, 2000.0),  # LONG, SL == entry (breakeven)
        (0, 2010.0),  # LONG, SL above entry (profit lock)
    ],
)
def test_stop_at_or_through_entry_does_not_crash_and_is_protected(
    tmp_path: Path, side: int, sl: float
) -> None:
    fake = _FakeMt5Module(equity=504.55)
    fake.positions[900001] = _manual(900001, "XAUUSD", side, 2000.0, sl)
    pipe = _pipe(tmp_path, fake, exclude=False)
    report = _step(pipe, _make_bars("BTCUSD"))
    status = _status(tmp_path)
    assert status["protection_statuses"]["900001"] == "PROTECTED"
    managed = pipe._demo_managed_positions["900001"]
    assert managed.confirmed_stop == pytest.approx(sl)
    assert report is not None
    assert 900001 in fake.positions


def test_zero_stop_is_still_flagged_unprotected(tmp_path: Path) -> None:
    fake = _FakeMt5Module(equity=504.55)
    fake.positions[900002] = _manual(900002, "XAUUSD", 1, 2000.0, 0.0)
    pipe = _pipe(tmp_path, fake, exclude=False)
    _step(pipe, _make_bars("BTCUSD"))
    status = _status(tmp_path)
    assert status["protection_statuses"]["900002"] == "UNPROTECTED"
    assert status["halted"] is True


def test_open_risk_is_zero_for_breakeven_and_profit_lock_stops() -> None:
    profile = _pro_profile()
    spec = profile.symbols["XAUUSD"]
    fx: dict[str, float] = {}

    def pos(side: Side, sl: float) -> Position:
        return Position(
            position_id="1",
            strategy_id="",
            symbol="XAUUSD",
            side=side,
            lots=0.1,
            entry_price=2000.0,
            opened_at=datetime(2026, 12, 31, tzinfo=UTC),
            stop_price=sl,
        )

    assert compute_position_risk_usd(pos(Side.SHORT, 2000.0), spec, fx) == 0.0
    assert compute_position_risk_usd(pos(Side.SHORT, 1990.0), spec, fx) == 0.0
    assert compute_position_risk_usd(pos(Side.LONG, 2000.0), spec, fx) == 0.0
    assert compute_position_risk_usd(pos(Side.LONG, 2010.0), spec, fx) == 0.0
    assert compute_position_risk_usd(pos(Side.SHORT, 2010.0), spec, fx) > 0.0
    assert compute_position_risk_usd(pos(Side.LONG, 1990.0), spec, fx) > 0.0


# --- foreign positions --------------------------------------------------------


def test_foreign_identification() -> None:
    def p(sid: str) -> Position:
        return Position(
            position_id="1",
            strategy_id=sid,
            symbol="XAUUSD",
            side=Side.SHORT,
            lots=0.1,
            entry_price=2000.0,
            opened_at=datetime(2026, 12, 31, tzinfo=UTC),
            stop_price=2000.0,
        )

    ids = frozenset({"T09_BTC_H4_CENT"})
    assert is_foreign_broker_position(p(""), ids)
    assert is_foreign_broker_position(p("manual"), ids)
    assert not is_foreign_broker_position(p("apex:abc123"), ids)
    assert not is_foreign_broker_position(p("T09_BTC_H4_CENT"), ids)
    assert DemoExecutionRuntimeConfig().foreign_positions == "count_toward_limits"


def _owner_like_positions(fake: _FakeMt5Module, *, ukoil_sl: float) -> None:
    fake.ticks["XAUUSD"] = {"bid": 1990.0, "ask": 1990.3}
    fake.positions[3600450166] = _manual(3600450166, "XAUUSD", 1, 2000.0, 2000.0)
    fake.positions[3600450389] = _manual(3600450389, "XAGUSD", 1, 42.0, 42.0)
    fake.positions[3600471541] = _manual(3600471541, "UKOIL", 1, 88.8, ukoil_sl)


def test_default_counts_foreign_positions_and_flags_ghost(tmp_path: Path) -> None:
    fake = _FakeMt5Module(equity=504.55)
    _owner_like_positions(fake, ukoil_sl=88.8)
    pipe = _pipe(tmp_path, fake, exclude=False)
    _step(pipe, _make_bars("BTCUSD"))
    status = _status(tmp_path)
    assert status["halted"] is True
    assert "GHOST_BROKER_POSITION" in pipe.kill_switch.status().reason


def test_excluded_protected_foreign_positions_do_not_halt_or_block_entry(
    tmp_path: Path,
) -> None:
    fake = _FakeMt5Module(equity=504.55)
    _owner_like_positions(fake, ukoil_sl=88.8)
    # Two more protected foreign positions: five in total, above the 4 cap.
    fake.positions[5] = _manual(5, "USOIL", 1, 80.0, 80.0)
    fake.positions[6] = _manual(6, "XAUUSD", 1, 2001.0, 2001.0)
    pipe = _pipe(tmp_path, fake, exclude=True)
    report = _step(pipe, _make_bars("BTCUSD"))
    status = _status(tmp_path)
    assert status["halted"] is False
    assert pipe.kill_switch.status().global_halted is False
    assert status["reconciliation_ok"] is True
    # Foreign positions are still reported, alongside APEX's new one.
    assert status["open_positions_count"] == 6
    assert sum(1 for p in status["open_positions"] if p["foreign"]) == 5
    # APEX opened its own BTCUSD trade alongside them.
    assert len(report.orders_submitted) == 1
    assert any(p["symbol"] == "BTCUSD" for p in fake.positions.values())
    # Manual positions untouched (same SL, still open).
    assert fake.positions[3600450166]["sl"] == 2000.0
    assert 3600471541 in fake.positions


def test_excluded_unprotected_foreign_position_halts_and_is_not_touched(
    tmp_path: Path,
) -> None:
    fake = _FakeMt5Module(equity=504.55)
    _owner_like_positions(fake, ukoil_sl=0.0)
    pipe = _pipe(tmp_path, fake, exclude=True)
    bars = _make_bars("BTCUSD")
    _step(pipe, bars)
    status = _status(tmp_path)
    assert status["halted"] is True
    reason = pipe.kill_switch.status().reason
    assert "UNPROTECTED_POSITION" in reason
    assert "GHOST_BROKER_POSITION" not in reason
    # Not modified, not closed.
    assert fake.positions[3600471541]["sl"] == 0.0
    assert 3600450166 in fake.positions
    assert not any(p["symbol"] == "BTCUSD" for p in fake.positions.values())

    # Later cycles stay halted and still leave the manual trades alone.
    btc_before = sum(1 for p in fake.positions.values() if p["symbol"] == "BTCUSD")
    for _ in range(2):
        _step(pipe, bars)
        assert pipe.kill_switch.status().global_halted is True
        assert _status(tmp_path)["halted"] is True
    assert 3600471541 in fake.positions
    assert fake.positions[3600471541]["sl"] == 0.0
    assert (
        sum(1 for p in fake.positions.values() if p["symbol"] == "BTCUSD") == btc_before
    )


def test_excluded_foreign_opposite_position_does_not_block_apex_same_symbol(
    tmp_path: Path,
) -> None:
    fake = _FakeMt5Module(equity=504.55)
    # Manual SHORT on BTCUSD while APEX wants LONG BTCUSD.
    fake.positions[77] = _manual(77, "BTCUSD", 1, 50000.0, 50000.0)
    pipe = _pipe(tmp_path, fake, exclude=True)
    report = _step(pipe, _make_bars("BTCUSD"))
    assert len(report.orders_submitted) == 1
    assert 77 in fake.positions


# --- foreign_unprotected_action: halt | warn ---------------------------------


def _alerts(tmp_path: Path) -> list[dict[str, Any]]:
    path = tmp_path / "state" / "alerts.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def test_foreign_unprotected_action_defaults_to_halt() -> None:
    assert DemoExecutionRuntimeConfig().foreign_unprotected_action == "halt"
    with pytest.raises(ValueError):
        DemoExecutionRuntimeConfig(foreign_unprotected_action="ignore")  # type: ignore[arg-type]


def test_warn_foreign_unprotected_does_not_halt_and_warns(tmp_path: Path) -> None:
    fake = _FakeMt5Module(equity=504.55)
    _owner_like_positions(fake, ukoil_sl=0.0)
    fake.positions[3600537723] = _manual(3600537723, "USOIL", 1, 80.258, 0.0)
    pipe = _pipe(tmp_path, fake, exclude=True, unprotected_action="warn")
    bars = _make_bars("BTCUSD")
    report = _step(pipe, bars)
    status = _status(tmp_path)
    assert status["halted"] is False
    assert pipe.kill_switch.status().global_halted is False
    assert status["foreign_unprotected_action"] == "warn"
    warned = {w["position_id"] for w in status["foreign_unprotected_warnings"]}
    assert warned == {"3600471541", "3600537723"}
    codes = {d.code for d in report.reconciliation_discrepancies}
    assert "FOREIGN_POSITION_UNPROTECTED" in codes
    assert "UNPROTECTED_POSITION" not in codes
    warn_alerts = [
        a for a in _alerts(tmp_path) if a["category"] == "foreign_position_unprotected"
    ]
    assert {a["details"]["position_id"] for a in warn_alerts} == warned
    assert all(a["severity"] == "WARNING" for a in warn_alerts)
    assert not any(
        a["severity"] == "CRITICAL" and a["category"] == "unprotected_position"
        for a in _alerts(tmp_path)
    )
    # APEX still opens its own trade alongside the unprotected manual trades.
    assert len(report.orders_submitted) == 1
    # Manual positions untouched.
    assert fake.positions[3600471541]["sl"] == 0.0
    assert fake.positions[3600537723]["sl"] == 0.0
    assert 3600450166 in fake.positions

    # A later cycle stays unhalted while the manual trades have no SL.
    _step(pipe, bars)
    assert pipe.kill_switch.status().global_halted is False
    assert _status(tmp_path)["halted"] is False


@pytest.mark.parametrize("action", [None, "halt"])
def test_halt_foreign_unprotected_still_halts(
    tmp_path: Path, action: str | None
) -> None:
    fake = _FakeMt5Module(equity=504.55)
    _owner_like_positions(fake, ukoil_sl=0.0)
    pipe = _pipe(tmp_path, fake, exclude=True, unprotected_action=action)
    _step(pipe, _make_bars("BTCUSD"))
    status = _status(tmp_path)
    assert status["halted"] is True
    assert "UNPROTECTED_POSITION" in pipe.kill_switch.status().reason
    assert status["foreign_unprotected_warnings"] == []
    assert fake.positions[3600471541]["sl"] == 0.0


def test_warn_apex_own_unprotected_position_still_halts(tmp_path: Path) -> None:
    from datetime import timedelta

    from apex.domain import Timeframe

    fake = _FakeMt5Module(equity=504.55)
    pipe = _pipe(tmp_path, fake, exclude=True, unprotected_action="warn")
    bars = _make_bars("BTCUSD")
    r1 = _step(pipe, bars)
    assert len(r1.orders_submitted) == 1
    ticket = next(t for t, p in fake.positions.items() if p["symbol"] == "BTCUSD")
    assert str(fake.positions[ticket]["comment"]).startswith("apex:")
    fake.positions[ticket]["sl"] = 0.0
    next_ts = bars[-1].timestamp + timedelta(hours=4)
    bars2 = [
        *bars,
        Bar(
            symbol="BTCUSD",
            timeframe=Timeframe.H4,
            timestamp=next_ts,
            open=50120.0,
            high=50150.0,
            low=50090.0,
            close=50120.0,
            volume=100.0,
        ),
    ]
    r2 = pipe.step({"BTCUSD": bars2}, as_of=next_ts, skip_staleness_check=True)
    assert r2.halted is True
    assert pipe.kill_switch.status().global_halted is True
    status = _status(tmp_path)
    assert status["halted"] is True
    assert str(ticket) not in {
        w["position_id"] for w in status["foreign_unprotected_warnings"]
    }

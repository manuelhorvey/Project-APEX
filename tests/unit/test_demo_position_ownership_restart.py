"""A fresh demo process maps broker positions back to the book that opened them."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from test_demo_breakeven_foreign_positions import (
    _manual,
    _owner_like_positions,
    _pipe,
    _status,
)
from test_demo_trading_runner import _make_bars

from apex.domain import Bar, Timeframe
from apex.execution.order_audit import OrderAuditLog


def _next_bars(bars: list[Bar]) -> list[Bar]:
    ts = bars[-1].timestamp + timedelta(hours=4)
    return [
        *bars,
        Bar(
            symbol="BTCUSD",
            timeframe=Timeframe.H4,
            timestamp=ts,
            open=50120.0,
            high=50150.0,
            low=50090.0,
            close=50120.0,
            volume=100.0,
        ),
    ]


def test_fresh_process_does_not_reenter_book_with_broker_comment_position(
    tmp_path: Path,
) -> None:
    from test_demo_trading_runner import _FakeMt5Module

    fake = _FakeMt5Module(equity=504.55)
    _owner_like_positions(fake, ukoil_sl=88.8)
    # A manual position may even carry the adapter's magic number; without an
    # APEX entry in the audit log it is still foreign.
    fake.positions[900010] = _manual(900010, "XAUUSD", 1, 2000.0, 2000.0)
    fake.positions[900010]["magic"] = 20261231

    bars = _make_bars("BTCUSD")
    first = _pipe(tmp_path, fake, exclude=True)
    r1 = first.step(
        {"BTCUSD": bars}, as_of=bars[-1].timestamp, skip_staleness_check=True
    )
    assert len(r1.orders_submitted) == 1
    ticket = next(t for t, p in fake.positions.items() if p["symbol"] == "BTCUSD")
    comment = str(fake.positions[ticket]["comment"])
    assert comment.startswith("apex:apex-")

    # A manual stop modification by APEX does not make the manual position APEX's.
    audit = OrderAuditLog(tmp_path / "state" / "order_audit.jsonl")
    audit.append(
        "BROKER_CALL_BEFORE",
        {
            "method": "modify_position_sl_tp",
            "position_id": "3600450166",
            "strategy_id": "T09_BTC_H4_CENT",
            "request": {"position": 3600450166},
        },
        source="mt5_demo_adapter",
    )

    # Each supervised cycle starts a fresh process with an empty in-memory map.
    second = _pipe(tmp_path, fake, exclude=True)
    assert second._demo_adapter is not None
    positions = {p.position_id: p for p in second._demo_adapter.fetch_open_positions()}
    assert positions[str(ticket)].strategy_id == "T09_BTC_H4_CENT"
    assert not second._is_foreign_position(positions[str(ticket)])
    for manual in (3600450166, 3600450389, 3600471541, 900010):
        p = positions[str(manual)]
        assert p.strategy_id == ""
        assert second._is_foreign_position(p)

    bars2 = _next_bars(bars)
    r2 = second.step(
        {"BTCUSD": bars2}, as_of=bars2[-1].timestamp, skip_staleness_check=True
    )
    assert r2.signals_emitted
    assert [i for i in r2.intents_proposed if not i.reduce_only] == []
    assert len(r2.orders_submitted) == 0
    assert sum(1 for p in fake.positions.values() if p["symbol"] == "BTCUSD") == 1
    ledger = tmp_path / "state" / "ledgers" / "T09_BTC_H4_CENT.jsonl"
    records = [json.loads(line) for line in ledger.read_text().splitlines() if line]
    assert any(
        r.get("record_type") == "skipped_signal"
        and r.get("reason") == "position_already_open"
        for r in records
    )
    status = _status(tmp_path)
    assert status["halted"] is False
    assert status["reconciliation_ok"] is True
    foreign = {
        str(p["position_id"]) for p in status["open_positions"] if p.get("foreign")
    }
    assert foreign == {"3600450166", "3600450389", "3600471541", "900010"}

    # If the broker drops the comment, the audited ticket and APEX magic still
    # identify the owner.
    fake.positions[ticket]["comment"] = ""
    fake.positions[ticket]["magic"] = 20261231
    third = _pipe(tmp_path, fake, exclude=True)
    assert third._demo_adapter is not None
    recovered = {p.position_id: p for p in third._demo_adapter.fetch_open_positions()}
    assert recovered[str(ticket)].strategy_id == "T09_BTC_H4_CENT"
    assert third._is_foreign_position(recovered["900010"])

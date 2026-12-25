"""Offline tests for the equal-weight shadow portfolio and logging-only challengers."""

from __future__ import annotations

import math
from pathlib import Path

from apexlive.challengers import ChallengerLogger
from apexlive.engine import ShadowDecisionLoop
from apexlive.ledger import verify_ledger
from apexlive.portfolio import EqualWeightPortfolioBook, PortfolioSlot
from apexlive.portfolio_runtime import build_portfolio_book
from apexlive.registry import (
    build_config_backtest_config,
    build_shadow_candidates_registry,
    load_profile_for_spec,
)
from test_shadow_candidates_parity import _bars, _load


def test_single_slot_book_matches_standalone_loop() -> None:
    spec = build_shadow_candidates_registry().get("P1_XAUUSD_T09_H4_CENT")
    df = _load("xauusd_h4_fixture.csv")
    prof = load_profile_for_spec(spec)
    cfg = build_config_backtest_config(spec)
    loop = ShadowDecisionLoop(profile=prof, config=cfg, strategy=spec.builder())
    book = EqualWeightPortfolioBook(
        slots=[PortfolioSlot("X", "XAUUSD", prof, cfg, spec.builder())], slot_risk_pct=0.01
    )
    for b in _bars(df, "XAUUSD", "H4"):
        loop.on_closed_bar(b, record_to_ledger=False)
        book.on_bars([b], record_to_ledger=False)
    assert len(loop.trades) >= 10
    assert len(loop.trades) == len(book.trades)
    for a, (_, t) in zip(loop.trades, book.trades, strict=True):
        assert a.entry_ts == t.entry_ts and a.exit_ts == t.exit_ts
        assert math.isclose(a.net_pnl_usd, t.net_pnl_usd, abs_tol=1e-9)
    for ea, eb in zip(loop.equity_curve, book.equity_curve, strict=True):
        assert math.isclose(ea.equity_usd, eb.equity_usd, abs_tol=1e-9)


def _portfolio_replay(tmp_path: Path) -> EqualWeightPortfolioBook:
    ledger_path = tmp_path / "PORTFOLIO_EQW_M6.jsonl"
    from apexlive.ledger import HashChainLedger

    ledger = HashChainLedger(ledger_path)
    ledger.write_header(
        config_id="PORTFOLIO_EQW_M6",
        strategy_name="M6_EQUAL_WEIGHT",
        profile_id="mixed",
        symbol="PORTFOLIO",
        timeframe="H4",
        params={},
        initial_equity_usd=500.0,
        forecast_commit_sha="fixture",
    )
    book = build_portfolio_book(ledger)
    series = {
        "BTCUSD": {b.open_time: b for b in _bars(_load("btcusd_h4_fixture.csv"), "BTCUSD", "H4")},
        "XAUUSD": {b.open_time: b for b in _bars(_load("xauusd_h4_fixture.csv"), "XAUUSD", "H4")},
        "NZDJPY": {b.open_time: b for b in _bars(_load("nzdjpy_h4_fixture.csv"), "NZDJPY", "H4")},
        "USDJPY": {b.open_time: b for b in _bars(_load("usdjpy_h4_fixture.csv"), "USDJPY", "H4")},
    }
    timeline = sorted(set().union(*[set(v) for v in series.values()]))
    for ts in timeline:
        sl = [series[s][ts] for s in ("BTCUSD", "XAUUSD", "NZDJPY", "USDJPY") if ts in series[s]]
        if any(b.symbol != "USDJPY" for b in sl):
            book.on_bars(sl, record_to_ledger=True)
    return book


def test_portfolio_respects_owner_limits_and_logs(tmp_path: Path) -> None:
    book = _portfolio_replay(tmp_path)
    assert len(book.trades) >= 20
    slots = {sid for sid, _ in book.trades}
    assert len(slots) >= 3
    for pt in book.equity_curve:
        assert pt.open_positions <= 4
        assert pt.open_risk_usd <= 0.02 * pt.equity_usd + 1e-6
    ver = verify_ledger(tmp_path / "PORTFOLIO_EQW_M6.jsonl")
    assert ver.valid


def test_challengers_log_once_per_quarter(tmp_path: Path) -> None:
    (tmp_path / "ledgers").mkdir()
    ch = ChallengerLogger(tmp_path)
    first = ch.maybe_log()
    assert first is not None
    assert first["capital_authority"] == "none"
    assert set(first["choices"]) == {"M3_BMA_SKEPTICAL", "M4_BANDIT_THOMPSON"}
    assert ch.maybe_log() is None
    assert verify_ledger(tmp_path / "ledgers" / "CHALLENGERS_M3_M4.jsonl").valid

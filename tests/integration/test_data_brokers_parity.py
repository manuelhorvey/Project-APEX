"""Parity tests comparing apex.data / apex.brokers against apexbt / apexlive."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.brokers import (
    JsonBrokerProfileLoader,
    ResearchOverrides,
    commission_round_trip_usd,
    resolve_ccy_to_usd,
    round_volume_down,
    value_per_price_unit_per_lot_usd,
)
from apex.data import (
    DQ_BAD_OHLC,
    DQ_CLOCK_SKEW,
    DQ_FEED_UNHEALTHY,
    DQ_GAP_OPEN_MARKET,
    DQ_STALE_FEED,
    FailClosedDataQualityGate,
    HistoricalBarLoader,
    load_manifest,
)
from apex.domain import Bar, Timeframe

REPO_ROOT = Path(__file__).resolve().parents[2]
PROFILES_DIR = REPO_ROOT / "research" / "brokers" / "profiles"


@pytest.mark.integration
def test_broker_sizing_parity_against_reference_profiles() -> None:
    """Verify apex.brokers matches apexbt.broker formulas on Exness Pro & Cent."""
    loader = JsonBrokerProfileLoader(
        PROFILES_DIR,
        overrides=ResearchOverrides(volume_step_fallback=0.01),
    )
    pro = loader.load_detailed("exness-pro")
    cent = loader.load_detailed("exness-standard-cent")

    fx = {"EURUSD": 1.10, "USDJPY": 150.0, "GBPUSD": 1.25}

    # Verify raw JSON values vs apex.brokers calculations (mirrors apexbt.broker.py).
    raw_cent = json.loads(
        (PROFILES_DIR / "exness-standard-cent.json").read_text(encoding="utf-8")
    )
    for sym in ("EURUSD", "USDJPY", "XAUUSD", "BTCUSD"):
        raw_sym = raw_cent["symbols"][sym]
        expected_cs = float(raw_sym["SYMBOL_TRADE_CONTRACT_SIZE"])
        expected_profit_ccy = str(raw_sym["SYMBOL_CURRENCY_PROFIT"])
        expected_conv = resolve_ccy_to_usd(expected_profit_ccy, fx)
        assert value_per_price_unit_per_lot_usd(cent, sym, fx) == pytest.approx(
            expected_cs * expected_conv
        )
        assert cent.symbol_mapper.to_broker(sym) == raw_sym["broker_symbol"]
        assert cent.symbol_mapper.to_canonical(raw_sym["broker_symbol"]) == sym

    # Exness Pro uses live tick_value / tick_size when present.
    raw_pro = json.loads((PROFILES_DIR / "exness-pro.json").read_text(encoding="utf-8"))
    for sym in ("EURUSD", "XAUUSD", "WTI", "BRENT", "NATGAS", "BTCUSD"):
        raw_sym = raw_pro["symbols"][sym]
        tv = float(raw_sym["SYMBOL_TRADE_TICK_VALUE"])
        ts = float(raw_sym["SYMBOL_TRADE_TICK_SIZE"])
        assert value_per_price_unit_per_lot_usd(pro, sym, fx) == pytest.approx(tv / ts)
        assert pro.symbol_mapper.to_broker(sym) == raw_sym["broker_symbol"]
        assert round_volume_down(pro, 0.129, sym) == pytest.approx(0.12)
        assert commission_round_trip_usd(pro, sym, 1.0) == 0.0


@pytest.mark.integration
def test_dq_gate_reason_code_parity_with_apexlive() -> None:
    """Verify FailClosedDataQualityGate emits exact apexlive DQ_* reason codes."""
    gate = FailClosedDataQualityGate(
        max_allowed_skew_ms=10_000.0, max_staleness_mult=2.0
    )
    t0 = datetime(2026, 6, 16, 10, 0, tzinfo=UTC)
    b0 = Bar("NZDJPY", Timeframe.H4, t0, 90.0, 91.0, 89.5, 90.5, 100.0, 0.02)
    b2 = Bar(
        "NZDJPY",
        Timeframe.H4,
        t0 + timedelta(hours=12),  # 2 missing H4 bars during open mid-week session
        90.5,
        91.5,
        90.0,
        91.0,
        110.0,
        0.02,
    )

    # Combined failure scenario mirroring apexlive/tests/test_live_safety.py
    report = gate.evaluate(
        [b0, b2],
        now=t0 + timedelta(hours=30),
        clock_skew_ms=15_000.0,
        feed_healthy=False,
    )
    assert report.is_healthy is False
    assert DQ_FEED_UNHEALTHY in report.reasons
    assert DQ_CLOCK_SKEW in report.reasons
    assert DQ_GAP_OPEN_MARKET in report.reasons
    assert DQ_STALE_FEED in report.reasons

    # Bad OHLC triggers DQ_BAD_OHLC
    bad = Bar("BTCUSD", Timeframe.H1, t0, 100.0, 101.0, 99.0, float("inf"), 10.0)
    bad_report = gate.evaluate([bad], now=t0 + timedelta(hours=1, minutes=5))
    assert bad_report.is_healthy is False
    assert DQ_BAD_OHLC in bad_report.reasons


@pytest.mark.integration
def test_historical_manifest_and_loader_parity(tmp_path: Path) -> None:
    """Verify all three apexbt manifest layouts resolve and load identically."""
    bar_path = tmp_path / "BTCUSD_H4.jsonl"
    bar_path.write_text(
        json.dumps(
            {
                "ts": "2026-06-16T00:00:00+00:00",
                "open": 60000.0,
                "high": 61000.0,
                "low": 59500.0,
                "close": 60500.0,
                "volume": 250.0,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    for payload in (
        [{"symbol": "BTCUSD", "timeframe": "H4", "path": "BTCUSD_H4.jsonl"}],
        {"files": [{"symbol": "BTCUSD", "timeframe": "H4", "path": "BTCUSD_H4.jsonl"}]},
        {"symbols": {"BTCUSD": {"H4": {"path": "BTCUSD_H4.jsonl"}}}},
    ):
        (tmp_path / "manifest.json").write_text(json.dumps(payload), encoding="utf-8")
        entries = load_manifest(tmp_path)
        assert ("BTCUSD", Timeframe.H4) in entries
        loader = HistoricalBarLoader(tmp_path)
        bars = loader.fetch_bars("BTCUSD", Timeframe.H4, limit=5)
        assert len(bars) == 1
        assert bars[0].close == 60500.0

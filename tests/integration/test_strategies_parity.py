"""Bar-by-bar parity integration tests vs apexlive/apexbt on repository fixtures.

Each golden SHA-256 digest was generated directly from the pre-registered
``apexlive`` / ``apexbt`` research strategy implementations on the CSV fixtures
in ``research/live/tests/fixtures/``. Any bar-level drift in direction, strength,
stop_distance, target_distance, or tag fails CI immediately.
"""

from __future__ import annotations

import csv
import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from apex.domain import Bar, Timeframe
from apex.strategies import (
    BtcRocTrendStrategy,
    BtcVolExpansionStrategy,
    SessionOrbStrategy,
    Strategy,
    StrategyContext,
    T09DonchianEnsembleStrategy,
    T09ReplicaStrategy,
    VolSqueezeBreakoutStrategy,
    XauT09DonchianStrategy,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = REPO_ROOT / "research" / "live" / "tests" / "fixtures"


def _load_fixture_bars(
    filename: str, symbol: str, tf: Timeframe, limit: int | None = None
) -> list[Bar]:
    bars: list[Bar] = []
    with (FIXTURES_DIR / filename).open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            ts = datetime.fromisoformat(row["ts"].replace("Z", "+00:00")).astimezone(
                UTC
            )
            sp_raw = row.get("spread")
            spread = float(sp_raw) if sp_raw not in (None, "", "nan", "NaN") else None
            bars.append(
                Bar(
                    symbol=symbol,
                    timeframe=tf,
                    timestamp=ts,
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    volume=float(row.get("volume", 0.0) or 0.0),
                    spread=spread,
                )
            )
            if limit is not None and len(bars) >= limit:
                break
    return bars


def _digest_signals(
    strategy: Strategy, bars: list[Bar], symbol: str, tf: Timeframe
) -> tuple[int, int, str, str | None, str | None]:
    hasher = hashlib.sha256()
    count = 0
    nonzero = 0
    first_sig: str | None = None
    last_sig: str | None = None
    for i in range(len(bars)):
        sig = strategy.generate_signal(
            StrategyContext(symbol=symbol, timeframe=tf, bars=bars[: i + 1])
        )
        if sig is None:
            continue
        count += 1
        if sig.direction != 0:
            nonzero += 1
        sd = "None" if sig.stop_distance is None else f"{sig.stop_distance:.6f}"
        td = "None" if sig.target_distance is None else f"{sig.target_distance:.6f}"
        line = (
            f"{i}|{bars[i].timestamp.isoformat()}|{sig.direction}|"
            f"{sig.strength:.6f}|{sd}|{td}|{sig.tag}"
        )
        hasher.update(line.encode() + b"\n")
        if first_sig is None:
            first_sig = line
        last_sig = line
    return count, nonzero, hasher.hexdigest(), first_sig, last_sig


PARITY_CASES: list[tuple[str, str, str, Timeframe, int | None, int, int, str]] = [
    (
        "T09_BTC_D1_CENT",
        "btc_d1_2025_fixture.csv",
        "BTCUSD",
        Timeframe.D1,
        None,
        169,
        133,
        "032d704b4a88ab4206b3943cb340371b703a3439c61563caef3e647696ba6faa",
    ),
    (
        "T09_BTC_H4_CENT",
        "btcusd_h4_fixture.csv",
        "BTCUSD",
        Timeframe.H4,
        600,
        439,
        347,
        "4b14e48b0fca31b748425236399be6d6016916769ea6213eef46f9a9b0869d6a",
    ),
    (
        "BTC_T09_H4_STOP3",
        "btcusd_h4_fixture.csv",
        "BTCUSD",
        Timeframe.H4,
        600,
        439,
        347,
        "e319e5458fc9f8a2cc62bf1328bd4f4130ca350d193e9012c3cec4596be3da30",
    ),
    (
        "P1_XAUUSD_T09_H4_CENT",
        "xauusd_h4_fixture.csv",
        "XAUUSD",
        Timeframe.H4,
        None,
        124,
        81,
        "99cd6da23dc4ff4280b02fdad461cc1c569c70d5a392413008f19ca579175da9",
    ),
    (
        "P1_NZDJPY_SQZ_H4_STD",
        "nzdjpy_h4_fixture.csv",
        "NZDJPY",
        Timeframe.H4,
        None,
        24,
        24,
        "6b395e31a431537b6fbc2b6f888c8e036dc8bc2cc90fa5eb6b39482e1f7d46f2",
    ),
    (
        "P2_BTCUSD_ROC_H4_CENT",
        "btcusd_h4_fixture.csv",
        "BTCUSD",
        Timeframe.H4,
        1200,
        599,
        166,
        "ed9c4526f8d55c7408113ba6f794dee63c53b6965d2825c85a8f5a1282b487ce",
    ),
    (
        "P3_BTCUSD_VOLEXP_H4_CENT",
        "btcusd_h4_fixture.csv",
        "BTCUSD",
        Timeframe.H4,
        800,
        679,
        471,
        "975d33737a91cf5d4721c84953cf12e7e1e2ab0a7a2a6c7b32c3968125e3457d",
    ),
    (
        "P3_USDJPY_ORBLON_M15",
        "usdjpy_m15_fixture.csv",
        "USDJPY",
        Timeframe.M15,
        2000,
        29,
        18,
        "8cbaf77e31ceed9dcd04fbe502c584fa260009f2ae3861d5f38634288b8e0b1d",
    ),
    (
        "P3_USDJPY_ORBASIA_M15",
        "usdjpy_m15_fixture.csv",
        "USDJPY",
        Timeframe.M15,
        2000,
        29,
        16,
        "901951bf60ebafe1cfbdcfb8ad7d41ad7794708692384bcba98fe71b1d9516c3",
    ),
]


def _build_strategy(case_id: str) -> Strategy:
    if case_id == "T09_BTC_D1_CENT":
        return T09DonchianEnsembleStrategy(
            strategy_id="T09_BTC_D1_CENT",
            timeframe=Timeframe.D1,
            channels=(10, 20, 40, 80),
            stop_atr_mult=2.0,
            mode="long_short",
        )
    if case_id == "T09_BTC_H4_CENT":
        return T09DonchianEnsembleStrategy(
            strategy_id="T09_BTC_H4_CENT",
            timeframe=Timeframe.H4,
            channels=(20, 40, 80, 160),
            stop_atr_mult=3.0,
            mode="long_short",
        )
    if case_id == "BTC_T09_H4_STOP3":
        return T09ReplicaStrategy()
    if case_id == "P1_XAUUSD_T09_H4_CENT":
        return XauT09DonchianStrategy()
    if case_id == "P1_NZDJPY_SQZ_H4_STD":
        return VolSqueezeBreakoutStrategy()
    if case_id == "P2_BTCUSD_ROC_H4_CENT":
        return BtcRocTrendStrategy()
    if case_id == "P3_BTCUSD_VOLEXP_H4_CENT":
        return BtcVolExpansionStrategy()
    if case_id == "P3_USDJPY_ORBLON_M15":
        return SessionOrbStrategy(
            strategy_id="P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
            session_name="ORB_LONDON",
            range_start_h=7,
            range_end_h=8,
            entry_end_h=12,
            flat_h=17,
            exit_mode="time_stop",
        )
    if case_id == "P3_USDJPY_ORBASIA_M15":
        return SessionOrbStrategy(
            strategy_id="P3_USDJPY_ORBASIA_M15_STD",
            session_name="ORB_ASIAN",
            range_start_h=0,
            range_end_h=6,
            entry_end_h=11,
            flat_h=17,
            exit_mode="time_stop",
        )
    msg = f"Unknown parity case: {case_id}"
    raise AssertionError(msg)


@pytest.mark.integration
@pytest.mark.parametrize(
    (
        "case_id",
        "csv_name",
        "symbol",
        "tf",
        "limit",
        "exp_sigs",
        "exp_nonzero",
        "exp_sha",
    ),
    PARITY_CASES,
)
def test_live_shadow_strategy_exact_bar_by_bar_parity(
    case_id: str,
    csv_name: str,
    symbol: str,
    tf: Timeframe,
    limit: int | None,
    exp_sigs: int,
    exp_nonzero: int,
    exp_sha: str,
) -> None:
    bars = _load_fixture_bars(csv_name, symbol, tf, limit=limit)
    strat = _build_strategy(case_id)
    count, nonzero, digest, _first, _last = _digest_signals(strat, bars, symbol, tf)
    assert count == exp_sigs
    assert nonzero == exp_nonzero
    assert digest == exp_sha

"""Tests for DST-aware session windows in the FX majors opening-range breakouts.

Run with the harness environment:
    cd research/gate3/harness && uv run --no-sync pytest \
        research/gate3b/fixes/fx-majors/test_session_dst.py
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ORIG_PATH = HERE.parents[1] / "fx-majors" / "code" / "strategies.py"
LONDON = ZoneInfo("Europe/London")
NEW_YORK = ZoneInfo("America/New_York")


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


orig = _load("fxm_strategies_orig", ORIG_PATH)
fixed = _load("fxm_strategies_fixed", HERE / "strategies.py")

from apexbt.strategy import BarHistoryView  # noqa: E402


def _m15_days(start: datetime, days: int) -> pd.DataFrame:
    ts = [start + timedelta(minutes=15 * i) for i in range(days * 96)]
    # Skip weekends
    ts = [t for t in ts if t.weekday() < 5]
    px = 150.0 + 0.01 * np.sin(np.arange(len(ts)) / 7.0)
    return pd.DataFrame(
        {
            "ts": ts,
            "open": px,
            "high": px + 0.02,
            "low": px - 0.02,
            "close": px,
            "volume": 1.0,
            "spread": 0.0,
        }
    )


def _views(df: pd.DataFrame, i: int) -> dict[str, BarHistoryView]:
    return {
        "USDJPY": BarHistoryView(
            ts=df["ts"].values,
            open_=df["open"].to_numpy(),
            high=df["high"].to_numpy(),
            low=df["low"].to_numpy(),
            close=df["close"].to_numpy(),
            volume=df["volume"].to_numpy(),
            spread=df["spread"].to_numpy(),
            end_exclusive=i + 1,
        )
    }


def _range_bar_utc_hours(
    mod: Any, session: str, df: pd.DataFrame, **kw: Any
) -> dict[Any, set]:
    """Return, per session day, the UTC timestamps of bars that fell inside the opening range.

    Detected by spying on range accumulation: a bar is a range bar if the strategy's
    range bar counter increased on it.
    """
    strat = mod.FX_SessionORB(session_name=session, **kw)
    out: dict[Any, set] = {}
    for i in range(len(df)):
        ts = df["ts"].iloc[i].to_pydatetime()
        before = strat._range_bars.get("USDJPY", 0)
        before_day = strat._cur_day.get("USDJPY")
        strat.generate_signals(ts, _views(df, i))
        after = strat._range_bars.get("USDJPY", 0)
        day = strat._cur_day.get("USDJPY")
        if after > before or (day != before_day and after >= 1):
            out.setdefault(ts.date(), set()).add(ts)
    return out


def test_session_clock_london_bst_and_gmt() -> None:
    summer = datetime(2024, 7, 1, 7, 0, tzinfo=UTC)
    winter = datetime(2024, 1, 8, 8, 0, tzinfo=UTC)
    assert fixed.session_clock(summer, "ORB_LONDON")[1] == 8.0
    assert fixed.session_clock(winter, "ORB_LONDON")[1] == 8.0
    # Original bug: winter 07:00 UTC is 07:00 London, not the open.
    assert (
        fixed.session_clock(datetime(2024, 1, 8, 7, 0, tzinfo=UTC), "ORB_LONDON")[1]
        == 7.0
    )


def test_session_clock_new_york_edt_and_est() -> None:
    assert (
        fixed.session_clock(datetime(2024, 7, 1, 12, 0, tzinfo=UTC), "ORB_NY")[1] == 8.0
    )
    assert (
        fixed.session_clock(datetime(2024, 1, 8, 13, 0, tzinfo=UTC), "ORB_NY")[1] == 8.0
    )


def test_session_clock_asian_is_fixed_utc() -> None:
    for t in (
        datetime(2024, 7, 1, 0, 0, tzinfo=UTC),
        datetime(2024, 1, 8, 0, 0, tzinfo=UTC),
    ):
        assert fixed.session_clock(t, "ORB_ASIAN")[1] == 0.0


def test_london_range_is_0800_0900_london_across_transitions() -> None:
    # Covers UK spring forward (2024-03-31) and autumn fallback (2024-10-27).
    for start in (
        datetime(2024, 3, 18, tzinfo=UTC),
        datetime(2024, 10, 14, tzinfo=UTC),
        datetime(2024, 1, 8, tzinfo=UTC),
        datetime(2024, 7, 1, tzinfo=UTC),
    ):
        df = _m15_days(start, 21)
        got = _range_bar_utc_hours(
            fixed,
            "ORB_LONDON",
            df,
            range_start_h=7,
            range_end_h=8,
            entry_end_h=12,
            flat_h=17,
            exit_mode="time_stop",
        )
        assert got
        for day, stamps in got.items():
            local = sorted(t.astimezone(LONDON) for t in stamps)
            hours = [(t.hour, t.minute) for t in local]
            assert hours == [(8, 0), (8, 15), (8, 30), (8, 45)], (day, hours)


def test_original_london_range_drifts_in_winter() -> None:
    df = _m15_days(datetime(2024, 1, 8, tzinfo=UTC), 7)
    got = _range_bar_utc_hours(
        orig,
        "ORB_LONDON",
        df,
        range_start_h=7,
        range_end_h=8,
        entry_end_h=12,
        flat_h=17,
        exit_mode="time_stop",
    )
    local_hours = {t.astimezone(LONDON).hour for stamps in got.values() for t in stamps}
    assert local_hours == {7}, (
        "original uses 07:00-08:00 UTC, which is 07:00 London in winter"
    )


def test_fixed_matches_original_during_bst() -> None:
    df = _m15_days(datetime(2024, 7, 1, tzinfo=UTC), 14)
    kw = dict(
        range_start_h=7, range_end_h=8, entry_end_h=12, flat_h=17, exit_mode="time_stop"
    )
    a = _range_bar_utc_hours(orig, "ORB_LONDON", df, **kw)
    b = _range_bar_utc_hours(fixed, "ORB_LONDON", df, **kw)
    assert a == b


def test_ny_range_follows_new_york_clock_including_mismatch_weeks() -> None:
    # 2024-03-11..2024-03-28: US on EDT, UK still on GMT. 2024-10-28..11-01: UK on GMT, US on EDT.
    for start in (
        datetime(2024, 3, 11, tzinfo=UTC),
        datetime(2024, 10, 28, tzinfo=UTC),
    ):
        df = _m15_days(start, 5)
        got = _range_bar_utc_hours(
            fixed,
            "ORB_NY",
            df,
            range_start_h=12,
            range_end_h=13,
            entry_end_h=17,
            flat_h=20,
            exit_mode="time_stop",
        )
        assert got
        for day, stamps in got.items():
            hours = sorted(
                (t.astimezone(NEW_YORK).hour, t.astimezone(NEW_YORK).minute)
                for t in stamps
            )
            assert hours == [(8, 0), (8, 15), (8, 30), (8, 45)], (day, hours)
            assert {t.hour for t in stamps} == {12}


def test_asian_range_unchanged_and_fixed_utc() -> None:
    df = _m15_days(datetime(2024, 1, 8, tzinfo=UTC), 7)
    kw = dict(
        range_start_h=0, range_end_h=6, entry_end_h=11, flat_h=17, exit_mode="time_stop"
    )
    a = _range_bar_utc_hours(orig, "ORB_ASIAN", df, **kw)
    b = _range_bar_utc_hours(fixed, "ORB_ASIAN", df, **kw)
    assert a == b
    hours = {t.hour for stamps in b.values() for t in stamps}
    assert hours <= {0, 1, 2, 3, 4, 5}

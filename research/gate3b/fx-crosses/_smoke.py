import os
import time
from pathlib import Path
from apexbt import (
    BacktestConfig,
    BacktestEngine,
    ResearchOverrides,
    T01TSMOMStrategy,
    load_ohlc_parquet,
    load_profile,
    resolve_parquet_path,
)
from apexbt.types import SkipReason

prof_cent = load_profile(
    str(
        Path(
            os.environ.get(
                "APEX_PROFILES_DIR",
                Path(__file__).resolve().parents[3]
                / "research"
                / "brokers"
                / "profiles",
            )
        )
        / "exness-standard-cent.json"
    ),
    overrides=ResearchOverrides(volume_step_fallback=0.01),
)
prof_std = load_profile(
    str(
        Path(
            os.environ.get(
                "APEX_PROFILES_DIR",
                Path(__file__).resolve().parents[3]
                / "research"
                / "brokers"
                / "profiles",
            )
        )
        / "exness-standard.json"
    ),
    overrides=ResearchOverrides(volume_step_fallback=0.01),
)


class SingleSymT01(T01TSMOMStrategy):
    def __init__(self, target_sym: str, **kw):
        super().__init__(**kw)
        self.target_sym = target_sym

    def generate_signals(self, ts, history):
        if self.target_sym not in history:
            return []
        return super().generate_signals(ts, {self.target_sym: history[self.target_sym]})


for tf, start in [
    ("D1", "2009-01-01"),
    ("H4", "2009-01-01"),
    ("H1", "2009-01-01"),
    ("M15", "2020-01-01"),
]:
    df_x = load_ohlc_parquet(resolve_parquet_path("AUDCAD", tf))
    df_c = load_ohlc_parquet(resolve_parquet_path("USDCAD", tf))
    df_x = df_x[(df_x["ts"] >= start) & (df_x["ts"] < "2025-01-01")].reset_index(
        drop=True
    )
    df_c = df_c[(df_c["ts"] >= start) & (df_c["ts"] < "2025-01-01")].reset_index(
        drop=True
    )
    t0 = time.perf_counter()
    eng = BacktestEngine(prof_cent, BacktestConfig(timeframe=tf))
    res = eng.run(
        {"AUDCAD": df_x, "USDCAD": df_c},
        SingleSymT01("AUDCAD", lookback_bars=60, rebalance_every_bars=10),
    )
    dt = time.perf_counter() - t0
    if tf == "D1":
        print("BacktestResult fields:", [a for a in dir(res) if not a.startswith("_")])
    skips = getattr(res, "skipped", [])
    miss_fx = sum(1 for s in skips if s.reason == SkipReason.MISSING_FX_RATE)
    print(
        f"AUDCAD {tf:3s} ({len(df_x):6d} bars): {dt:.2f}s | trades={res.metrics['trade_count']} | skips={len(skips)} | miss_fx={miss_fx} | SR={res.metrics['sharpe']:.3f}"
    )

df_eg = load_ohlc_parquet(resolve_parquet_path("EURGBP", "D1"))
df_gu = load_ohlc_parquet(resolve_parquet_path("GBPUSD", "D1"))
df_eg = df_eg[(df_eg["ts"] >= "2009-01-01") & (df_eg["ts"] < "2025-01-01")].reset_index(
    drop=True
)
df_gu = df_gu[(df_gu["ts"] >= "2009-01-01") & (df_gu["ts"] < "2025-01-01")].reset_index(
    drop=True
)
eng_std = BacktestEngine(prof_std, BacktestConfig(timeframe="D1"))
res_std = eng_std.run(
    {"EURGBP": df_eg, "GBPUSD": df_gu},
    SingleSymT01("EURGBP", lookback_bars=60, rebalance_every_bars=10),
)
skips_by_reason = {}
for s in res_std.skipped:
    skips_by_reason[s.reason.value] = skips_by_reason.get(s.reason.value, 0) + 1
print(
    "EURGBP D1 STD:", res_std.metrics["trade_count"], "trades | skips:", skips_by_reason
)

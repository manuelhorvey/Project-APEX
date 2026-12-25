"""Verify causality (no-lookahead), spread joins, and runtime speed."""

from __future__ import annotations

import time

from apexbt import BacktestEngine, T01TSMOMStrategy, verify_no_lookahead
from common import (
    EXNESS_FX_15,
    R04_OFFERED_PAIRS,
    load_exness_profiles,
    load_fx_with_spreads,
    make_bt_config,
)
from strategies import (
    R04FXCointegrationPairsStrategy,
    R09BollingerFXReversionStrategy,
    S01S02RoundNumberFilterStrategy,
)


def main() -> None:
    profiles = load_exness_profiles()
    cent = profiles["exness-standard-cent"]
    pairs = [(a, b) for a, b, _ in R04_OFFERED_PAIRS]

    t0 = time.time()
    d1_data, d1_audit = load_fx_with_spreads(
        EXNESS_FX_15,
        "D1",
        start_utc="2015-01-01T00:00:00Z",
        end_utc="2024-12-31T23:59:59Z",
    )
    print(f"Loaded D1 15 FX in {time.time() - t0:.2f}s")
    for s, info in sorted(d1_audit.items()):
        if info["coverage_pct"] > 0:
            print(
                f"  {s}: {info['source']} cov={info['coverage_pct']}% med_sp={info['median_spread']:.6f}"
            )
    fallbacks = [s for s, info in sorted(d1_audit.items()) if info["coverage_pct"] == 0]
    print(f"  Fallback crosses ({len(fallbacks)}): {fallbacks}")

    cfg_d1 = make_bt_config("D1", EXNESS_FX_15)
    eng = BacktestEngine(cent, cfg_d1)

    slice_d1 = {k: v.iloc[:600].reset_index(drop=True) for k, v in d1_data.items()}
    for label, factory in [
        (
            "R04",
            lambda: R04FXCointegrationPairsStrategy(
                pairs=pairs, coint_window=120, z_entry=2.0, adf_crit=-3.04
            ),
        ),
        (
            "R09_mean",
            lambda: R09BollingerFXReversionStrategy(
                bb_window=20, z_entry=2.0, geom="mean_target"
            ),
        ),
        (
            "R09_atr",
            lambda: R09BollingerFXReversionStrategy(
                bb_window=20, z_entry=2.0, geom="atr_stop"
            ),
        ),
        (
            "R09_z0",
            lambda: R09BollingerFXReversionStrategy(
                bb_window=20, z_entry=2.0, geom="unconstrained_z0"
            ),
        ),
        (
            "S01_R09",
            lambda: S01S02RoundNumberFilterStrategy(
                R09BollingerFXReversionStrategy(
                    bb_window=20, z_entry=2.0, geom="atr_stop"
                )
            ),
        ),
        (
            "S01_T01",
            lambda: S01S02RoundNumberFilterStrategy(
                T01TSMOMStrategy(lookback_bars=60, rebalance_every_bars=5),
                mode="breakout_beyond",
            ),
        ),
    ]:
        t1 = time.time()
        ok, msg = verify_no_lookahead(eng, slice_d1, factory)
        print(f"Lookahead {label}: ok={ok} ({time.time() - t1:.2f}s) {msg}")
        assert ok, f"Lookahead failed for {label}: {msg}"

    # Full 10y D1 speed test
    t2 = time.time()
    res_r09 = eng.run(
        d1_data,
        R09BollingerFXReversionStrategy(bb_window=20, z_entry=2.0, geom="atr_stop"),
    )
    print(
        f"Full 10y D1 R09_atr run: {time.time() - t2:.2f}s, "
        f"trades={res_r09.metrics['trade_count']}, skipped={len(res_r09.skipped)}, "
        f"sharpe={res_r09.metrics['sharpe']:.3f}, ret={res_r09.metrics['total_return']:.3%}"
    )

    t3 = time.time()
    res_r04 = eng.run(
        d1_data,
        R04FXCointegrationPairsStrategy(
            pairs=pairs, coint_window=120, z_entry=2.0, adf_crit=-3.04
        ),
    )
    print(
        f"Full 10y D1 R04 run: {time.time() - t3:.2f}s, "
        f"trades={res_r04.metrics['trade_count']}, skipped={len(res_r04.skipped)}, "
        f"sharpe={res_r04.metrics['sharpe']:.3f}, ret={res_r04.metrics['total_return']:.3%}"
    )

    # Check H4 spread join coverage
    h4_data, h4_audit = load_fx_with_spreads(
        EXNESS_FX_15,
        "H4",
        start_utc="2015-01-01T00:00:00Z",
        end_utc="2024-12-31T23:59:59Z",
    )
    print(f"H4 EURUSD spread coverage: {h4_audit['EURUSD']}")


if __name__ == "__main__":
    main()

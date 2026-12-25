import json, math
from apexbt import deflated_sharpe_ratio
from common import BARS_PER_YEAR, RESULTS_DIR

for sym in ["XAUUSD", "XAGUSD"]:
    d = json.loads((RESULTS_DIR / f"{sym}.json").read_text())
    print(
        f"================ {sym} (global_trials={d['total_trials_global']}, sym_trials={d['total_trials_symbol']}) ================"
    )
    for k, v in d["verdicts"].items():
        print(
            f"  {k}: verdict={v['verdict']} best={v.get('best_config')} ({v.get('best_timeframe')})"
        )
        for nom in v.get("nominations", []):
            m1, m15, m2 = nom["dev_1x"], nom["dev_15x"], nom["dev_2x"]
            hm = nom["holdout"]["metrics"]
            bpy = BARS_PER_YEAR[nom["timeframe"]]
            dsr_null = deflated_sharpe_ratio(
                m1["sharpe"],
                d["total_trials_global"],
                max(10, m1["n_obs"]),
                m1.get("skew", 0.0),
                m1.get("excess_kurtosis", 0.0),
                sr_var=None,
                annualized=True,
                bars_per_year=bpy,
            )
            print(
                f"    - {nom['timeframe']} {nom['config_id']} [{nom['holdout_status']}]"
            )
            print(
                f"      Dev 1x/1.5x/2x SR: {m1['sharpe']:+.3f} / {m15['sharpe']:+.3f} / {m2['sharpe']:+.3f} | "
                f"Ret={m1['total_return'] * 100:+.1f}% CAGR={m1.get('cagr', 0) * 100:+.1f}% PF={m1['profit_factor']:.2f} "
                f"MaxDD={m1['max_drawdown'] * 100:.1f}% DD5/20={m1['max_dd_5d'] * 100:.1f}%/{m1['max_dd_20d'] * 100:.1f}% "
                f"Tr={m1['trade_count']} Halts={m1.get('daily_dd_halts', 0)} Skip={m1.get('skip_breakdown', {})}"
            )
            print(
                f"      DSR(emp_var)={nom['dsr_global']['dsr']:.3f} (E[maxSR]={nom['dsr_global']['expected_max_sr']:.2f}) | "
                f"DSR(null_var)={dsr_null.dsr:.3f} (E[maxSR]={dsr_null.expected_max_sr:.2f})"
            )
            print(
                f"      HO ({nom['holdout']['holdout_start'][:10]}..{nom['holdout']['holdout_end'][:10]}, rawBH={nom['holdout']['raw_underlying_return'] * 100:+.1f}%): "
                f"SR={hm['sharpe']:+.3f} Ret={hm['total_return'] * 100:+.1f}% PF={hm['profit_factor']:.2f} "
                f"MaxDD={hm['max_drawdown'] * 100:.1f}% DD5/20={hm['max_dd_5d'] * 100:.1f}%/{hm['max_dd_20d'] * 100:.1f}% "
                f"Tr={hm['trade_count']} Skip={hm.get('skip_breakdown', {})}"
            )
    print("  --- SB01 Session Breakout (Cent) ---")
    for tf in ["H1", "M15"]:
        p = RESULTS_DIR / f"dev_{sym}_{tf}_exness-standard-cent.json"
        if p.exists():
            dd = json.loads(p.read_text())
            sbs = [t for t in dd["all_trials"] if t["family"] == "SB01_SESSION_BO"]
            for sb in sorted(sbs, key=lambda x: x["sharpe"], reverse=True):
                print(
                    f"    {tf} {sb['config_id']}: SR={sb['sharpe']:+.3f}, Ret={sb['total_return'] * 100:+.1f}%, Tr={sb['trade_count']}"
                )
    print("  --- Benchmarks (Cent) ---")
    for tf in ["D1", "H4", "H1", "M15"]:
        ts = d["timeframe_summaries"].get(f"{tf}__exness-standard-cent", {})
        b = ts.get("benchmarks", {})
        print(
            f"    {tf}: T03={b.get('BENCH_T03', {}).get('sharpe', 0):+.2f} | "
            f"T01={b.get('BENCH_T01_DEFAULT', {}).get('sharpe', 0):+.2f} | "
            f"BH_eng={b.get('BENCH_BUY_AND_HOLD', {}).get('sharpe', 0):+.2f} | "
            f"RawBH={b.get('RAW_UNDERLYING_BH', {}).get('sharpe', 0):+.2f} ({b.get('RAW_UNDERLYING_BH', {}).get('total_return', 0) * 100:+.1f}%)"
        )
    print("  --- Regime breakdown of top Cent H4 & D1 ---")
    for tf in ["H4", "D1", "H1"]:
        ts = d["timeframe_summaries"].get(f"{tf}__exness-standard-cent", {})
        tops = ts.get("top_diagnostics", [])
        if tops:
            print(
                f"    {tf} {tops[0]['spec']['config_id']}: {tops[0].get('regime_breakdown', {})}"
            )

# Part IV — Strategy Lead Verification

| Field | Value |
| --- | --- |
| Programme | Project APEX Strategy Lead Verification |
| Deliverable | Part IV — independent verification of six reported leads |
| Verification pin | `origin/develop` at `fb6e8707c11cb2064d917b7de422c0822bb8d1d8` |
| Date | 2026-12-25 (UTC) |
| Companion | [`docs/audits/VISUAL-ANALYTICS-GAP-AUDIT.md`](../audits/VISUAL-ANALYTICS-GAP-AUDIT.md) |

This note independently checks six reported leads against files, configs, and recorded results on the pin. It distinguishes:

- **Verified repo fact:** present in committed files or reproduced by a command on this VM.
- **Recorded research result:** a number published in a committed APEX report. This VM did not re-run the underlying backtest.
- **Unverified / not re-executable here:** the claim cannot be recomputed because parquet, the original WP-10 runner output, or another required input is absent.

No new performance claim is made. No strategy is promoted. Live and demo execution remain hard-locked. `trade_management_enabled` remains default `False`. `ExecutionInterlock` remains locked.

This VM had no Exness parquet tree (`/workspace/apex-research/exness-data` absent; `research/gate3/data/parquet/` absent). WP-10 and Gate 3B figures below are therefore **recorded results**, not freshly recomputed Sharpe ratios.

---

## 1. Lead summary

| # | Reported lead | Verdict on this pin |
| --- | --- | --- |
| 1 | BTC 4-hour Donchian Sharpe 1.47 → 0.87 after execution friction | **Recorded WP-10 result, rounded.** Exact committed figures are 1.465 → 0.871. Not re-run here. |
| 2 | BTC momentum Sharpe 1.00 → 0.73 | **Recorded WP-10 result, rounded.** Exact committed figures are 1.001 → 0.732 for `P2_BTCUSD_ROC_H4_CENT`. Not re-run here. |
| 3 | BTC volatility expansion under stressed execution | **Recorded.** WP-10 stress Sharpe 0.929 on the development window; Gate 3B holdout remains a separate, weaker result. Not re-run here. |
| 4 | NZDJPY under stressed execution | **Recorded.** WP-10 stress Sharpe 0.288 on the development window; Gate 3B 2.5x spread stress remains positive. Not re-run here. |
| 5 | Gold (`XAUUSD`) weekend-boundary session-mapping execution defect | **Historical defect verified in the WP-10 report and in pre-PR-#21 simulator code. Current `src/apex/` execution path accepts the boundary bars.** No code change in this deliverable. |
| 6 | USDJPY Asian breakout (`P3_USDJPY_ORBASIA_M15_STD`) | **Suspended research candidate pending independent validation.** Registry still labels it SHADOW MODE; WP-10 and Exness cross-check flag it as the weakest execution / data-source candidate. |

---

## 2. BTC 4-hour Donchian (Sharpe 1.47 → 0.87)

### Reported claim

BTC 4-hour Donchian Sharpe falls from 1.47 to 0.87 after execution friction.

### Verified repo facts

The committed WP-10 table records `T09_BTC_H4_CENT` on the development window `2021-09-13 → 2024-12`:

| Field | Value | Source |
| --- | --- | --- |
| apexbt Sharpe | 1.465 | `docs/engineering/streams/exec-simulation-report.md` §2.1 |
| WP-10 Base Sharpe | 0.871 | same |
| WP-10 Stress Sharpe | 0.850 | same |
| Trades | 265 | same |
| Mean entry slip | 2.06 bps | same |

The reported 1.47 → 0.87 figures are rounded forms of 1.465 → 0.871.

Other committed T09 H4 numbers are **different experiments** and must not be substituted for the WP-10 pair:

| Source | Window / protocol | Sharpe |
| --- | --- | ---: |
| `research/gate3/strategies/A-trend/report.md` | Gate 3 Cent H4 walk-forward OOS | 0.796 |
| same | Gate 3 Cent H4 holdout | 0.857 |
| `research/gate3b/btc/report.md` | T09 H4 replication at 15% financing | 0.58 |
| `research/exness-crosscheck/REPORT.md` | Exness vs reference, T09 BTC H4 dev | 1.30 Exness / 1.06 reference |
| `research/live/forecasts/T09_btc_cent_forecast.json` | `T09_BTC_D1_CENT` OOS summary, not H4 | 0.8686 |

### Status

- Rounding 1.465 → 1.47 and 0.871 → 0.87: **verified against the WP-10 report**.
- Independent recomputation of those Sharpes on this VM: **not done** (parquet absent).
- Treating 1.47 as a Gate 3 walk-forward result: **incorrect**. Gate 3 published 0.796 for that protocol.

---

## 3. BTC momentum (Sharpe 1.00 → 0.73)

### Reported claim

BTC momentum Sharpe falls from 1.00 to 0.73.

### Verified repo facts

The matching committed WP-10 row is `P2_BTCUSD_ROC_H4_CENT` (`BTCUSD H4`, eval start 2021-11-02):

| Field | Value | Source |
| --- | --- | --- |
| apexbt Sharpe | 1.001 | `docs/engineering/streams/exec-simulation-report.md` §2.1 |
| WP-10 Base Sharpe | 0.732 | same |
| WP-10 Stress Sharpe | 0.643 | same |
| Trades | 315 | same |

The reported 1.00 → 0.73 figures are rounded forms of 1.001 → 0.732.

Different recorded BTC momentum numbers:

| Source | Protocol | Sharpe |
| --- | --- | ---: |
| `research/gate3b/btc/results/holdout_results.json` | H4 `ROC_EXITS` fixed-config dev OOS | 1.4109493215325475 |
| same | holdout base | 0.689254360288006 |
| `research/live/forecasts/shadow_candidates_p1_p3_forecast.md` | reproduced Gate 3B fixed-config dev OOS | 1.4109 |
| `research/exness-crosscheck/REPORT.md` | P2 BTC ROC H4 Exness dev | 0.85 |

### Status

- WP-10 1.001 → 0.732: **recorded**.
- Equating that pair with Gate 3B 1.41 / 0.69: **incorrect**. Those are different windows, financing, and cost models.
- Recomputation on this VM: **not done**.

---

## 4. BTC volatility expansion under stressed execution

### Reported claim

BTC volatility expansion under stressed execution.

### Verified repo facts

WP-10 development window, `P3_BTCUSD_VOLEXP_H4_CENT`:

| Scenario | Sharpe | Return % | Source |
| --- | ---: | ---: | --- |
| apexbt | 1.393 | 61.28 | WP-10 §2.1 |
| WP-10 Base | 0.954 | 60.55 | same |
| WP-10 Stress (`spread_stress_mult=1.5`, latency 150 ms, 1% reject rate) | 0.929 | 58.70 | same |

WP-10 previously viewed holdout consistency check:

| Scenario | Sharpe | Source |
| --- | ---: | --- |
| apexbt | 0.523 | WP-10 §2.2 |
| WP-10 Base | 0.421 | same |
| WP-10 Stress | 0.383 | same |

Gate 3B recorded stress, which is spread/financing stress inside `apexbt`, not WP-10 stressed execution:

| Split | 1.0x | 1.5x | 2.0x | Source |
| --- | ---: | ---: | ---: | --- |
| H4 `VOLEXP_EXITS` fixed-config dev | 1.8242 | 1.8035 | 1.7497 | `research/gate3b/btc/results/holdout_results.json` |
| H4 `VOLEXP_EXITS` holdout | 0.4087 | 0.3990 | 0.3898 | same |
| H1 `VOL_EXP` holdout | −0.1596 | −0.2129 | −0.2514 | same |

`research/gate3b/btc/report.md` rejected H1 `VOL_EXP` after a negative holdout and kept H4 `VOLEXP_EXITS` on watchlist only. Combined DSR remains below the admission bar.

### Status

- WP-10 stressed development Sharpe 0.929: **recorded**. The candidate stays positive in that WP-10 window.
- Holdout deterioration is **also recorded**, and is a separate issue from WP-10 friction.
- Recomputation on this VM: **not done**.

---

## 5. NZDJPY under stressed execution

### Reported claim

NZDJPY under stressed execution.

### Verified repo facts

The live-shadow config is `P1_NZDJPY_SQZ_H4_STD` (`src/apex/strategies/factory.py`, `research/live/src/apexlive/registry.py`).

WP-10 development window:

| Scenario | Sharpe | Return % | Max DD % | Source |
| --- | ---: | ---: | ---: | --- |
| apexbt | 0.628 | 12.61 | −6.38 | WP-10 §2.1 |
| WP-10 Base | 0.500 | 10.83 | −6.63 | same |
| WP-10 Stress | 0.288 | 5.84 | not listed in the stress DD column of §2.1 | same |

WP-10 holdout consistency check: apexbt 0.599, Base 0.525, Stress 0.435.

Gate 3B FX-crosses Standard H4 `SQZ_p60_fixed_2p5r`:

| Item | Value | Source |
| --- | --- | --- |
| Dev OOS Sharpe | +0.47 | `research/gate3b/fx-crosses/report.md` |
| Stress SR 1.5x / 2.0x / 2.5x | +0.26 / +0.20 / +0.08 | same |
| Clean holdout 1.0x / 2.0x / 2.5x | +0.72 / +0.22 / +0.15 | same |
| Forecast reproduction | 0.4679 Sharpe, 243 trades | `research/live/forecasts/shadow_candidates_p1_p3_forecast.md` |

Z-audit overturned the Gate 3B `ADMIT-CANDIDATE` label to watchlist because full-ledger DSR is 0.000 (`research/registry/strategy_registry.md`).

### Status

- NZDJPY remains positive under WP-10 stressed execution on the recorded development window (Sharpe 0.288) and under Gate 3B 2.5x spread stress (+0.08).
- Positive stressed Sharpe is **not** a validation result. DSR remains below 0.95.
- Recomputation on this VM: **not done**.

---

## 6. Gold (`XAUUSD`) weekend-boundary session-mapping defect

### Reported claim

Gold weekend-boundary session-mapping execution defect.

### 6.1 Historical defect — verified as a recorded WP-10 finding

`docs/engineering/streams/exec-simulation-report.md` §3 item 4:

> 4 of 347 trades were rejected with `market_closed:weekend` because Exness's XAUUSD H4 feed emits bars at Friday 22:00 UTC / Sunday 20:00 UTC boundary timestamps.

WP-10 §2.1 records `P1_XAUUSD_T09_H4_CENT` base rejections = 4.

Pre-fix simulator code at `536f9da` (`feat(simulation): implement WP-10 realistic execution simulator`) used:

```python
def is_weekend_bar(ts: datetime) -> bool:
    wd = ts.weekday()
    if wd == 5:
        return True
    if wd == 6 and ts.hour < 21:
        return True
    return wd == 4 and ts.hour >= 22
```

Under that rule, Friday 22:00 UTC and Sunday 20:00 UTC are weekend closures. That matches the WP-10 reject reason.

The committed live fixture `research/live/tests/fixtures/xauusd_h4_fixture.csv` contains **57** Sunday 20:00 UTC H4 bars and **0** Friday 22:00 UTC bars (Friday hours present: 00, 04, 08, 12, 16, 20). Sunday 20:00 is therefore independently visible in Git. Friday 22:00 is asserted by the WP-10 report and by `EXNESS_METALS_SCHEDULE` comments; the full Exness parquet needed to recount Friday 22:00 bars is not on this VM.

### 6.2 Current `src/apex/` behaviour — independently probed on this pin

PR #21 (`377500d` / merge `784ff83`) added `EXNESS_METALS_SCHEDULE` and wired it into simulation. On this pin:

- `src/apex/data/sessions.py` defines `EXNESS_METALS_SCHEDULE` with `session_close_hour_utc=23`, `session_reopen_sunday_hour_utc=20`, `allow_friday_close_boundary_bar=True`.
- `resolve_broker_session_schedule("XAUUSD")` returns that schedule.
- `ApexPipeline` passes `resolve_broker_session_schedule(sym, broker_name)` into `InstrumentSimSpec.from_symbol_spec` (`src/apex/runtime/pipeline.py`).
- `RealisticExecutionSimulator` calls `is_weekend_bar(..., symbol=spec.symbol, schedule=spec.session_schedule)`.
- `tests/integration/test_runtime_e2e.py::test_xauusd_h4_weekend_boundary_session_schedule_fix` asserts Friday 22:00 and Sunday 20:00 are in session and fill, while Saturday 12:00 and Sunday 08:00 do not.

Command run on this VM after `uv sync --locked --python 3.11`:

```text
resolve XAUUSD -> EXNESS_METALS_SCHEDULE
Friday 22:00 H4, auto XAUUSD session: True
Sunday 20:00 H4, auto XAUUSD session: True
Saturday 12:00 / Sunday 08:00: False
Simulator fill Friday 20:00, Friday 22:00, Sunday 20:00: FILLED
Simulator Saturday 12:00 and Sunday 08:00: REJECTED market_closed:weekend
Default DQ gate Friday 20:00 -> Sunday 20:00 XAUUSD H4: healthy
Default DQ gate Friday 22:00 -> Sunday 20:00 XAUUSD H4: healthy
```

`DEFAULT_FX_METALS_SCHEDULE` still rejects Friday 22:00. EURUSD Friday 22:00 remains closed. The metals exception is symbol-specific.

### 6.3 Frozen research engines

`research/gate3/harness` (`apexbt`) and `research/live` (`apexlive`) do not implement the WP-10 `market_closed:weekend` reject. They apply weekend-gap slippage via `is_weekend_gap_bar`. Those engines are frozen reference implementations for this task and were **not modified**.

The WP-10 defect was in production simulation (`src/apex/simulation/`), not in the frozen harness fill path.

### 6.4 Residual notes that are not the original execution defect

These observations are recorded for completeness. They did **not** reproduce the WP-10 reject on the current wired path, so this deliverable does not change code.

1. `is_weekend_bar(ts)` with no `symbol` and no `schedule` still uses the pre-fix rule (`Friday hour >= 22`, `Sunday hour < 21`). The simulator always passes `symbol=spec.symbol`.
2. `FailClosedDataQualityGate` in `ApexPipeline` is constructed with no `session_schedules`. Gap classification then uses `DEFAULT_FX_METALS_SCHEDULE`. On the probed Friday→Sunday gold gaps, DQ still passed because default weekend-gap hours are Friday ≥ 17:00 to Sunday ≥ 20:00.
3. `_resolve_schedule()` in `sessions.py` does not call `resolve_broker_session_schedule()`. `is_bar_in_session()` does.

### 6.5 Remediation decision

| Location | Defect present on this pin? | Action |
| --- | --- | --- |
| `src/apex/` execution / session mapping | **No.** Boundary bars fill; Saturday remains closed. Existing regression test covers the WP-10 case. | No code change |
| `research/gate3/harness` | Not the WP-10 reject path; frozen | No change |
| `research/live` | Not the WP-10 reject path; frozen | No change |

The historical WP-10 4/347 reject count remains a recorded result of the pre-fix simulator. It is not evidence that current `develop` still rejects those bars.

---

## 7. USDJPY Asian breakout (`P3_USDJPY_ORBASIA_M15_STD`)

### Instruction for this lead

Record as a **suspended research candidate pending independent validation**.

### Verified repo facts

| Item | Value | Source |
| --- | --- | --- |
| Runtime id | `P3_USDJPY_ORBASIA_M15_STD` | `src/apex/strategies/factory.py` |
| Spec | `ORBASIA_0_6_time_stop`, Asian range 00:00–06:00 UTC | same; `research/live/src/apexlive/registry.py` |
| Registry stage today | `SHADOW MODE` | `research/registry/strategy_registry.json` `G3B-USDJPY-ORBASIA` |
| Registry note | stage-skipped past Stage 5; DSR < 0.95 | same |
| Gate 3B Standard OOS | Sharpe +0.71, 464 trades, 119 min-lot skips | `research/gate3b/fx-majors/report.md` |
| Fixes re-run | Sharpe +0.71 / 0.707, 464 trades | `research/gate3b/fixes/REPORT.md`; forecast table |
| Exness cross-check | HistData dev Sharpe 0.65 vs Exness 0.01; flagged | `research/exness-crosscheck/REPORT.md` |
| WP-10 Base dev | Sharpe 0.116, return +1.69% | WP-10 §2.1 |
| WP-10 Stress dev | Sharpe 0.006, return −1.34% | same |
| WP-10 assessment | does not survive realistic execution friction in development | WP-10 §3 item 2 |

The registry has **not** been edited by this deliverable (`research/registry/` is outside the authorized file set). The research status recorded here is:

**`P3_USDJPY_ORBASIA_M15_STD` is a suspended research candidate pending independent validation.**

Reasons already present in the repository:

1. Combined DSR < 0.95; Stage 5 was skipped.
2. Exness development Sharpe collapsed to 0.01 versus HistData 0.65.
3. WP-10 stressed development Sharpe is 0.006 with negative return.
4. Gate 3B itself labelled the Asian ORB weaker than London ORB and below the T03 benchmark.

Shadow logging may continue as exploratory observation. That is not independent validation and is not a promotion.

---

## 8. What this verification did not do

- Did not re-run WP-10, Gate 3B, or the Exness cross-check.
- Did not modify `HANDOVER.md`, `docs/governance/task-registry.json`, `research/visual_analytics/`, `research/dual_run/`, `research/gate3/harness`, or `research/live`.
- Did not change risk limits, unlock `ExecutionInterlock`, or enable `trade_management_enabled`.
- Did not rewrite `research/registry/strategy_registry.json`. The suspended status above is a Part IV research finding, not a registry mutation.

---

## 9. Evidence index

| Path | Role |
| --- | --- |
| `docs/engineering/streams/exec-simulation-report.md` | WP-10 recorded Sharpe, reject counts, gold session note |
| `research/gate3/strategies/A-trend/report.md` | Gate 3 T09 numbers |
| `research/gate3b/btc/report.md` and `results/holdout_results.json` | BTC ROC / VOLEXP recorded results |
| `research/gate3b/fx-crosses/report.md` | NZDJPY Gate 3B stress and holdout |
| `research/gate3b/fx-majors/report.md` | USDJPY Asian ORB Gate 3B numbers |
| `research/exness-crosscheck/REPORT.md` | Exness vs HistData flag for Asian ORB |
| `research/live/forecasts/shadow_candidates_p1_p3_forecast.md` | Reproduced development OOS table |
| `research/registry/strategy_registry.md` | Current lifecycle labels |
| `src/apex/data/sessions.py` | Current metals session schedule |
| `src/apex/simulation/models.py` | Current `is_weekend_bar` |
| `src/apex/runtime/pipeline.py` | Runtime schedule wiring |
| `tests/integration/test_runtime_e2e.py` | Existing gold boundary regression test |
| `research/live/tests/fixtures/xauusd_h4_fixture.csv` | Sunday 20:00 bars present in Git |

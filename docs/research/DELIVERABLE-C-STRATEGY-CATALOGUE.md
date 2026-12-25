# Deliverable C — Strategy Catalogue

| Field | Value |
| --- | --- |
| Programme | Project APEX Adaptive Strategy Discovery & Live-Trading Readiness |
| Deliverable | C — Strategy Catalogue |
| Date | 2026-12-25 (UTC) |
| Base commit | `origin/develop` at `eaf0e4209ecc858761eb897268253490a4dd94d1` |
| Scope | Research documentation only. No new backtests, no broker connections, no orders. |
| Companion documents | [Deliverable D](DELIVERABLE-D-INSTRUMENT-SUITABILITY-MATRIX.md), [Deliverable E](DELIVERABLE-E-ADAPTIVE-SELECTION-ARCHITECTURE.md) |
| Governance | [`docs/governance/research-governance.md`](../governance/research-governance.md) |
| Lifecycle source | Audit brief Part XV, as recorded in [`research/registry/strategy_registry.md`](../../research/registry/strategy_registry.md) |

This catalogue systematically covers the **12 required strategy families** and the **required methods**. It is a discovery and admission document. It does **not** ratify any strategy for paper or live trading.

**Nothing in this repository is authorized to place orders.** `apex.execution.ExecutionInterlock` keeps live and demo routing hard-locked. `ApexPipeline` refuses `LIVE_BROKER` mode.

---

## 0. How to read this catalogue

### 0.1 Three evidence layers (mandatory distinction)

Every claim in this document belongs to one of three layers. Mixing them is a research-integrity failure.

| Layer | Meaning | How it is labelled |
| --- | --- | --- |
| **(a) APEX in-repo** | What Project APEX has already implemented, tested, audited, or ported, with exact file paths and recorded metrics. | `APEX (a)` plus a path. |
| **(b) Literature hypothesis** | Established academic or institutional findings, cited only where the primary source is known. Figures quoted from a paper are **reported by that source**, not independently reproduced here unless an APEX report already did so. | `LIT (b)` plus author, year, venue. |
| **(c) Untested hypothesis** | An idea that has not been validated on Exness out-of-sample data under APEX owner limits. | `UNTESTED (c)`. Requires Exness OOS validation before any promotion. |

Placeholder numbers, reconstructed citations, and invented backtest figures are forbidden. If a source was not verified in Gates 1–2, that status is retained.

### 0.2 Formal 12-stage lifecycle (Part XV)

A candidate **must never skip stages**. No candidate in this catalogue is labelled `PRODUCTION APPROVED`.

| Stage | Name | Meaning in APEX |
| ---: | --- | --- |
| 1 | `DISCOVERED` | Named and sourced. No APEX test. |
| 2 | `UNDER INVESTIGATION` | Literature or in-repo work is open; evidence incomplete. |
| 3 | `RESEARCH VERIFIED` | Primary sources checked; used as diagnostic/benchmark, not as a live edge. |
| 4 | `BACKTEST VALIDATED` | Pre-registered in-sample / walk-forward tests completed and reviewed. |
| 5 | `OUT-OF-SAMPLE VALIDATED` | Clean OOS plus multiple-testing bar (combined DSR ≥ 0.95) passed. |
| 6 | `EXECUTION SIMULATED` | Realistic fill, spread, latency, and swap simulation completed as a promotion gate. |
| 7 | `SHADOW MODE` | Prospective paper decisions logged; no broker orders. |
| 8 | `PAPER TRADING` | Demo broker paper trading after owner approval. |
| 9 | `PRODUCTION CANDIDATE` | Paper evidence complete; awaiting production ratification. |
| 10 | `PRODUCTION APPROVED` | Owner-approved live operation. **Zero candidates.** |
| 11 | `SUSPENDED` | Previously active; halted pending review. |
| 12 | `REJECTED` | Failed evidence, costs, feasibility, or audit. Documented, not silently dropped. |

**Current registry fact (`research/registry/strategy_registry.md`, 2026-12-25):** 0 strategies are `OUT-OF-SAMPLE VALIDATED`. Combined DSR after ~42,000 logged trials is below 0.95 for every candidate. Nine individual strategies, one portfolio allocator, and two zero-authority challengers are running in Stage 7 labelled **SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed)**. That historical stage-skip is recorded as an audit finding (`docs/status/AUDIT-2026-12-25.md`, RES-02). This catalogue does **not** treat those labels as promotion.

WP-10 (`docs/engineering/streams/exec-simulation-report.md`) produced exploratory execution-simulation consistency checks. Those checks are **not** a Stage 6 promotion. The report itself states HOLD pending forward shadow evidence and owner authorization.

### 0.3 Admission, rejection, deferral

| Decision | Rule |
| --- | --- |
| **ADMIT (research only)** | May enter or remain in a research/shadow observation set. Does not authorize capital. |
| **DEFER** | Hypothesis retained for a later track; not implemented as a trading candidate now. |
| **REJECT** | Failed Gate 2/3/3B evidence, costs, feasibility, or audit. Remains rejected unless a new pre-registered experiment is authorized. |
| **DIAGNOSTIC** | Kept as a benchmark or stress test, not as a tradable candidate. |

If no strategy on an instrument passes admission, Deliverable D keeps that instrument `INACTIVE`.

### 0.4 Owner constraints used throughout

From [`docs/project-charter.md`](../project-charter.md) and `src/apex/risk/authority.py`:

- Reference account: **USD 500**
- Risk per trade: **1%**
- Minimum reward-to-risk: **1:2.5** when a target is present
- Maximum concurrent positions: **4**
- Maximum aggregate open risk: **2%**
- Daily drawdown ceiling: **2.5%**
- Rolling breakers (owner-approved 2026-12-25): **4% / 5-day**, **6% / 20-day**
- Timeframes: **D1, H4, H1, M15**

On a $500 account, 1% risk is $5. Whether Exness minimum lots and spreads allow that budget is an empirical question, not an assumption. Gate 2 feasibility (`research/brokers/feasibility.md`) showed that **Exness Standard Cent** is the only documented profile on which metals, energy, and BTC are sizable at D1-scale stops. **NATGAS is not offered on Standard Cent.** Live `contract_specs.json` verification remains pending (see Deliverable D).

### 0.5 What APEX already implemented (layer a)

Production ports live under `src/apex/strategies/`:

| Module | Strategies | Shadow IDs |
| --- | --- | --- |
| `src/apex/strategies/donchian.py` | T09 Donchian ensemble; XAUUSD H4 T09 replica | `T09_BTC_D1_CENT`, `T09_BTC_H4_CENT`, `T09_BTC_H1_CENT`, `BTC_T09_H4_STOP3`, `P1_XAUUSD_T09_H4_CENT` |
| `src/apex/strategies/squeeze.py` | NZDJPY H4 volatility-squeeze breakout | `P1_NZDJPY_SQZ_H4_STD` |
| `src/apex/strategies/btc_challengers.py` | BTC H4 ROC momentum; BTC H4 volatility-expansion | `P2_BTCUSD_ROC_H4_CENT`, `P3_BTCUSD_VOLEXP_H4_CENT` |
| `src/apex/strategies/session_orb.py` | USDJPY M15 London and Asian opening-range breakouts | `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20`, `P3_USDJPY_ORBASIA_M15_STD` |
| `src/apex/regimes/classifier.py` | Causal Q07-style 4-state trend/vol classifier | Used by Gate 3C and runtime |
| `src/apex/selection/selectors.py` | Equal-weight (authority); BMA and Thompson bandit (zero authority) | `M6`, `M3`, `M4` |

Research copies remain under `research/gate3/`, `research/gate3b/`, `research/gate3c/`, and `research/live/`. Parity notes: [`docs/engineering/streams/alpha.md`](../engineering/streams/alpha.md).

---

## 1. Family 1 — Trend following

### 1.1 Family hypothesis

**LIT (b).** Time-series trend following bets that an asset's own past return predicts the sign of its subsequent return. Moskowitz, Ooi and Pedersen, "Time series momentum", *Journal of Financial Economics* 104(2), 2012, document this across futures markets. Hurst, Ooi and Pedersen, "A Century of Evidence on Trend-Following Investing", *Journal of Portfolio Management*, 2017, report a long-sample diversified trend premium. Huang, Li, Wang and Zhou, "Time series momentum: Is it there?", *Journal of Financial Economics* 135(3), 2020, challenge asset-level predictability and find that a historical-mean rule can match TSMOM.

**Why an edge might exist:** slow information diffusion, hedging pressure, and risk-transfer from commercial hedgers to speculators. Those mechanisms are portfolio-level and multi-market. They do not automatically transfer to a 1–4 position retail CFD book.

### 1.2 Methods in this family

#### C-T-MA — Moving-average / EWMAC trend filters

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | Price above a slow average indicates persistent demand; crossovers capture delayed adjustment. |
| Why edge might exist | Same trend premium as TSMOM; MA filters are one implementation of that premium. |
| Suitable instruments and regimes | Cross-asset, **trending** regimes, preferably H4/D1. Weak in ranging FX majors. |
| Required data and infrastructure | OHLC bars; ATR for stops; causal SMA/EMA. Implemented indicators: `src/apex/strategies/indicators.py`. |
| Literature provenance and confidence | Baltas and Kosowski, "Demystifying Time-Series Momentum Strategies", 2013 (SSRN / book chapter), Gate 1 T04/T05. Practitioner: Carver, *Systematic Trading*, 2015. Confidence: moderate as a *filter design*, low as a standalone APEX edge. |
| Cost / execution sensitivity | Slow speeds survive costs better than fast crossovers. Gate 3B showed many H4 MA-cross cells fail 1.5×–2.0× spread stress. |
| Known weaknesses | Whipsaw in ranges; lag at turns; duplicate of T02/T05 exposure (Gate 2). |
| Operational complexity | Low. |
| Current lifecycle | Gate 1 T05/T11: **REJECTED** at Gate 2 as duplicates. Gate 3B reopened MA-cross as an instrument-specific family; no MA-cross cell is `OUT-OF-SAMPLE VALIDATED`. |
| Decision | **REJECT** as an independent family. **DEFER** only as an alternative signal implementation inside a later trend engine, slow speeds only, after a new pre-registered test. |

#### C-T-TSMOM — Vol-adjusted / sign time-series momentum (T01, T02)

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | Sign of the trailing 1–12 month return, optionally scaled by volatility, predicts the next holding period. |
| Why edge might exist | LIT (b) MOP 2012; HOP 2017. Per-market Sharpe in HOP is much smaller than the diversified portfolio Sharpe. |
| Suitable instruments and regimes | Cross-asset D1/H4 trend. HLWZ 2020 Table 9 (as re-checked in Gate 2): EUR/USD 0.03, GBP/USD 0.00, Gold 0.12 over 1986–2015 — weak on APEX instruments. |
| Required data and infrastructure | Long D1 history; vol estimator; cost and swap model. |
| Literature provenance and confidence | High for the diversified futures literature; low for single-instrument retail FX/CFD after costs. |
| Cost / execution sensitivity | Monthly-to-quarterly holds help costs, but $500 / 1% / min-lot constraints dominate on Standard. |
| Known weaknesses | Gate 3 Specialist A (`research/gate3/strategies/A-trend/report.md`): T02 FAIL on Cent D1 (OOS Sharpe 0.072, holdout −0.166). T01 retained as baseline only. |
| Operational complexity | Low to moderate. |
| Current lifecycle | T01 **REJECTED** (benchmark baseline). T02 **REJECTED** (FAIL in Gate 3). T03 historical-mean **RESEARCH VERIFIED** as diagnostic. |
| Decision | **DIAGNOSTIC** (T01/T03). **REJECT** T02 as a tradable candidate. |

#### C-T-DONCHIAN — Donchian / channel breakout ensembles (T08, T09)

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | A close beyond an N-bar high/low starts a directional move; ensembles of lookbacks reduce single-window luck. |
| Why edge might exist | Channel breaks are a classic trend expression (Donchian; Turtle practitioner tradition). Zarattini, Pagani and Barbon, 2025, SSRN abstract 5209907, study a Donchian ensemble on a top-20 crypto rotation — **not** BTC alone. Gate 2 marked T09 PARTIALLY VERIFIED (abstract only). |
| Suitable instruments and regimes | BTCUSD Cent D1/H4/H1; XAUUSD Cent H4. Trending / expansion regimes. |
| Required data and infrastructure | OHLC; ATR trail; Cent contract sizes. Production: `src/apex/strategies/donchian.py`. |
| Literature provenance and confidence | Practitioner / working-paper for crypto. APEX Gate 3: T09 BTC Cent **MARGINAL**, DSR 0.18–0.39, below 0.95. |
| Cost / execution sensitivity | Gate 3: 2× cost-robust on BTC Cent. Standard BTC infeasible (min-lot). WP-10 exploratory replay reduced Sharpe versus bar-level `apexbt` but did not flip core candidates negative in the reported windows. |
| Known weaknesses | Combined DSR 0.0000 at project-wide N. Holdout for T09 is partially contaminated. Exness cross-check (`research/exness-crosscheck/REPORT.md`) flagged T09 BTC H4 as magnitude-sensitive across Binance vs Exness. |
| Operational complexity | Low to moderate (ensemble state, ATR trail). |
| Current lifecycle | T09 **SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed)**. T08 **REJECTED** at Gate 2 as a standalone candidate. |
| Decision | **ADMIT (research / shadow observation only)** for the already-ported T09 BTC and XAUUSD H4 cells. Not production. Not `OUT-OF-SAMPLE VALIDATED`. |

### 1.3 Family summary

| Item | Value |
| --- | --- |
| Suitable instruments | BTCUSD (Cent), XAUUSD (Cent H4); JPY crosses as secondary trend vehicles (Deliverable D). |
| Unsuitable | Most FX majors after Gate 3B; Standard metals/energy/BTC at $500. |
| Family decision | Trend remains the **least-rejected** directional family, still unvalidated. |

---

## 2. Family 2 — Momentum

### 2.1 Family hypothesis

**LIT (b).** Cross-sectional momentum: Jegadeesh and Titman, "Returns to Buying Winners and Selling Losers", *Journal of Finance* 48(1), 1993 (canonical; Gate 1 noted the paper was not directly retrieved in Gate 1 searches). Currency momentum: Menkhoff, Sarno, Schmeling and Schrimpf, "Currency momentum strategies", *Journal of Financial Economics* 106(3), 2012. Momentum crashes: Daniel and Moskowitz, *Journal of Financial Economics* 122(2), 2016. Volatility-scaled momentum: Barroso and Santa-Clara, *Journal of Financial Economics* 116(1), 2015.

**Why an edge might exist:** under-reaction, then delayed over-reaction. Crashes cluster in rebounds after panics.

### 2.2 Methods

#### C-M-ROC — Rate-of-change momentum with a trend filter

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | Intermediate-horizon ROC, gated by a slower trend filter, captures continuation while avoiding some range noise. |
| Why edge might exist | Time-series momentum at a shorter horizon than 12-month TSMOM. |
| Suitable instruments and regimes | BTCUSD Cent H4 (Gate 3B). Trending crypto regimes. |
| Required data and infrastructure | OHLC; ROC; SMA/trend gate; trailing stop. Production: `src/apex/strategies/btc_challengers.py` (`BtcRocTrendStrategy`). |
| Literature provenance and confidence | Family literature is strong; this exact ROC_EXITS rule is an APEX Gate 3B reopened hypothesis, not a published specification. |
| Cost / execution sensitivity | Gate 3B BTC: H4 ROC_EXITS stayed positive at 2.0× costs in development. WP-10 exploratory: Sharpe declined versus `apexbt` but remained positive in the reported windows. Financing is material on BTC. |
| Known weaknesses | Combined DSR < 0.95. Holdout Sharpe 0.69 with max DD ~16% (registry). Must be judged against T09 on a drawdown-adjusted basis (Gate 3B Z-audit). |
| Operational complexity | Low to moderate. |
| Current lifecycle | `G3B-BTC-ROC` **SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed)**. |
| Decision | **ADMIT (research / shadow observation only)** as a T09 challenger. Not a replacement. |

#### C-M-XS — Cross-sectional FX or crypto momentum

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | Rank currencies (or coins) by recent return; long winners, short losers. |
| Why edge might exist | Menkhoff et al. 2012; Liu, Tsyvinski and Wu, "Common Risk Factors in Cryptocurrency", *Journal of Finance* 77(2), 2022. |
| Suitable instruments and regimes | Needs a wide cross-section. APEX has at most 4 concurrent positions. |
| Required data and infrastructure | Simultaneous multi-pair bars, ranking, two-sided books. |
| Literature provenance and confidence | High for the published cross-sections; not capturable at APEX size. |
| Cost / execution sensitivity | High turnover plus two-sided spreads. |
| Known weaknesses | Gate 2: M02 eliminated as standalone (needs many currencies). M06 unusable with one coin and infeasible at min lot on $500. |
| Operational complexity | High relative to APEX constraints. |
| Current lifecycle | M01, M02, M06 **REJECTED**. |
| Decision | **REJECT** as a tradable APEX strategy. Literature retained as background. |

#### C-M-CARRY — FX carry and commodity basis (related momentum/risk-premium)

Carry is catalogued here because Gate 1 placed M03/M09 with momentum/FX factors. It is also a macro family (Family 9).

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | High-yield currencies outperform low-yield currencies on average; commodity futures earn roll/basis premia. Lustig, Roussanov and Verdelhan, "Common Risk Factors in Currency Markets", *Review of Financial Studies* 24(11), 2011. Szymanowska, de Roon, Nijman and van den Goorbergh, *Journal of Finance* 69(1), 2014. |
| Why edge might exist | Compensation for crash and liquidity risk. |
| Suitable instruments and regimes | G10 FX; WTI/Brent futures. CFD swaps and no-expiry oil CFDs change the payoff. |
| Required data and infrastructure | Lagged rate differentials (`CARRY_3M_DIFF`); live MT5 swaps; futures curve for basis. |
| Literature provenance and confidence | High for institutional FX/futures; Gate 2 noted post-2008 decay reports. |
| Cost / execution sensitivity | Gate 3 Specialist B (`research/gate3/strategies/B-carry/REPORT.md`): retail swap markup consumes a large share of G10 carry; concentrated carry Sharpe −0.296 on Cent D1. M09 FAIL: CFDs do not collect physical roll yield. |
| Known weaknesses | Negative skew; M07 crash diagnostic required. GBPJPY H4 carry-tilt was 100% long in 2013–2024 (Z-audit). |
| Operational complexity | Moderate (swap model, crash stress). |
| Current lifecycle | M03, M09 **REJECTED** (FAIL in Gate 3). M07 **RESEARCH VERIFIED** diagnostic. `G3B-GBPJPY-CARRY` **UNDER INVESTIGATION** / WATCHLIST. |
| Decision | **REJECT** standalone carry books. **DEFER** carry as a tilt only after live swap verification and a negative-carry stress. GBPJPY cell stays investigation, not shadow. |

#### C-M-VOLSCALE — Volatility-scaled momentum

Gate 2 eliminated M08 as a separate candidate. Gate 3 rejected the EWMA vol-scaling overlay (DR-04) because it degraded Sharpe on Cent and caused min-lot collapse on Standard. Fixed-fractional ATR sizing already normalizes per-trade volatility (`src/apex/risk/sizing.py`).

**Decision:** **REJECT** as a separate strategy. Sizing stays in the risk authority.

### 2.3 Family summary

Momentum as a **cross-sectional** book is rejected under APEX constraints. **Time-series ROC** on BTCUSD Cent H4 is a shadow challenger only. Carry is rejected as a standalone book.

---

## 3. Family 3 — Mean reversion

### 3.1 Family hypothesis

**LIT (b).** Short-horizon reversal is documented in equities (Jegadeesh, *Journal of Finance*, 1990; Lehmann, *Quarterly Journal of Economics*, 1990 — Gate 1 marked these as not directly retrieved). FX evidence is mixed: some studies find short-horizon **momentum** rather than reversal. Coakley et al. (2016), as re-checked in Gate 2, reported Bollinger-band rules on FX **gross of costs**.

**Why an edge might exist:** liquidity provision, inventory effects, overreaction. Those edges are typically small and cost-sensitive.

### 3.2 Methods

#### C-R-RSI — RSI / oscillator mean reversion (R10)

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | Extreme RSI marks exhaustion and subsequent reversal. |
| Why edge might exist | Behavioural overreaction. Gate 2 recorded that the Coakley RSI rule is **continuation**, not reversal. |
| Suitable instruments and regimes | Would require ranging, low-cost markets. Gate 3B FX majors: intraday reversion deeply negative. |
| Required data and infrastructure | OHLC; RSI. Wilder, *New Concepts in Technical Trading Systems*, 1978, is the practitioner origin of RSI. |
| Literature provenance and confidence | Low for contrarian RSI after costs (Gate 2 R10). |
| Cost / execution sensitivity | High. Oscillator systems trade often. |
| Known weaknesses | No verified after-cost evidence; conflicts with 1:2.5 R:R when targets sit near the mean. |
| Operational complexity | Low. |
| Current lifecycle | R10 **REJECTED** at Gate 2. |
| Decision | **REJECT**. |

#### C-R-Z — RSI-adjacent statistical mean reversion: Bollinger / z-score (R09)

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | Price stretched beyond k standard deviations reverts toward a rolling mean. |
| Why edge might exist | Temporary liquidity imbalance. |
| Suitable instruments and regimes | Possibly ranging D1 FX on Cent. Gate 3B watchlist only: GBPUSD Cent D1 R09 (OOS Sharpe +0.38, holdout +0.40 on 10 trades, walk-forward selection Sharpe +0.01). |
| Required data and infrastructure | OHLC; rolling mean/std; spread model. |
| Literature provenance and confidence | PARTIALLY VERIFIED; gross-of-cost academic evidence. |
| Cost / execution sensitivity | Gate 3 Specialist C (`research/gate3/strategies/C-meanrev/REPORT.md`): R09 FAIL under compliant 1:2.5 net R:R on every horizon. Intraday H1/M15 Sharpe strongly negative. |
| Known weaknesses | 1:2.5 R:R and spreads kill swing/intraday reversion. Holdout negative in all six Gate 3 R09 cells. |
| Operational complexity | Low. |
| Current lifecycle | R09 **REJECTED** (FAIL in Gate 3). GBPUSD Cent D1 cell held as **UNDER INVESTIGATION** in the Z-audit, not shadowed. |
| Decision | **REJECT** as a family default. GBPUSD D1 remains investigation only; not admitted. |

#### C-R-SHORT — Short-horizon reversal (R08) and VWAP reversion (R12)

Gate 2: FX evidence points to short-horizon momentum rather than reversal; cost-adjusted intraday reversal is negative. VWAP reversion had no verifiable evidence.

**Decision:** **REJECT**.

#### C-R-FIX — FX fixing seasonality (R11)

Krohn, Mueller and Whelan, "Foreign Exchange Fixings and Returns around the Clock", *Journal of Finance* 79(1), 2024. Gate 2: robust pattern, negative after costs for takers.

**Decision:** **REJECT** as a strategy. **DEFER** as an execution-timing / avoidance input only.

### 3.3 Family summary

Mean reversion is **rejected** as an APEX trading family under current costs, R:R, and $500 constraints. No mean-reversion candidate is in shadow.

---

## 4. Family 4 — Breakout and volatility expansion

### 4.1 Family hypothesis

**LIT (b).** After a volatility contraction, a range break can start a directional move. Practitioner squeeze rules are common; Gate 2 found **no verified** standalone evidence for B02–B04. Channel breakouts overlap Family 1.

**Why an edge might exist:** stop clustering beyond ranges (Osler, 2003 — see Family 5) plus volatility clustering (Engle, 1982; Bollerslev, 1986).

### 4.2 Methods

#### C-B-DONCHIAN — Donchian / channel breakouts

Covered under Family 1 (C-T-DONCHIAN). Same lifecycle and decision.

#### C-B-SQUEEZE — Volatility-contraction / squeeze breakout

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | ATR/close compression to a low percentile, then an N-bar breakout, captures expansion. |
| Why edge might exist | Volatility mean-reverts; expansion after compression can trend. |
| Suitable instruments and regimes | NZDJPY Standard H4 (Gate 3B). Expansion after quiet H4 ranges. |
| Required data and infrastructure | OHLC; ATR percentile; breakout window. Production: `src/apex/strategies/squeeze.py`. |
| Literature provenance and confidence | Gate 2 B02: no verified evidence. Gate 3B reopened the hypothesis. NZDJPY Standard H4 `SQZ_p60_fixed_2p5r`: dev OOS Sharpe 0.47, clean holdout +0.72, combined DSR 0.0000. Z-audit overturned ADMIT-CANDIDATE to WATCHLIST. |
| Cost / execution sensitivity | Survived 2.5× spread in Gate 3B holdout at reduced Sharpe. Standard min-lot skips act as an implicit vol cap (57 skips in the crosses report). Exness cross-check: sign consistent, entry agreement incomplete. |
| Known weaknesses | Synthetic/static cross spreads in Gate 3B; DSR 0; live Standard spreads unverified. |
| Operational complexity | Low to moderate. |
| Current lifecycle | `G3B-NZDJPY-SQZ` **SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed)**. B02 **REJECTED** at Gate 2 as a literature candidate. |
| Decision | **ADMIT (research / shadow observation only)** for the NZDJPY cell. Family-level squeeze remains unvalidated. |

#### C-B-VOLEXP — ATR / volatility-expansion breakout

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | A range or return expansion beyond k×ATR starts continuation. |
| Why edge might exist | Volatility clustering plus trend initiation. |
| Suitable instruments and regimes | BTCUSD Cent H4 (`VOLEXP_EXITS`). Failed as H1 nominee on holdout. |
| Required data and infrastructure | OHLC; ATR; time stop. Production: `BtcVolExpansionStrategy` in `src/apex/strategies/btc_challengers.py`. |
| Literature provenance and confidence | Gate 2 B03: no verified evidence. Gate 3B reopened. |
| Cost / execution sensitivity | Development cost-robust; holdout weaker (Sharpe 0.41, lost −9.8% in 2025 per registry). |
| Known weaknesses | DSR < 0.95; larger holdout DD than T09. |
| Operational complexity | Low to moderate. |
| Current lifecycle | `G3B-BTC-VOLEXP` **SHADOW MODE — exploratory**. B03 **REJECTED** at Gate 2. |
| Decision | **ADMIT (research / shadow observation only)** as a low-priority BTC challenger. |

#### C-B-ORB — Opening-range / session breakout

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | The first session range (London or Asia) defines a breakout box for the rest of the day. |
| Why edge might exist | Session liquidity arrival; stop cascades. Equity ORB literature (Zarattini, Barbon and Aziz, 2024, SSRN) is **not** transferable (Gate 2 B01). |
| Suitable instruments and regimes | USDJPY M15. London window must use `Europe/London` DST (`src/apex/strategies/session_orb.py`). |
| Required data and infrastructure | M15 bars; session clock; time stop; 20-day breaker for London. |
| Literature provenance and confidence | Reopened Gate 3B hypothesis; not a verified academic FX rule. |
| Cost / execution sensitivity | High turnover. WP-10 exploratory: London ORB accumulated large execution drag; Asian ORB degraded to near-zero Sharpe under realistic simulation in development. Exness cross-check: Asian ORB dev Sharpe 0.65 on HistData vs 0.01 on Exness. |
| Known weaknesses | London ORB: DST bug (fixed), 2024/BST concentration, nomination-pool look-ahead, DD above 20% before breaker. Combined DSR 0.0000. |
| Operational complexity | Moderate (DST, session calendar, M15 operations). |
| Current lifecycle | Both USDJPY ORB cells **SHADOW MODE — exploratory**. B01 **REJECTED** at Gate 2. |
| Decision | **ADMIT (research / shadow observation only)** at low priority. Asian ORB is additionally **flagged** by the Exness price cross-check. |

#### C-B-NR7 — Inside-bar / NR7

Gate 2 B04: no verified evidence. Gate 3B energy: squeeze/NR7 unstable. **REJECT** as a standalone method.

### 4.3 Family summary

Breakout/expansion is the second least-rejected family, entirely on **instrument-specific reopened tests**, not on Gate 2 literature. All admitted cells remain exploratory shadow or investigation.

---

## 5. Family 5 — Market structure and price action

### 5.1 Family hypothesis

**LIT (b).** Osler, "Support for Resistance: Technical Analysis and Intraday Exchange Rates", FRBNY *Economic Policy Review* 6(2), 2000, and Osler, "Currency Orders and Exchange Rate Dynamics", *Journal of Finance* 58(5), 2003, document order clustering at round numbers and stop-loss cascades. Lo, Mamaysky and Wang, "Foundations of Technical Analysis", *Journal of Finance* 55(4), 2000, show that some chart patterns can be detected algorithmically.

**Why an edge might exist:** clustered stops and take-profits create predictable local liquidity. Predictable liquidity is not the same as a costed trading rule.

### 5.2 Methods

#### C-S-SR — Support, resistance, round numbers (S01/S02)

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | Round numbers attract orders; breaks and holds have directional information. |
| Why edge might exist | Osler 2000/2003 microstructure. |
| Suitable instruments and regimes | FX majors, intraday. |
| Required data and infrastructure | Tick or M15; level detection. |
| Literature provenance and confidence | High for the **microstructure fact**; Gate 3 C: S01/S02 as a **filter** on R09 and T01 FAIL. |
| Cost / execution sensitivity | Filtering losing bases can slow bleed without creating profit. |
| Known weaknesses | No positive alpha added in Gate 3. |
| Operational complexity | Moderate. |
| Current lifecycle | S01/S02 **REJECTED** (FAIL in Gate 3 as filter). |
| Decision | **REJECT** as a strategy or filter. Microstructure retained as background. |

#### C-S-PAT — Algorithmic chart patterns (S03)

Lo, Mamaysky and Wang 2000: detection is possible; Gate 2: no costed, market-relevant edge. **REJECT**.

#### C-S-SMC — Fair-value gaps, order blocks, liquidity sweeps, BOS/CHOCH, ICT kill-zones (S04–S09)

Gate 2 recorded independent tests (including Tangirala 2026 SSRN, labelled as such in the registry) finding SMC detectors no better than random or placebo. These 2026 practitioner tests are **not** treated as peer-reviewed confirmation.

**Decision:** **REJECT** S04–S09. No APEX implementation.

### 5.3 Family summary

Market-structure literature explains some FX microstructure. It has **not** produced an admitted APEX strategy.

---

## 6. Family 6 — Statistical arbitrage and relative value

### 6.1 Family hypothesis

**LIT (b).** Gatev, Goetzmann and Rouwenhorst, "Pairs Trading", *Review of Financial Studies* 19(3), 2006, document a distance-method equity pairs premium that later decayed (Do and Faff, *Financial Analysts Journal* 66(4), 2010). Engle and Granger, "Co-integration and Error Correction", *Econometrica* 55(2), 1987, provide the cointegration framework. Avellaneda and Lee, "Statistical arbitrage in the US equities market", *Quantitative Finance* 10(7), 2010, study residual mean-reversion in equities.

**Why an edge might exist:** temporary dislocation between economically linked instruments. Capturing it requires two legs, stable hedge ratios, and borrow/financing — a poor fit for 0.01-lot MT5 CFDs.

### 6.2 Methods

#### C-Q-COINT — Cointegration / spread models (R04)

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | A stationary spread between cointegrated FX legs mean-reverts. |
| Why edge might exist | Shared dollar or regional factors. |
| Suitable instruments and regimes | Economically linked FX pairs, ranging regimes. |
| Required data and infrastructure | Two synchronized legs; hedge-ratio estimation; dual spreads and swaps. |
| Literature provenance and confidence | Gate 2: only supporting FX evidence was a non-peer-reviewed SSRN paper (Lemishko et al.), swaps excluded. |
| Cost / execution sensitivity | Two spreads, two swaps. Gate 3 C: 0.01-lot rounding caused **36.8%–91.7% median** hedge-ratio tracking error on Cent. |
| Known weaknesses | Two of four position slots; orphan legs; H1 Cent holdout collapsed to −1.180. |
| Operational complexity | High. |
| Current lifecycle | R04 **REJECTED** (FAIL in Gate 3). |
| Decision | **REJECT**. |

#### C-Q-PAIRS — Distance, copula, OU residual stat-arb (R01, R05, R06)

Equity methods; Gate 2 eliminated for decay, costs, and universe mismatch. **REJECT**.

#### C-Q-GSR — Gold–silver ratio reversion (R07)

Baur and Tran, *Empirical Economics* 47(4), 2014, study the long-run gold–silver relationship. Gate 2: unstable, no costed rule, both legs infeasible under constraints. Gate 3B metals used gold–silver **filters** on a single leg, not a pair. The `metal_agree` filter later failed the 20% DD ceiling after the shadow-state bug fix (Z-audit addendum).

**Decision:** **REJECT** two-leg GSR. Single-leg metal filters remain **REJECTED** for shadow after the fix re-run.

#### C-Q-KALMAN — Kalman / state-space hedge ratios or trend (Q03)

Kalman, "A New Approach to Linear Filtering and Prediction Problems", *Journal of Basic Engineering*, 1960, is the filtering origin. Gate 2 Q03: citation mismatch in Gate 1 and no verified performance evidence; pairs implementation infeasible at min lot.

**Decision:** **DEFER** as a later estimation tool only. **REJECT** as a trading candidate now. `UNTESTED (c)` on Exness.

### 6.3 Family summary

Relative-value trading is **rejected** under APEX lot, slot, and cost constraints.

---

## 7. Family 7 — Regime-switching

### 7.1 Family hypothesis

**LIT (b).** Hamilton, "A New Approach to the Economic Analysis of Nonstationary Time Series and the Business Cycle", *Econometrica* 57(2), 1989, introduced Markov regime switching. Guidolin and Timmermann, *Journal of Economic Dynamics and Control* 31(11), 2007, study allocation under multivariate regime switching. Equity-index applications (Bulla et al., as reviewed at Gate 2; Shu, Yu and Mulvey, arXiv 2402.05272, 2024) report risk reduction versus buy-and-hold. Those papers do **not** establish a costed FX/commodity trading edge versus simple filters.

**Why an edge might exist:** expected returns and volatility differ across latent states. Misclassification and transition delay can destroy that benefit.

### 7.2 Methods

#### C-G-Q07 — Rule-based trend/vol classification (ADX, vol percentile)

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | Trend vs range and high vs low vol identify when trend or reversion should be allowed. |
| Why edge might exist | Strategy payoffs are regime-dependent (APEX metals report: gold H4 trend profits in trend quadrants, losses in range). |
| Suitable instruments and regimes | Overlay on host strategies, all instruments. |
| Required data and infrastructure | Causal OHLC features. Production: `src/apex/regimes/classifier.py` (`CausalTrendVolRegimeClassifier`). Gate 3C used a related 4-state label. |
| Literature provenance and confidence | Gate 2 Q07: UNVERIFIED as a primary source; retained as the simple baseline. |
| Cost / execution sensitivity | Gate 3 D (`research/gate3/strategies/D-regime/report.md`): Q07 FAIL; max DSR 0.049; inflates T01 turnover +35–61%. |
| Known weaknesses | Hard switching sacrifices diversification (Gate 3C M5). Transition delay. |
| Operational complexity | Low. |
| Current lifecycle | Q07 **REJECTED** as a trading overlay (FAIL in Gate 3). Classifier remains implemented as a **research/runtime feature**, not as a validated edge. |
| Decision | **DIAGNOSTIC / infrastructure**. Not a standalone strategy. Deliverable E may use it as the default regime **label**, with mandatory abstain, without granting it selection authority. |

#### C-G-HMM — Hidden Markov models (Q01)

Rabiner, "A Tutorial on Hidden Markov Models and Selected Applications in Speech Recognition", *Proceedings of the IEEE* 77(2), 1989, is the standard HMM reference. Gate 3 D: 2–3 state Gaussian HMM FAIL; failed the Q07 hurdle in 12/12 cells; highest whipsaw.

**Decision:** **REJECT** as a trading overlay. **DEFER** as a later challenger labeler only if it beats Q07 on pre-registered misclassification cost. `UNTESTED (c)` for any new specification.

#### C-G-JUMP — Statistical jump models (Q02)

Nystrup, Kolm and collaborators developed jump models that penalize regime switches; Shu, Yu and Mulvey 2024 apply a jump model to equity downside-risk reduction. Gate 3 D: Q02 cut switches 60–75% versus HMM but still FAIL, max DSR 0.011, failed Q07 hurdle in 12/12 cells.

**Decision:** **REJECT** as a trading overlay. Persistence property noted for Deliverable E design, not as evidence of alpha.

#### C-G-BOCPD — Bayesian online change-point detection (Q06)

Adams and MacKay, "Bayesian Online Changepoint Detection", arXiv:0710.3742, 2007. Gate 2: methods paper, no trading evidence.

**Decision:** **DEFER** as a possible uncertainty/transition feature. **REJECT** as a strategy. `UNTESTED (c)`.

#### C-G-BAYES — Bayesian regime detection (generic)

No APEX implementation. Bayesian updating of regime probabilities is a **design option** in Deliverable E, not a tested strategy.

**Decision:** **DEFER**. Must beat the causal Q07 baseline on classification uncertainty, delay, and net trading cost.

### 7.3 Family summary

Regime models are **not** admitted as alpha. A causal, simple classifier may remain as infrastructure. Complex HMM/jump overlays failed Gate 3.

---

## 8. Family 8 — Volatility and options-informed

### 8.1 Data constraint (binding)

**APEX (a).** MT5/Exness CFD trading in this project does **not** provide listed FX or commodity options, implied-volatility surfaces, or variance-swap marks. The data inventory (`research/gate3/data/QUALITY.md`) contains OHLC, some tick-derived spreads, FRED rates, and EIA curve history that ended 2024-04-05. There is no IV, skew, or options open-interest feed in `src/apex/data/`.

Therefore every **options-informed** method is `UNTESTED (c)` and **blocked** until a licensed IV source exists. Realized-volatility methods can be studied from bars.

### 8.2 Methods

#### C-V-GARCH — GARCH-family volatility

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | Conditional volatility is predictable; forecasts can scale risk or gate trades. |
| Why edge might exist | Volatility clustering (Engle, "Autoregressive Conditional Heteroscedasticity", *Econometrica* 50(4), 1982; Bollerslev, "Generalized Autoregressive Conditional Heteroskedasticity", *Journal of Econometrics* 31(3), 1986). |
| Suitable instruments and regimes | All; high-vol regimes especially. |
| Required data and infrastructure | Returns; MLE or QML fitter. Not in `src/apex` runtime (pure Python, no numpy requirement). |
| Literature provenance and confidence | Hansen and Lunde, "A Forecast Comparison of Volatility Models: Does Anything Beat a GARCH(1,1)?", *Journal of Applied Econometrics* 20(7), 2005: within ARCH, GARCH(1,1) is hard to beat. Gate 2: that does **not** show GARCH beats EWMA for sizing. |
| Cost / execution sensitivity | Indirect: better vol forecasts only help if they change trades or size. Gate 3 rejected vol-scaling overlays. |
| Known weaknesses | Estimation error; regime breaks; no demonstrated APEX sizing benefit. |
| Operational complexity | Moderate. |
| Current lifecycle | Q04 **REJECTED** at Gate 2 as a strategy; EWMA remains the default vol estimator in research notes. |
| Decision | **DEFER** GARCH as a research estimator. **REJECT** as a trading strategy. EWMA/ATR remain the operational defaults. |

#### C-V-HAR — HAR-RV realized volatility (Q05)

Corsi, "A Simple Approximate Long-Memory Model of Realized Volatility", *Journal of Financial Econometrics* 7(2), 2009. Needs intraday realized measures. Gate 2: credible forecasting model; no demonstrated sizing benefit over EWMA.

**Decision:** **DEFER**. `UNTESTED (c)` on Exness bars.

#### C-V-IV — Implied volatility, variance risk premium, skew, options-informed signals

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | IV minus subsequent RV, skew, and term structure contain risk-premium information. |
| Why edge might exist | Variance risk premium literature (e.g. Bollerslev, Tauchen, Zhou, "Expected Stock Returns and Variance Risk Premia", *Review of Financial Studies* 22(11), 2009) is an equity-index result, **not** an Exness CFD result. |
| Suitable instruments and regimes | Would require listed options on the underlyings. |
| Required data and infrastructure | **Unavailable** on the current MT5/Exness APEX stack. |
| Literature provenance and confidence | Equity VRP literature does not transfer automatically to retail FX CFDs. |
| Cost / execution sensitivity | Options themselves are out of scope; CFD proxies would be a different product. |
| Known weaknesses | No data; no APEX test. |
| Operational complexity | High (new data vendor, licensing, alignment). |
| Current lifecycle | `DISCOVERED` as a blocked family. |
| Decision | **DEFER / BLOCKED** pending an authorized IV data source. Not a candidate. |

#### C-V-TARGET — Volatility targeting as a strategy (P01/P02)

Harvey, Hoyle, Korgaonkar, Rattray, Sargaison and van Hemert, "The Impact of Volatility Targeting", *Journal of Portfolio Management*, 2018. Moreira and Muir, "Volatility-Managed Portfolios", *Journal of Finance* 72(4), 2017; critique: Cederburg, O'Doherty, Wang and Yan, *Journal of Financial Economics* 138(1), 2020. Gate 2 eliminated P01/P02 as APEX strategies. Gate 3 DR-04 rejected the overlay.

**Decision:** **REJECT** as a strategy. Risk authority already uses ATR fixed-fractional sizing.

### 8.3 Family summary

Realized-vol **estimation** is useful infrastructure. Options-informed trading is **blocked** by missing IV data. No volatility family member is an admitted strategy.

---

## 9. Family 9 — Macro and cross-asset

### 9.1 Family hypothesis

**LIT (b).** Macro and cross-asset premia include FX carry and dollar factors (Lustig, Roussanov and Verdelhan, 2011), value and momentum across asset classes (Asness, Moskowitz and Pedersen, "Value and Momentum Everywhere", *Journal of Finance* 68(3), 2013), and commodity basis (Szymanowska et al., 2014). FX value / PPP reversion is slower and weaker (Gate 1 M05).

**Why an edge might exist:** compensation for macro risk, slow capital, and institutional constraints. Horizons are typically weeks to years.

### 9.2 Methods

#### C-X-VALUE — FX value / PPP (M05)

Gate 2: weak standalone significance, horizon incompatible with tight stops. **REJECT** as a strategy. At most a slow context variable, `UNTESTED (c)` as a feature.

#### C-X-MACROEVT — Event / calendar trading

`src/apex/trade_management/calendar.py` can load caller-supplied snapshots. Runtime wiring of an authorized live calendar remains incomplete relative to the original handover; later PRs wired a calendar adapter behind trade management. Fail-safe treats an unassessed calendar as HIGH risk. EIA inventory rules failed in Gate 3B energy.

**Decision:** **REJECT** event-momentum/fade as a strategy. Calendar remains a **risk/avoidance** input, not alpha.

#### C-X-SEAS — Energy seasonality

| Field | Assessment |
| --- | --- |
| Economic / behavioural hypothesis | Crude demand seasonality (driving season) produces a calendar tilt. |
| Why edge might exist | Recurring demand cycles. Easily overfit; few trades per year. |
| Suitable instruments and regimes | BRENT Cent D1. Low-vol seasonal windows; vulnerable to geopolitical shocks. |
| Required data and infrastructure | D1 bars; Cent oil contract; Exness history. |
| Literature provenance and confidence | Reopened Gate 3B hypothesis; not a verified APEX literature survivor. |
| Cost / execution sensitivity | Low turnover; cost-invariant up to 2× in the energy report. |
| Known weaknesses | 26 OOS trades, 4 holdout trades; short leg lost money; 2021–2022 concentration (Z-audit). Exness cross-check: development consistent, 4-trade 2025–2026 sample **flips sign** between data sources (`research/registry/strategy_registry.md`). Combined DSR 0.0000. |
| Operational complexity | Low. |
| Current lifecycle | `G3B-BRENT-SEAS` **UNDER INVESTIGATION**. Forecast computed, **not registered** (`research/live/forecasts/shadow_candidates_p4_forecast.json`). Not in shadow. |
| Decision | **DEFER**. Not admitted. Not shadowed. |

#### C-X-CROSS — Cross-asset confirmation (gold–silver, dollar, oil)

Gate 3B metals filters are the only in-repo cross-asset tests. After the GSR wrapper bug fix, gold `metal_agree` DD exceeded the 20% ceiling and was dropped from shadow.

**Decision:** **REJECT** current filter implementations. Cross-asset confirmation remains `UNTESTED (c)` under a new pre-registration.

### 9.3 Family summary

Macro/cross-asset ideas are mostly **rejected or deferred**. None is an admitted trading candidate.

---

## 10. Family 10 — ML forecasting and classification

### 10.1 Family hypothesis and data-size caveat (binding)

**LIT (b).** Gu, Kelly and Xiu, "Empirical Asset Pricing via Machine Learning", *Review of Financial Studies* 33(5), 2020, show trees and neural nets can improve **cross-sectional US equity** prediction with a large panel. That design is not a single-instrument FX bar series.

**APEX data-size fact.** A D1 FX series of ~15 years is a few thousand bars. H4 is larger but still small for high-capacity models. A 34-instrument × 4-timeframe grid multiplies trials, not independent information, because FX pairs share dollar and regional factors. Transformers, TCNs, and RNNs are **not statistically justified** as first-line models on these series without:

1. a pre-registered protocol;
2. nested walk-forward with purge/embargo;
3. comparison to TSMOM, buy-and-hold, EWMA, and Q07 baselines;
4. retail cost stress;
5. logged trial counts with PBO and DSR;
6. a gain that does not depend on 50-market diversification.

Gate 2 Specialist D (`research/reports/agent-reports/gate2/D-quant-ml/report.md`): **ML stays out of APEX v1**.

Bailey, Borwein, López de Prado and Zhu, "The Probability of Backtest Overfitting", *Journal of Computational Finance*, 2017 (also circulated earlier as a working paper), and Bailey and López de Prado, "The Deflated Sharpe Ratio", *Journal of Portfolio Management* 40(5), 2014, are the multiple-testing tools APEX already uses.

### 10.2 Methods

#### C-L-TREES — Random forests / gradient boosting (L01, L05)

Gu, Kelly and Xiu 2020 (equity panel). Krauss, Do and Huck, "Deep neural networks, gradient-boosted trees, random forests: Statistical arbitrage on the S&P 500", *European Journal of Operational Research* 259(2), 2017 — equity, declining profits, Gate 2 noted cost issues.

| Field | Assessment |
| --- | --- |
| Hypothesis | Nonlinear feature maps improve return or direction forecasts. |
| Why edge might exist | Interaction effects missed by linear rules. |
| Instruments / regimes | Would need many features and a large panel. |
| Data / infrastructure | Feature store, purged CV, model registry. Not in production strategies. |
| Provenance / confidence | High for GKX equity panel; not applicable as-is. |
| Cost sensitivity | High if forecasts induce turnover. |
| Weaknesses | Overfitting; leakage; small FX samples. |
| Complexity | High. |
| Lifecycle | L01, L05 **DISCOVERED**, DEFERRED at Gate 2; not implemented or tested. |
| Decision | **DEFER**. `UNTESTED (c)`. |

#### C-L-RNN — TCN / RNN / LSTM / deep momentum (L02, L04)

Lim, Zohren and Roberts, "Enhancing Time Series Momentum Strategies Using Deep Neural Networks", arXiv:1904.04912, 2019. Fischer and Krauss, *European Journal of Operational Research* 270(2), 2018: after 2010, LSTM profitability fluctuated around zero after costs (authors' statement, as recorded at Gate 2).

Gate 2: DMN gains shrink at 10 bp; unregularized LSTM Sharpe −5.313 in the cited exhibit.

**Decision:** **DEFER**. Sample-size and cost caveats bind. `UNTESTED (c)` on Exness.

#### C-L-TFM — Transformers / Momentum Transformer (L03)

Wood, Roberts and Zohren, "Trading with the Momentum Transformer", arXiv:2112.08534, 2021 (Gate 1 bibliography). Gate 2: per-asset FX Sharpe turns negative between 1.0 and 1.5 bp; headline results depend on ~50 futures.

**Strict caveat:** a Transformer on one FX pair's H1/D1 bars is a high-capacity model on a short, low signal-to-noise series. It is **not justified** for APEX v1.

**Decision:** **DEFER**. `UNTESTED (c)`.

#### C-L-META — Meta-labelling (L07)

López de Prado, *Advances in Financial Machine Learning*, 2018, discusses meta-labelling. Gate 1/2: catalogue URL mismatch; no verified evidence.

**Decision:** **DEFER**. `UNTESTED (c)`.

#### C-L-RL — Reinforcement learning (L06)

Zhang, Zohren and Roberts, "Deep Reinforcement Learning for Trading", *Journal of Financial Data Science* 2(2), 2020. Gate 2: short sample, same research group as L02/L03, no independent replication found.

**RL barriers (explicit):**

- Extreme overfitting to a single price path.
- Reward hacking against an unrealistic fill model.
- Need for execution-realistic simulation (spread, latency, partial fills, swaps) before any claim.
- Non-stationarity; policy collapse after regime change.
- Trial counts explode; DSR/PBO become mandatory.
- APEX execution is still simulated; live routing is hard-locked.

**Decision:** **DEFER / REJECT for v1**. High overfitting and execution-realism barriers. `UNTESTED (c)`.

### 10.3 Family summary

All ML methods remain **DISCOVERED / DEFERRED**. None is implemented in `src/apex/strategies/`. None may skip to shadow.

---

## 11. Family 11 — Ensemble and hybrid

### 11.1 Family hypothesis

Combining weakly correlated forecasts can reduce variance. That is a statistical fact (forecast combination; Bates and Granger, "The Combination of Forecasts", *Operational Research Quarterly* 20(4), 1969). It is not evidence that APEX hybrids beat equal weight after costs.

### 11.2 Methods

#### C-H-T09ENS — Donchian lookback ensemble

Already implemented (`T09DonchianEnsembleStrategy`). This is an **intra-strategy** ensemble, not a multi-family hybrid. Lifecycle follows T09: shadow exploratory.

**Decision:** **ADMIT (research / shadow observation only)** as part of T09.

#### C-H-VOTE — Multi-family vote / hybrid gates

Gate 3B BTC tested C1 (T09 + SMA gate), C2 (T09 + vol-expansion gate), C3 (vote). Development Sharpes were competitive; the Z-audit overturned BTC H1 C1 to NO TRADE. No hybrid is `OUT-OF-SAMPLE VALIDATED`.

**Decision:** **DEFER**. Do not add hybrids to shadow without a new pre-registration.

#### C-H-TRENDCARRY — Trend + carry (T12)

Gate 2: combination hypothesis, not a candidate. Gate 3 carry FAIL. **REJECT** until carry itself is viable after live swaps.

#### C-H-MLSTACK — ML stacking on rule signals

`UNTESTED (c)`. Blocked by Family 10 deferral.

**Decision:** **DEFER**.

### 11.3 Family summary

The only ensemble in production code is the T09 lookback ensemble, still unvalidated. Other hybrids are deferred or rejected.

---

## 12. Family 12 — Portfolio-level allocation and hedging

### 12.1 Family hypothesis

**LIT (b).** DeMiguel, Garlappi and Uppal, "Optimal Versus Naive Diversification: How Inefficient is the 1/N Portfolio Strategy?", *Review of Financial Studies* 22(5), 2009, show that naive 1/N is hard to beat out of sample. Maillard, Roncalli and Teiletche, "The Properties of Equally Weighted Risk Contribution Portfolios", *Journal of Portfolio Management* 36(4), 2010, study ERC. Volatility targeting and risk parity are institutional tools, not automatically valid at 4 positions.

**APEX (a).** Gate 3C (`research/gate3c/selection/report.md`): equal-weight (`M6`) matched or beat adaptive methods on the primary Cent book. CSCV PBO for choosing among selection methods was **0.7284** on the primary Cent set. Combined DSR for M6 was 0.217, below 0.95. Performance chasing (`M2`) failed. Production: `EqualWeightSelector` has authority; BMA and bandit have **zero** authority (`src/apex/selection/selectors.py`, `docs/engineering/streams/alpha.md`).

### 12.2 Methods

#### C-P-EW — Equal-weight multi-strategy allocation

| Field | Assessment |
| --- | --- |
| Hypothesis | Diversification across surviving strategies beats timing the winner. |
| Why edge might exist | Estimation error in means; DeMiguel et al. 2009. |
| Instruments / regimes | Multi-instrument shadow book. |
| Data / infrastructure | Component return histories; risk authority. `src/apex/portfolio/constructor.py`. |
| Provenance / confidence | High for the 1/N literature; APEX Gate 3C supports EW as the **baseline**, not as validated alpha. |
| Cost sensitivity | Zero selection turnover. Component costs still apply. |
| Weaknesses | Equal-weights unvalidated components. Combined DSR 0.217. Holdout contaminated. |
| Complexity | Low. |
| Lifecycle | `G3C-M6-EW` **SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed)**. |
| Decision | **ADMIT (research / shadow observation only)** as the authoritative allocation baseline. Not production. |

#### C-P-BMA — Bayesian model averaging

Gate 3C M3 tied M6 on development Sharpe with a skeptical prior. Zero authority in production.

**Lifecycle:** `G3C-M3-BMA` shadow exploratory, **logging only**.

**Decision:** **ADMIT (challenger logging only)**. No capital authority.

#### C-P-BANDIT — Contextual bandits / constrained online learning

Gate 3C M4 (50-draw Thompson) had lower development Sharpe than M6 but lower max DD. Single-draw Thompson was seed-unstable. Production Thompson selector has `has_authority=False`.

**Lifecycle:** `G3C-M4-BANDIT` shadow exploratory, logging only.

**Decision:** **ADMIT (challenger logging only)**. Constrained online updates are specified in Deliverable E; they are not authorized for live mutation.

#### C-P-RP — Risk parity / HRP / ERC (P03, P04)

Unnecessary at this portfolio size (Gate 2). **REJECT** as separate engines. Simple caps live in `src/apex/risk/exposure.py`.

#### C-P-KELLY — Fractional Kelly (P05)

Conflicts with fixed 1% risk. **REJECT** unless the owner changes the risk rule.

#### C-P-HEDGE — Explicit hedging overlays

No APEX hedge book. Two-leg hedges collide with the 4-position cap and min-lot error (Family 6). Currency concentration caps in the risk authority are the available control.

**Decision:** **REJECT** dedicated hedge strategies. **ADMIT** concentration limits as risk infrastructure.

#### C-P-DD — Drawdown control overlays (P06)

Owner-approved rolling breakers are implemented in `src/apex/risk/drawdown.py`. That is risk governance, not a strategy.

**Decision:** **DIAGNOSTIC / risk infrastructure**.

### 12.3 Family summary

Portfolio allocation is **operationally necessary** and **statistically unvalidated**. Equal weight remains the only selector with authority. Adaptive allocators stay zero-authority challengers.

---

## 13. Required-methods coverage matrix

| Required method | Catalogue IDs | APEX implementation | Lifecycle | Decision |
| --- | --- | --- | --- | --- |
| MA / trend filters | C-T-MA, C-T-TSMOM | Indicators only; no standalone MA strategy in `src/apex/strategies/` | REJECTED / diagnostic | REJECT as independent family |
| Donchian / channel breakouts | C-T-DONCHIAN, C-B-DONCHIAN | `src/apex/strategies/donchian.py` | SHADOW MODE exploratory | ADMIT shadow observation only |
| Vol-adjusted momentum | C-T-TSMOM, C-M-VOLSCALE, C-M-ROC | ROC challenger ported; vol-scale overlay rejected | Mixed | ROC shadow challenger; vol-scale REJECT |
| RSI / statistical mean reversion | C-R-RSI, C-R-Z | Not in production strategies | REJECTED | REJECT |
| Cointegration / spread models | C-Q-COINT | Gate 3 research only | REJECTED | REJECT |
| Kalman / state-space | C-Q-KALMAN | None | DISCOVERED / Gate 2 reject | DEFER tool; REJECT strategy |
| HMMs | C-G-HMM | Gate 3 research only | REJECTED | REJECT overlay |
| Bayesian regime detection | C-G-BAYES, C-G-BOCPD | None | DISCOVERED | DEFER |
| Change-point / jump models | C-G-JUMP, C-G-BOCPD | Gate 3 jump research | REJECTED / DEFER | REJECT overlay; DEFER CPD feature |
| GARCH-family volatility | C-V-GARCH | None in runtime | REJECTED at Gate 2 | DEFER estimator |
| Random forests / gradient boosting | C-L-TREES | None | DISCOVERED | DEFER |
| TCN / RNN | C-L-RNN | None | DISCOVERED | DEFER |
| Transformers | C-L-TFM | None | DISCOVERED | DEFER (data-size caveat) |
| Contextual bandits / constrained online learning | C-P-BANDIT | `ThompsonBanditSelector`, zero authority | SHADOW MODE exploratory logging | ADMIT logging only |
| Reinforcement learning | C-L-RL | None | DISCOVERED | DEFER; v1 reject |

---

## 14. Admission register (no stage skipping)

| ID | Candidate | Lifecycle (honest) | Decision |
| --- | --- | --- | --- |
| T09 BTC D1/H4/H1 | Donchian ensemble | SHADOW MODE — exploratory; stages 5–6 not passed | ADMIT shadow observation only |
| T09 XAUUSD H4 | Donchian ATR trail | SHADOW MODE — exploratory | ADMIT shadow observation only |
| G3B-NZDJPY-SQZ | H4 squeeze | SHADOW MODE — exploratory | ADMIT shadow observation only |
| G3B-BTC-ROC | H4 ROC | SHADOW MODE — exploratory | ADMIT shadow challenger |
| G3B-BTC-VOLEXP | H4 vol expansion | SHADOW MODE — exploratory | ADMIT low-priority challenger |
| G3B-USDJPY-ORBLON | M15 London ORB | SHADOW MODE — exploratory | ADMIT low-priority; concentration flags |
| G3B-USDJPY-ORBASIA | M15 Asian ORB | SHADOW MODE — exploratory | ADMIT low-priority; Exness cross-check flag |
| G3C-M6-EW | Equal weight | SHADOW MODE — exploratory | ADMIT allocation baseline |
| G3C-M3 / M4 | BMA / bandit | SHADOW MODE — exploratory, zero authority | ADMIT logging only |
| T03, T07, M07 | Diagnostics | RESEARCH VERIFIED | DIAGNOSTIC |
| G3B-BRENT-SEAS | Seasonality | UNDER INVESTIGATION | DEFER |
| G3B-GBPJPY-CARRY | Carry tilt | UNDER INVESTIGATION | DEFER |
| L01–L07 | ML / RL | DISCOVERED | DEFER |
| Q04, Q05, Q06, Kalman, IV | Estimators / blocked data | DISCOVERED or REJECTED | DEFER / BLOCKED |
| All other Gate 1–3 fails | Various | REJECTED | REJECT |
| Any candidate | — | PRODUCTION APPROVED | **None** |

Promotion from the current exploratory shadow set to `PAPER TRADING` still requires: completion of stages 5–6 evidence, at least 90 days of prospective shadow results inside pre-registered forecast bands, and explicit owner approval (`research/registry/strategy_registry.md`).

---

## 15. Open Exness validation items (layer c)

The following are **untested** or **incompletely tested** on live Exness Standard / Standard Cent specifications:

1. Live `contract_specs.json` (file is **not** in this repository) for all 34 instruments, including the 13 FX crosses absent from broker profile `symbols` maps.
2. Standard vs Cent typical spreads and swaps on the owner's entity (Kenya entity: BTCUSDc unavailable; leverage caps).
3. Clean prospective OOS after 2026-12-25 (the 2025–2026 holdout has been viewed).
4. Stage 5 DSR ≥ 0.95 on a frozen candidate set with a pre-registered trial budget.
5. Stage 6 execution simulation as a **promotion** gate, not only WP-10 exploratory consistency.
6. ML, Transformer, RL, Kalman trading, IV/options, and two-leg stat-arb.

Until those items close, Deliverable D keeps non-admitted instruments `INACTIVE`, and no instrument is production-active.

---

## 16. Bibliography (primary sources cited)

Only sources named in this catalogue are listed. Gate 1 UNVERIFIED flags still apply where Gates 1–2 did not check metrics against the primary paper.

- Adams, MacKay, "Bayesian Online Changepoint Detection", arXiv:0710.3742 (2007).
- Asness, Moskowitz, Pedersen, "Value and Momentum Everywhere", *Journal of Finance* 68(3) (2013).
- Avellaneda, Lee, "Statistical arbitrage in the US equities market", *Quantitative Finance* 10(7) (2010).
- Bailey, Borwein, López de Prado, Zhu, "The Probability of Backtest Overfitting", *Journal of Computational Finance* (2017).
- Bailey, López de Prado, "The Deflated Sharpe Ratio", *Journal of Portfolio Management* 40(5) (2014).
- Barroso, Santa-Clara, "Momentum has its moments", *Journal of Financial Economics* 116(1) (2015).
- Bates, Granger, "The Combination of Forecasts", *Operational Research Quarterly* 20(4) (1969).
- Baur, Tran, gold–silver relationship, *Empirical Economics* 47(4) (2014).
- Bollerslev, "Generalized Autoregressive Conditional Heteroskedasticity", *Journal of Econometrics* 31(3) (1986).
- Bollerslev, Tauchen, Zhou, "Expected Stock Returns and Variance Risk Premia", *Review of Financial Studies* 22(11) (2009).
- Carver, *Systematic Trading* (2015).
- Cederburg, O'Doherty, Wang, Yan, "On the performance of volatility-managed portfolios", *Journal of Financial Economics* 138(1) (2020).
- Corsi, "A Simple Approximate Long-Memory Model of Realized Volatility", *Journal of Financial Econometrics* 7(2) (2009).
- Daniel, Moskowitz, "Momentum crashes", *Journal of Financial Economics* 122(2) (2016).
- DeMiguel, Garlappi, Uppal, "Optimal Versus Naive Diversification", *Review of Financial Studies* 22(5) (2009).
- Do, Faff, "Does Simple Pairs Trading Still Work?", *Financial Analysts Journal* 66(4) (2010).
- Engle, "Autoregressive Conditional Heteroscedasticity…", *Econometrica* 50(4) (1982).
- Engle, Granger, "Co-integration and Error Correction", *Econometrica* 55(2) (1987).
- Fischer, Krauss, "Deep learning with long short-term memory networks for financial market predictions", *EJOR* 270(2) (2018).
- Gatev, Goetzmann, Rouwenhorst, "Pairs Trading", *Review of Financial Studies* 19(3) (2006).
- Gu, Kelly, Xiu, "Empirical Asset Pricing via Machine Learning", *Review of Financial Studies* 33(5) (2020).
- Guidolin, Timmermann, "Asset allocation under multivariate regime switching", *JEDC* 31(11) (2007).
- Hamilton, "A New Approach to the Economic Analysis of Nonstationary Time Series and the Business Cycle", *Econometrica* 57(2) (1989).
- Hansen, Lunde, "A Forecast Comparison of Volatility Models: Does Anything Beat a GARCH(1,1)?", *Journal of Applied Econometrics* 20(7) (2005).
- Harvey, Hoyle, Korgaonkar, Rattray, Sargaison, van Hemert, "The Impact of Volatility Targeting", *Journal of Portfolio Management* (2018).
- Huang, Li, Wang, Zhou, "Time series momentum: Is it there?", *Journal of Financial Economics* 135(3) (2020).
- Hurst, Ooi, Pedersen, "A Century of Evidence on Trend-Following Investing", *Journal of Portfolio Management* (2017).
- Jegadeesh, Titman, "Returns to Buying Winners and Selling Losers", *Journal of Finance* 48(1) (1993). Gate 1: not directly retrieved in Gate 1 searches.
- Kalman, "A New Approach to Linear Filtering and Prediction Problems", *Journal of Basic Engineering* (1960).
- Krauss, Do, Huck, "Deep neural networks, gradient-boosted trees, random forests: Statistical arbitrage on the S&P 500", *EJOR* 259(2) (2017).
- Krohn, Mueller, Whelan, "Foreign Exchange Fixings and Returns around the Clock", *Journal of Finance* 79(1) (2024).
- Lim, Zohren, Roberts, "Enhancing Time Series Momentum Strategies Using Deep Neural Networks", arXiv:1904.04912 (2019).
- Liu, Tsyvinski, Wu, "Common Risk Factors in Cryptocurrency", *Journal of Finance* 77(2) (2022).
- Lo, Mamaysky, Wang, "Foundations of Technical Analysis", *Journal of Finance* 55(4) (2000).
- López de Prado, *Advances in Financial Machine Learning* (2018). Gate 1: not directly retrieved.
- Lustig, Roussanov, Verdelhan, "Common Risk Factors in Currency Markets", *Review of Financial Studies* 24(11) (2011).
- Maillard, Roncalli, Teiletche, "The Properties of Equally Weighted Risk Contribution Portfolios", *Journal of Portfolio Management* 36(4) (2010).
- Menkhoff, Sarno, Schmeling, Schrimpf, "Currency momentum strategies", *Journal of Financial Economics* 106(3) (2012).
- Moreira, Muir, "Volatility-Managed Portfolios", *Journal of Finance* 72(4) (2017).
- Moskowitz, Ooi, Pedersen, "Time series momentum", *Journal of Financial Economics* 104(2) (2012).
- Osler, FRBNY *Economic Policy Review* 6(2) (2000); *Journal of Finance* 58(5) (2003).
- Rabiner, "A Tutorial on Hidden Markov Models…", *Proceedings of the IEEE* 77(2) (1989).
- Shu, Yu, Mulvey, statistical jump model, arXiv:2402.05272 (2024).
- Szymanowska, de Roon, Nijman, van den Goorbergh, "An Anatomy of Commodity Futures Risk Premia", *Journal of Finance* 69(1) (2014).
- Wood, Roberts, Zohren, "Trading with the Momentum Transformer", arXiv:2112.08534 (2021).
- Zarattini, Pagani, Barbon, crypto Donchian ensemble, SSRN 5209907 (2025). Gate 2: abstract only.
- Zhang, Zohren, Roberts, "Deep Reinforcement Learning for Trading", *Journal of Financial Data Science* 2(2) (2020).

APEX internal evidence: Gate 1 catalogue, Gate 2 synthesis and specialist reports, Gate 3 A–D reports, Gate 3B instrument reports and Z-audit, Gate 3C selection report, strategy registry, broker feasibility, Exness cross-check, WP-10 simulation report, independent audit 2026-12-25.

---

## 17. Disclaimer

This catalogue is research documentation. It is not financial advice, not a trading recommendation, and not authorization to trade. No strategy is `PRODUCTION APPROVED`.

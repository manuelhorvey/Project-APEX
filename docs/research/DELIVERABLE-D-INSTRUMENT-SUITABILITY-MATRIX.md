# Deliverable D — Instrument Suitability Matrix

| Field | Value |
| --- | --- |
| Programme | Project APEX Adaptive Strategy Discovery & Live-Trading Readiness |
| Deliverable | D — Instrument Suitability Matrix |
| Date | 2026-12-25 (UTC) |
| Base commit | `origin/develop` at `eaf0e4209ecc858761eb897268253490a4dd94d1` |
| Universe | 34 instruments × D1, H4, H1, M15 |
| Companion documents | [Deliverable C](DELIVERABLE-C-STRATEGY-CATALOGUE.md), [Deliverable E](DELIVERABLE-E-ADAPTIVE-SELECTION-ARCHITECTURE.md) |

This matrix assesses every instrument on the ten required dimensions. It does **not** authorize trading. Live and demo order routing remain hard-locked.

**Admission rule (binding):** if no strategy on an instrument passes admission, the instrument stays **`INACTIVE`**. Because **zero** strategies are `OUT-OF-SAMPLE VALIDATED` (`research/registry/strategy_registry.md`), **every instrument is `INACTIVE` for production**. A separate research-observation flag records whether exploratory shadow or watchlist work exists. Observation is not activation.

**Pending verification (binding):** live Exness `contract_specs.json` is **not present** in this repository. Public broker profiles (`research/brokers/profiles/`) and a Pro demo MT5 snapshot (`research/brokers/live-spec-comparison.md`) are incomplete substitutes. Out-of-sample testing on the owner's Exness entity, Standard and Standard Cent, remains pending for any promotion.

---

## 1. Universe

| Group | Count | Symbols |
| --- | ---: | --- |
| FX majors | 7 | `EURUSD`, `GBPUSD`, `USDJPY`, `USDCHF`, `AUDUSD`, `NZDUSD`, `USDCAD` |
| FX minors / crosses | 21 | `EURGBP`, `EURJPY`, `EURCHF`, `EURAUD`, `EURNZD`, `EURCAD`, `GBPJPY`, `GBPCHF`, `GBPAUD`, `GBPCAD`, `GBPNZD`, `AUDJPY`, `AUDCHF`, `AUDCAD`, `AUDNZD`, `NZDJPY`, `NZDCHF`, `NZDCAD`, `CADJPY`, `CADCHF`, `CHFJPY` |
| Commodities | 5 | `XAUUSD`, `XAGUSD`, `WTI`, `BRENT`, `NATGAS` |
| Crypto | 1 | `BTCUSD` |
| **Total** | **34** | |

Charter universe: [`docs/project-charter.md`](../project-charter.md). Timeframes: D1, H4, H1, M15.

### 1.1 Coverage gaps (must not be papered over)

| Gap | Evidence |
| --- | --- |
| Broker profile `symbols` maps contain **21** instruments only | `research/brokers/profiles/exness-standard.json`, `exness-standard-cent.json`, `exness-pro.json` |
| Gate 3B tested 7 majors, **8** of 21 crosses, 2 metals, 3 energy, 1 crypto | `research/gate3b/*/report.md` |
| Crosses tested in Gate 3B | `EURGBP`, `GBPJPY`, `EURJPY`, `AUDJPY`, `AUDCAD`, `GBPCHF`, `CHFJPY`, `NZDJPY` |
| Crosses **not** strategy-tested in Gate 3B | `EURCHF`, `EURAUD`, `EURNZD`, `EURCAD`, `GBPAUD`, `GBPCAD`, `GBPNZD`, `AUDCHF`, `AUDNZD`, `NZDCHF`, `NZDCAD`, `CADJPY`, `CADCHF` |
| HistData bars exist for the untested crosses | `research/gate3/data/QUALITY.md` |
| Published Cent offered list includes many untested crosses, but **not** `CADCHF`, `NZDCAD`, `NZDCHF` | `exness-standard-cent.json` → `offered_instrument_list_published` |
| `NATGAS` not offered on Standard Cent | Cent profile; Gate 2 Exness specs check |
| Gate 3 C treated 13 extra crosses as `NOT_OFFERED` in the then-current profiles | `research/gate3/strategies/C-meanrev/REPORT.md` |
| `contract_specs.json` | **Absent** from the repository. Live verification pending. |

Until live specs confirm offering, contract size, min lot, sessions, swaps, and typical spread, untested or unmapped instruments stay `INACTIVE`.

---

## 2. Ten required dimensions

For each instrument the matrix records:

1. Volatility / liquidity
2. Session / trading-hour behaviour
3. Spread / transaction-cost profile
4. Trend persistence vs mean reversion
5. Macro / news sensitivity
6. Breakout / false-breakout profile
7. Cross-instrument correlations
8. Suitable timeframes / holding periods
9. Candidate strategy families
10. Broker execution / $500-account feasibility

Qualitative labels (High / Medium / Low) are **research judgements** grounded in Gate 3/3B reports, HistData coverage, and broker documents. They are not new empirical estimates.

---

## 3. Account and feasibility frame ($500)

Owner limits: 1% risk/trade = **$5**; 2% aggregate open risk = **$10**; max 4 positions; min 1:2.5 R:R; 2.5% daily DD ceiling.

### 3.1 Contract sizes (public / Pro snapshot; live Standard/Cent `contract_specs.json` pending)

From `research/brokers/live-spec-comparison.md` (Pro demo snapshot 2026-12-25) and Gate 2 Exness specs check. Pro contract sizes matched public Standard. Cent sizes are documented as 1/100 of Standard **where the cent rule applies**; silver and oil cent sizes were **not** confirmed per symbol in the Gate 2 check and must be read from MT5 Symbol Specification.

| Canonical | Standard / Pro contract | Min lot | Cent offered (published) |
| --- | ---: | ---: | --- |
| FX pairs (mapped) | 100,000 | 0.01 | Yes for listed majors and listed crosses |
| `XAUUSD` | 100 oz | 0.01 | Yes (`XAUUSDc`) |
| `XAGUSD` | 5,000 oz | 0.01 | Yes (`XAGUSDc`) |
| `WTI` (`USOIL`) | 1,000 bbl | 0.01 | Yes (`USOILc`, MT5) |
| `BRENT` (`UKOIL`) | 1,000 bbl | 0.01 | Yes (`UKOILc`, MT5) |
| `NATGAS` (`XNGUSD`) | 10,000 | 0.01 | **No** |
| `BTCUSD` | 1 BTC | 0.01 | Yes (`BTCUSDc`); Kenya entity note: BTCUSDc unavailable |

### 3.2 $500 min-lot feasibility at 1× D1 ATR (Gate 2, costs excluded)

Source: `research/brokers/feasibility.md`. ATR values are Gate 2 Yahoo/futures proxies, last bars 2026-12-24/25. **Not** a live Exness ATR.

**Exness Standard / Pro:** at 1.0× D1 ATR, only `USDJPY`, `NZDUSD`, `EURGBP`, `AUDCAD`, `NZDJPY` fit the $5 budget. Metals, energy, and BTC **fail** even at 0.5× ATR. Most other FX majors fail at 1.0× ATR.

**Exness Standard Cent:** mapped 20-instrument Gate 2 universe passed 0.5/1.0/1.5× ATR except `NATGAS` (not offered). Untested crosses were **not** in that 20-instrument feasibility table.

### 3.3 Observed Pro H1 median spreads (demo; not Standard/Cent)

From `research/brokers/profiles/exness-pro.json` `spread_observed_h1` (about 90 days of closed H1 bars ending 2026-12-24/25). Point-to-price conversion uses digits in `live-spec-comparison.md`. These are **Pro** spreads. The Exness cross-check noted Pro spreads tighter than modelled Standard/Cent on gold, USDJPY, and BTC.

| Symbol | Median H1 points | Approx. price spread | Notes |
| --- | ---: | --- | --- |
| EURUSD | 6 | 0.00006 | 5-digit |
| GBPUSD | 7 | 0.00007 | 5-digit |
| USDJPY | 7 | 0.007 | 3-digit |
| USDCHF | 9 | 0.00009 | 5-digit |
| AUDUSD | 6 | 0.00006 | 5-digit |
| NZDUSD | 10 | 0.00010 | 5-digit |
| USDCAD | 10 | 0.00010 | 5-digit |
| EURGBP | 9 | 0.00009 | 5-digit |
| EURJPY | 11 | 0.011 | 3-digit |
| GBPJPY | 15 | 0.015 | 3-digit; p90 42 points |
| AUDJPY | 8 | 0.008 | 3-digit |
| AUDCAD | 12 | 0.00012 | 5-digit |
| GBPCHF | 10 | 0.00010 | 5-digit |
| CHFJPY | 15 | 0.015 | 3-digit |
| NZDJPY | 10 | 0.010 | 3-digit |
| XAUUSD | 168 | 0.168 | digits 3 |
| XAGUSD | 18 | 0.018 | digits 3 |
| WTI | 14 | 0.014 | digits 3 |
| BRENT | 12 | 0.012 | digits 3 |
| NATGAS | 60 | 0.0060 | digits 4 |
| BTCUSD | 448 | 4.48 | digits 2 |

Spreads for the 13 untested crosses: **unknown** in APEX broker profiles. Gate 3B crosses without tick sidecars used a static 1.2–2.5 pip table. That table is not a live Exness measurement.

HistData major median D1 tick spreads (2015+, `research/gate3/strategies/C-meanrev/REPORT.md`): EURUSD 0.35 pips, USDJPY 0.55, GBPUSD 0.92, AUDUSD 0.95, USDCHF 0.99, NZDUSD 1.06, USDCAD 1.12. These are HistData, not Exness.

### 3.4 Session model (APEX implementation)

`src/apex/data/sessions.py`:

- FX default: weekend close Friday 17:00 UTC; Sunday reopen logic as coded.
- Exness metals: `EXNESS_METALS_SCHEDULE` — Friday 22:00 / Sunday 20:00 boundary bars are not treated as weekend closures (PR #21).
- `BTCUSD`: 24/7 (`CRYPTO_24_7_SYMBOLS`).
- Holiday gaps: 24–26 Dec and 31 Dec–2 Jan.

Energy session hours must still be confirmed on live MT5 Symbol Specification.

---

## 4. Group profiles

### 4.1 FX majors

High liquidity relative to crosses. Tightest HistData spreads on EURUSD and USDJPY. Gate 3B (`research/gate3b/fx-majors/report.md`): **no major earns ADMIT-CANDIDATE**. Five majors `NO TRADE`. `GBPUSD` and `USDJPY` reached WATCHLIST only. Intraday H1/M15 negative on 6 of 7 majors. Standard D1 mostly blocked by min lot (230 of 266 Standard D1 dev screens made zero trades).

Trend persistence on majors is weak at the single-asset level (HLWZ 2020 figures cited in Gate 2). Mean reversion failed Gate 3 under 1:2.5 R:R.

### 4.2 FX crosses

Wider spreads; JPY crosses more volatile. Gate 3B crosses (`research/gate3b/fx-crosses/report.md`): all 16 H1 cells collapsed at 2.0–2.5× spread stress; M15 deprioritized. JPY crosses dominated swing results. `AUDCAD` and `GBPCHF` were `NO TRADE`. Z-audit overturned both ADMIT-CANDIDATE labels.

The 13 untested crosses have **no** APEX strategy verdict. Default: `INACTIVE`, research status `UNTESTED`.

### 4.3 Metals

Gold H4 Cent trend/breakout cluster was the strongest metals result, still DSR 0. Silver failed on spread drag (Gate 3B metals: silver spread ~41% of H1 ATR and ~61% of M15 ATR in that report's figures). Standard metals unusable at $500, and 2025–2026 gold prices blocked 100% of Standard H1 signals in the metals holdout note.

### 4.4 Energy

Cent required for D1 sizing. Intraday crude `NO TRADE` (spread vs ATR). `NATGAS` `NO TRADE`: not on Cent; Standard D1 100% min-lot blocked; no intraday HistData (Yahoo `NG=F` D1 only). WTI HistData gap 2023-12 to 2026-06; holdout source switch. Exness WTI re-check changed magnitudes (`research/exness-crosscheck/REPORT.md`).

### 4.5 Crypto

BTCUSD Cent only at $500. Standard skips 95–100% of signals. T09 remains the reference; ROC and VOLEXP are challengers. 24/7 session; weekend financing applies. Binance vs Exness CFD basis exists (cross-check: ~4–5 bp median close difference).

---

## 5. Full 34-row suitability matrix

**Prod.** = production status. **Obs.** = research observation. All Prod. values are `INACTIVE`.

Legend for Obs.: `SHADOW` = exploratory shadow cell exists; `WATCH` = watchlist / investigation; `NO TRADE` = tested and failed; `UNTESTED` = no Gate 3B strategy test.

| # | Symbol | Vol / liq | Session | Spread / cost | Trend vs MR | Macro / news | Breakout / false BO | Correlations (qualitative) | Suitable TF / hold | Candidate families | $500 feasibility | Prod. | Obs. |
| ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | EURUSD | High liq, moderate vol | FX 24/5 | Tightest major (HistData D1 median 0.35 pip; Pro H1 ~0.6 pip) | Weak trend; MR failed Gate 3 | ECB/Fed, US data | High false-break risk intraday | High with GBPUSD, EUR crosses | D1/H4 only if ever; H1/M15 failed | None admitted | Cent sizable; Standard D1 often min-lot fail | INACTIVE | NO TRADE |
| 2 | GBPUSD | High liq, higher vol than EURUSD | FX 24/5 | Wider than EURUSD (HistData 0.92 pip) | Weak trend; D1 MR watchlist only | BoE/Fed, UK data | Intraday ORB failed OOS | High with EURUSD, GBP crosses | D1 Cent watch only | Mean-reversion investigation, not admitted | Cent sizable; Standard D1 fail at 1× ATR | INACTIVE | WATCH |
| 3 | USDJPY | High liq, moderate-high vol | FX 24/5; Tokyo/London | Tight (HistData 0.55 pip; Pro H1 ~0.7 pip) | Trend episodes; 2021–24 uptrend inflated some results | BoJ, US yields, risk | M15 session BO mixed; London DD high | High with JPY crosses | M15 observation; D1 MR weak | Session breakout shadow exploratory | Standard 1× ATR fits Gate 2 table; Cent preferred | INACTIVE | SHADOW |
| 4 | USDCHF | High liq, moderate vol | FX 24/5 | Moderate (HistData 0.99 pip) | Weak; Gate 3B NO TRADE | SNB, EURCHF linkage | Intraday Donchian failed | High with EURUSD (inverse), EURCHF | None suitable on evidence | None | Cent sizable; Standard D1 fail at 1× ATR | INACTIVE | NO TRADE |
| 5 | AUDUSD | High liq, moderate vol | FX 24/5; Asia-sensitive | Moderate (HistData 0.95 pip) | Carry/trend failed holdout | RBA, China, commodities | Intraday Asian ORB failed | High with NZDUSD, AUD crosses | None on evidence | None admitted | Cent sizable; Standard D1 fail at 1× ATR | INACTIVE | NO TRADE |
| 6 | NZDUSD | High liq, moderate vol | FX 24/5; Asia | Wider major (HistData 1.06 pip) | Holdout collapse on swing | RBNZ, dairy/risk | Squeeze/MA failed holdout | High with AUDUSD | None on evidence | None | Standard 1× ATR fits Gate 2; still NO TRADE | INACTIVE | NO TRADE |
| 7 | USDCAD | High liq, moderate vol | FX 24/5; oil beta | Wider major (HistData 1.12 pip) | Weak; holdout collapse | BoC, WTI | Intraday Donchian failed | High with WTI, CAD crosses | None on evidence | None | Cent sizable; Standard D1 fail at 1× ATR | INACTIVE | NO TRADE |
| 8 | EURGBP | Medium-high liq, **low** vol | FX 24/5; London | Cross spread; Pro H1 ~0.9 pip | Mild MR watchlist, holdout slightly negative | ECB/BoE | Intraday failed | High with EURUSD, GBPUSD | D1 Cent investigation only | MR investigation, not admitted | Standard 1× ATR fits; still not admitted | INACTIVE | WATCH |
| 9 | EURJPY | Medium-high liq, high vol | FX 24/5 | Cross; Pro H1 ~1.1 pip | D1 TSMOM watchlist; OOS 0.32 below admit bar | ECB/BoJ, risk | Intraday failed | High with USDJPY, EURUSD | D1 Cent investigation | Trend investigation | Cent sizable; Standard 1× ATR fail | INACTIVE | WATCH |
| 10 | EURCHF | Medium liq, historically low vol with SNB jump risk | FX 24/5 | **Unmeasured** in APEX profiles | Untested in Gate 3B | SNB; 2015-style gap risk | Unknown | High with EURUSD, USDCHF | Unknown | None tested | Specs pending; Cent list includes EURCHF | INACTIVE | UNTESTED |
| 11 | EURAUD | Medium liq, moderate-high vol | FX 24/5 | Unmeasured | Untested | ECB/RBA, commodities | Unknown | EURUSD, AUDUSD | Unknown | None tested | Specs pending; Cent list includes EURAUD | INACTIVE | UNTESTED |
| 12 | EURNZD | Medium-low liq, high vol | FX 24/5 | Unmeasured | Untested | ECB/RBNZ | Unknown | EURAUD, NZDUSD | Unknown | None tested | Specs pending; Cent list includes EURNZD | INACTIVE | UNTESTED |
| 13 | EURCAD | Medium liq, moderate vol | FX 24/5 | Unmeasured | Untested | ECB/BoC, oil | Unknown | EURUSD, USDCAD | Unknown | None tested | Specs pending; Cent list includes EURCAD | INACTIVE | UNTESTED |
| 14 | GBPJPY | Medium liq, **high** vol | FX 24/5 | Wide cross; Pro H1 ~1.5 pip, p90 ~4.2 pip | Carry-tilt long-only in 2013–24; HO +0.10 | BoE/BoJ, risk | Intraday failed 2× costs | High with USDJPY, GBPUSD | H4 investigation only | Carry/trend investigation | Cent sizable; Standard 1× ATR fail | INACTIVE | WATCH |
| 15 | GBPCHF | Medium liq, moderate-high vol | FX 24/5 | Pro H1 ~1.0 pip | Gate 3B NO TRADE | BoE/SNB | H4 Donchian failed costs/HO | GBPUSD, USDCHF | None | None | Cent list; Standard 1× ATR fail | INACTIVE | NO TRADE |
| 16 | GBPAUD | Medium liq, high vol | FX 24/5 | Unmeasured | Untested | BoE/RBA | Unknown | GBPUSD, AUDUSD | Unknown | None tested | Specs pending; Cent list includes GBPAUD | INACTIVE | UNTESTED |
| 17 | GBPCAD | Medium liq, moderate-high vol | FX 24/5 | Unmeasured | Untested | BoE/BoC, oil | Unknown | GBPUSD, USDCAD | Unknown | None tested | Specs pending; Cent list includes GBPCAD | INACTIVE | UNTESTED |
| 18 | GBPNZD | Medium-low liq, high vol | FX 24/5 | Unmeasured | Untested | BoE/RBNZ | Unknown | GBPAUD, NZDUSD | Unknown | None tested | Specs pending; Cent list includes GBPNZD | INACTIVE | UNTESTED |
| 19 | AUDJPY | Medium liq, high vol | FX 24/5 | Pro H1 ~0.8 pip | Strong OOS, **holdout collapse** | RBA/BoJ, risk | Intraday failed | High with USDJPY, AUDUSD | None after HO fail | None admitted | Cent sizable; Standard 1× ATR fail | INACTIVE | NO TRADE |
| 20 | AUDCHF | Medium-low liq | FX 24/5 | Unmeasured | Untested | RBA/SNB | Unknown | AUDUSD, USDCHF | Unknown | None tested | Specs pending; Cent list includes AUDCHF | INACTIVE | UNTESTED |
| 21 | AUDCAD | Medium liq, moderate vol | FX 24/5 | Pro H1 ~1.2 pip | Gate 3B NO TRADE | RBA/BoC, commodities | Intraday failed | AUDUSD, USDCAD | None | None | Standard 1× ATR fits; still NO TRADE | INACTIVE | NO TRADE |
| 22 | AUDNZD | Medium liq, lower vol cross | FX 24/5 | Unmeasured | Untested | RBA/RBNZ | Unknown | Very high AUDUSD–NZDUSD | Unknown | None tested | Specs pending; Cent list includes AUDNZD | INACTIVE | UNTESTED |
| 23 | NZDJPY | Medium liq, high vol | FX 24/5 | Pro H1 ~1.0 pip | H4 squeeze watch/shadow; D1 HO fail | RBNZ/BoJ, risk | Squeeze is the tested BO | High with USDJPY, NZDUSD | H4 Standard observation | Breakout/squeeze shadow exploratory | Standard H4 used in shadow; min-lot skips occur | INACTIVE | SHADOW |
| 24 | NZDCHF | Low-medium liq | FX 24/5 | Unmeasured | Untested | RBNZ/SNB | Unknown | NZDUSD, USDCHF | Unknown | None tested | **Not** on published Cent offered list; specs pending | INACTIVE | UNTESTED |
| 25 | NZDCAD | Low-medium liq | FX 24/5 | Unmeasured | Untested | RBNZ/BoC | Unknown | NZDUSD, USDCAD | Unknown | None tested | **Not** on published Cent offered list; specs pending | INACTIVE | UNTESTED |
| 26 | CADJPY | Medium liq, high vol | FX 24/5 | Unmeasured | Untested | BoC/BoJ, oil | Unknown | USDJPY, USDCAD | Unknown | None tested | Specs pending; Cent list includes CADJPY | INACTIVE | UNTESTED |
| 27 | CADCHF | Low-medium liq | FX 24/5 | Unmeasured | Untested | BoC/SNB | Unknown | USDCAD, USDCHF | Unknown | None tested | **Not** on published Cent offered list; specs pending | INACTIVE | UNTESTED |
| 28 | CHFJPY | Medium liq, high vol | FX 24/5 | Pro H1 ~1.5 pip | Weak D1 trend; high DD; HO fail | SNB/BoJ | Intraday failed | USDJPY, USDCHF | None admitted | None | Cent sizable; Standard 1× ATR fail | INACTIVE | NO TRADE |
| 29 | XAUUSD | High liq, high vol | Metals; Exness Fri 22:00 / Sun 20:00 boundaries | Pro H1 median 0.168; Standard/Cent typical unverified | H4 trend/BO cluster; range regimes lose | USD real yields, risk, geopolitics | Session BO failed metals report | Moderate with XAGUSD; USD inverse often | H4 Cent observation | Trend/Donchian shadow exploratory | **Cent required**; Standard min-lot fail at $500 | INACTIVE | SHADOW |
| 30 | XAGUSD | Lower liq than gold, high vol | Metals schedule | Spread large vs ATR (metals report) | All tested families failed | Gold beta plus industrial | Session BO failed | High with XAUUSD | None | None | Cent sizable on Gate 2 table; still NO TRADE; Standard fail | INACTIVE | NO TRADE |
| 31 | WTI | Medium liq, high vol | Energy hours; confirm live | Pro H1 median 0.014; modelled crude ~0.04 in energy report | D1 Donchian near-miss; HO source-dependent | EIA, OPEC+, inventories | Intraday BO failed | High with BRENT, USDCAD | D1 Cent re-verify only | Trend investigation | Cent required; Standard D1 fail | INACTIVE | WATCH |
| 32 | BRENT | Medium liq, high vol | Energy hours; confirm live | Pro H1 median 0.012 | Seasonality watchlist; thin trades | Same as WTI plus Brent-WTI spread | Intraday failed | High with WTI | D1 Cent investigation | Macro/seasonality deferred | Cent required; Standard D1 fail | INACTIVE | WATCH |
| 33 | NATGAS | Lower liq, **very high** vol | Energy hours; confirm live | Pro H1 median 0.0060; Standard only | Untestable at $500 on tested profiles | EIA storage, weather | Unknown | Weak vs FX; some energy beta | None | None | **Not on Cent**; Standard D1 100% min-lot blocked | INACTIVE | NO TRADE |
| 34 | BTCUSD | High crypto liq, very high vol | **24/7** | Pro H1 median 4.48; Exness vs Binance basis | Trend/momentum holds better than MR | Risk, USD liquidity, crypto-specific | Vol-expansion challenger; MR failed | Low vs FX majors typically; risk-on episodes | D1/H4 Cent observation; H1 T09 already in shadow set | Trend, momentum, vol-expansion | **Cent required**; Standard min-lot fail; Kenya BTCUSDc unavailable | INACTIVE | SHADOW |

---

## 6. Per-instrument notes (evidence, not new tests)

### 6.1 FX majors

**EURUSD — NO TRADE.** Best swing Cent D1 T01 OOS Sharpe +0.22, holdout −0.84. Intraday squeeze negative. Disable: all cells (`research/gate3b/fx-majors/report.md`).

**GBPUSD — WATCHLIST, not admitted.** Cent D1 R09 OOS +0.38, holdout +0.40 on 10 trades, WF selection +0.01, DSR 0. Z-audit: hold from shadow.

**USDJPY — WATCHLIST / exploratory shadow.** M15 London ORB strongest major result, DSR 0.0004, DD 35–39% before later DST/breaker fixes. Asian ORB DST-immune but Exness cross-check flagged HistData vs Exness dev Sharpe 0.65 vs 0.01. Swing carry-tilt holdout negative.

**USDCHF, AUDUSD, NZDUSD, USDCAD — NO TRADE.** Holdout collapses or weak OOS; intraday negative.

### 6.2 Gate 3B crosses

**NZDJPY — exploratory shadow** on Standard H4 squeeze. Clean holdout +0.72; DSR 0; synthetic spreads in discovery; live Standard spread verification pending.

**GBPJPY — investigation.** Cent H4 carry-tilt 100% long; HO +0.10.

**EURJPY — investigation.** Cent D1 T01 OOS +0.32, HO +0.22; below admit bar.

**EURGBP — investigation.** Cent D1 R09 OOS +0.29, HO −0.06.

**AUDJPY, AUDCAD, GBPCHF — NO TRADE** after holdout or cost failure.

**CHFJPY — NO TRADE / weak watch overturned toward no admission.** High DD, HO negative.

### 6.3 Untested crosses (13)

`EURCHF`, `EURAUD`, `EURNZD`, `EURCAD`, `GBPAUD`, `GBPCAD`, `GBPNZD`, `AUDCHF`, `AUDNZD`, `NZDCHF`, `NZDCAD`, `CADJPY`, `CADCHF`.

HistData history exists. No Gate 3B nomination. No profile `symbols` entry. Three names are absent from the published Cent offered list. **All `INACTIVE`. Observation `UNTESTED`.** Any future test requires live offering confirmation, measured spreads, and a pre-registered trial budget.

### 6.4 Metals

**XAUUSD — exploratory shadow** Cent H4 T09. Standard `NO TRADE` at $500. Session-boundary rejections noted in WP-10.

**XAGUSD — NO TRADE.** Spread drag; Standard blocked.

### 6.5 Energy

**WTI — investigation.** HistData T09 looked strong; Exness walk-forward Sharpe collapsed toward zero in the cross-check development protocol; 2025+ Exness continuous run differed from Yahoo. Not shadowed.

**BRENT — investigation.** Seasonality thin sample; sign flip across sources on 4 holdout trades. Forecast not registered.

**NATGAS — NO TRADE / INACTIVE.** Offering and sizing fail.

### 6.6 Crypto

**BTCUSD — exploratory shadow** on Cent. Standard `NO TRADE`. Kenya entity restriction recorded in the Cent profile.

---

## 7. Timeframe suitability (universe-level)

| Timeframe | Majors | Tested crosses | Untested crosses | Metals | Energy | BTC |
| --- | --- | --- | --- | --- | --- | --- |
| D1 | Mostly NO TRADE; GBPUSD watch | Mixed watch / NO TRADE | UNTESTED | Gold watch historically; silver NO TRADE | Cent only; WTI/BRENT investigation; NATGAS NO TRADE | Cent T09 shadow |
| H4 | Mostly NO TRADE | NZDJPY shadow; GBPJPY watch | UNTESTED | XAUUSD shadow; XAGUSD NO TRADE | Mostly NO TRADE / blocked | Cent T09 / ROC / VOLEXP shadow |
| H1 | NO TRADE | NO TRADE (cost collapse) | UNTESTED | Gold weak watch dropped; silver NO TRADE | NO TRADE | T09 in original shadow set; H1 challengers rejected |
| M15 | USDJPY ORB shadow only; others NO TRADE or unrun | Deprioritized after H1 collapse | UNTESTED | Cost-hostile | NO TRADE | Partial Gate 3B; not nominated |

Holding periods: swing (days to weeks) is the only horizon that has produced any watchlist cell after costs, except USDJPY M15 session breakouts, which remain statistically unvalidated and operationally fragile.

---

## 8. Correlation and concentration (qualitative)

APEX has **not** published a 34×34 realized correlation matrix in Git. Qualitative clusters used by risk infrastructure (`src/apex/risk/exposure.py` currency and cluster caps):

| Cluster | Members | Implication |
| --- | --- | --- |
| USD bloc majors | EURUSD, GBPUSD, AUDUSD, NZDUSD, USDCHF, USDCAD, USDJPY | One dollar move hits several slots |
| JPY crosses | USDJPY, EURJPY, GBPJPY, AUDJPY, NZDJPY, CHFJPY, CADJPY | Risk-on/off and BoJ dominate |
| Commodity FX | AUDUSD, NZDUSD, USDCAD and their crosses | Commodity beta |
| Metals | XAUUSD, XAGUSD | Do not treat as independent |
| Crude | WTI, BRENT, USDCAD | Do not treat as independent |
| Crypto | BTCUSD | Separate session and financing |

With max 4 positions and 2% aggregate open risk, two JPY crosses plus gold plus BTC already concentrate risk. Deliverable E therefore requires per-instrument and per-currency caps **in addition to** owner limits.

A full correlation estimate on Exness bars is `UNTESTED (c)` and pending.

---

## 9. Production activation rule

```
FOR each of the 34 instruments:
    IF live contract_specs.json not verified:
        status = INACTIVE
    ELSE IF no strategy has passed admission
         (OUT-OF-SAMPLE VALIDATED + subsequent stages, owner approval):
        status = INACTIVE
    ELSE:
        status may become eligible for PAPER TRADING consideration
        only after stages 5–8 and owner approval
```

Current evaluation of the predicate: **all 34 instruments are `INACTIVE`.**

Exploratory shadow observation on BTCUSD, XAUUSD, NZDJPY, and USDJPY does **not** change production status.

---

## 10. Pending Exness work (checklist)

1. Export live `contract_specs.json` for Standard and Standard Cent on the owner's entity, all 34 symbols.
2. Confirm offering of `CADCHF`, `NZDCAD`, `NZDCHF`, and all Cent crosses.
3. Confirm cent contract sizes for XAGUSD, WTI, BRENT.
4. Measure typical and news-window spreads; replace static cross tables.
5. Record live swaps (the Pro demo snapshot showed many zeros, possibly swap-free demo — not a live schedule).
6. Re-run admitted-observation cells on Exness history where the cross-check already flagged source dependence.
7. Pre-register any test of the 13 untested crosses **before** looking at holdout.
8. Keep every instrument `INACTIVE` until a strategy actually passes admission.

---

## 11. Disclaimer

This matrix is research documentation. It is not financial advice. No instrument is approved for live or demo trading.

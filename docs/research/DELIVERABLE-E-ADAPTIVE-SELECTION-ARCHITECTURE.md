# Deliverable E — Adaptive Selection Architecture

| Field | Value |
| --- | --- |
| Programme | Project APEX Adaptive Strategy Discovery & Live-Trading Readiness |
| Deliverable | E — Adaptive Strategy Selection Architecture |
| Date | 2026-12-25 (UTC) |
| Base commit | `origin/develop` at `eaf0e4209ecc858761eb897268253490a4dd94d1` |
| Companion documents | [Deliverable C](DELIVERABLE-C-STRATEGY-CATALOGUE.md), [Deliverable D](DELIVERABLE-D-INSTRUMENT-SUITABILITY-MATRIX.md) |
| Architecture records | [ADR-0005](../decisions/0005-production-package-architecture.md), [ADR-0007](../decisions/0007-trade-management.md) |

This document specifies a **controlled** Adaptive Strategy Selection Engine. It is a design for integration with `src/apex/`. It is **not** an authorization to implement, to grant adaptive selectors capital authority, or to trade.

**Current production fact:** `EqualWeightSelector` is authoritative. `BmaSkepticalSelector` and `ThompsonBanditSelector` have `has_authority=False`. Gate 3C found that adaptive selection did **not** beat equal weight on the primary Cent book, and that choosing among selection methods had CSCV PBO **0.7284**. Any future adaptive authority must beat that baseline on **clean prospective** evidence.

**Safety invariant:** `apex.execution.ExecutionInterlock` keeps live routing hard-locked. `ApexPipeline` refuses `LIVE_BROKER`. Selection never talks to a broker.

---

## 1. Purpose and non-goals

### 1.1 Purpose

Given a frozen set of lifecycle-eligible strategies and a 34-instrument universe in which non-admitted instruments are `INACTIVE` (Deliverable D), the engine:

1. Labels the current market regime, with uncertainty.
2. Scores eligible strategies on a multi-factor card.
3. Proposes allocation weights.
4. Submits those proposals to portfolio construction and then to the **independent Risk Authority**.
5. Abstains or de-risks when confidence is low.

### 1.2 Non-goals

- Unsupervised live mutation of strategy parameters.
- Winner-chasing on trailing Sharpe.
- Replacing the Risk Authority.
- Promoting any strategy to `PRODUCTION APPROVED`.
- Activating `INACTIVE` instruments.
- Using ML regime models or bandits as default authority.

---

## 2. Integration with `src/apex/`

ADR-0005 layering is preserved. The selection engine sits in Layer 4 and cannot import execution or risk internals except through published contracts.

```
apex.data feed
    -> FailClosedDataQualityGate
    -> apex.strategies (signals) + apex.regimes (RegimeState)
    -> Adaptive Selection Engine  [this specification]
         authoritative path today: EqualWeightSelector
         challenger path: BMA / bandit / regime-conditioned  (has_authority=False)
    -> EqualWeightPortfolioConstructor  -> OrderIntent only
    -> IndependentRiskAuthority         -> signed RiskDecision or VETO
    -> ExecutionInterlock + OMS
    -> SimulatedBrokerAdapter           (live adapter hard-locked)
    -> DefaultReconciler
    -> HashChainedLedgerStore + DriftMonitor + Supervisor
```

Runtime composition root: `src/apex/runtime/pipeline.py` (`ApexPipeline`).

| Component | Path | Role relative to selection |
| --- | --- | --- |
| Pipeline | `src/apex/runtime/pipeline.py` | Wires data → strategies/regime → selection → portfolio → risk → OMS → interlock → reconciler → monitoring |
| Regime | `src/apex/regimes/classifier.py`, `interfaces.py` | Causal `RegimeState` with `confidence` |
| Selection | `src/apex/selection/selectors.py`, `interfaces.py`, `logger.py` | Weights; challenger logger fail-closed if `has_authority=True` is passed to a challenger |
| Portfolio | `src/apex/portfolio/constructor.py` | Slot risk, lot flooring, max positions priority |
| Risk | `src/apex/risk/authority.py` | Unconditional veto; owner limits |
| Monitoring | `src/apex/monitoring/drift.py`, `ledger.py`, `supervisor.py` | Forecast-band drift, hash chain, suspend |
| Execution | `src/apex/execution/oms.py`, `live_adapter.py` | Interlock; live skeleton hard-disabled |
| Calendar | `src/apex/trade_management/calendar.py` | Event-risk input; unassessed calendar fails safe to HIGH |

Selection outputs `SelectionWeights` only. It never sizes lots, never signs risk decisions, and never places orders.

---

## 3. Eligible set and instrument gate

A strategy may enter the selection pool only if **all** of the following hold:

1. Lifecycle stage is recorded in the registry; no skipped-stage promotion is treated as validation.
2. The instrument is not `INACTIVE` **or** the run is explicitly a shadow/research observation of an exploratory cell. Production eligibility requires admission (Deliverable D).
3. Code hash matches the pinned registry hash (`src/apex/strategies/registry.py`).
4. Data-quality gate passed for that symbol/timeframe.
5. Drift monitor has not suspended the strategy.
6. Risk Authority has not suspended the strategy or engaged the kill switch.

Today, production eligibility is empty. Shadow observation may continue on the exploratory set already registered, still without live orders.

`NO TRADE` is a first-class candidate on every instrument (Gate 3C design).

---

## 4. Regime detection layer

### 4.1 Required labels

The engine must be able to emit, per symbol and timeframe:

| Label | Meaning |
| --- | --- |
| Trending | Directional persistence above a causal threshold |
| Ranging | Low directional persistence |
| High vol | Realized vol above a causal percentile |
| Low vol | Realized vol below a causal percentile |
| Expansion | Vol rising from a compressed state |
| Contraction | Vol falling into compression |
| Breakout | Range break with expansion confirmation |
| Transition | Recent label change; posterior unstable |
| Uncertain / conflicting | Detectors disagree or confidence below threshold |

The implemented classifier (`CausalTrendVolRegimeClassifier`) currently emits `TRENDING_LOW_VOL`, `TRENDING_HIGH_VOL`, `RANGING_LOW_VOL`, `RANGING_HIGH_VOL`, `STRESS`, `UNKNOWN`. That 4-state map is the **baseline**. Expansion, contraction, breakout, transition, and uncertain are **specified extensions**. They are `UNTESTED (c)` until implemented and compared with the baseline.

`RegimeState.confidence` already exists (`src/apex/regimes/interfaces.py`). The engine must treat missing or low confidence as abstain.

### 4.2 Methods compared

| Method | Type | APEX status | Role |
| --- | --- | --- | --- |
| Q07-style SMA/ATR trend score + RV percentile | Rule / statistical | Implemented, causal, parity-tested | **Default labeler** |
| ATR-percentile squeeze / expansion | Rule | Used inside `VolSqueezeBreakoutStrategy` | Expansion / contraction feature |
| GARCH(1,1) or EWMA vol | Statistical | EWMA used in research risk notes; GARCH not in runtime | Vol state; EWMA default (Gate 2 Q04) |
| Gaussian HMM, forward-filtered | Statistical | Gate 3 research; FAIL as overlay | Challenger labeler only |
| Statistical jump model | Statistical | Gate 3 research; FAIL as overlay; fewer switches | Challenger labeler only |
| Bayesian online change-point | Statistical | Not implemented | Transition detector challenger |
| Supervised ML / HMM-ML hybrids | ML | Not implemented; Family 10 deferred | Forbidden as default |

**LIT (b).** Hamilton (1989) *Econometrica*; Adams and MacKay (2007) BOCPD; Hansen and Lunde (2005) on GARCH comparisons; Shu, Yu and Mulvey (2024) jump-model equity study. None of these papers validates APEX trading overlays. Gate 3 D showed HMM and jump filters failed to beat Q07 on APEX hosts.

**Rule:** a complex detector may replace or augment Q07 only if a pre-registered study shows lower misclassification cost **and** no turnover blow-up, net of retail costs, on Exness OOS data.

### 4.3 Uncertainty, delay, and misclassification cost

The regime layer must log, causally:

| Metric | Definition |
| --- | --- |
| Classification uncertainty | `1 - confidence`, or posterior entropy if a probabilistic model is used |
| Transition delay | Bars from a retrospectively identified change to the online label change (research diagnostic only; retrospective labels must never enter live decisions) |
| Misclassification cost | Incremental net PnL, turnover, and drawdown versus a frozen host strategy when the label is wrong |
| Conflict | Disagreement among Q07, vol-expansion, and any challenger |

**Mandatory abstain / de-risk:**

- If `label == UNKNOWN` or warmup incomplete → no new entries from regime-conditioned rules.
- If confidence < pre-registered threshold (design default **0.60**, owner-adjustable only by recorded decision) → **abstain** (weight 0 for regime-conditioned books) or **de-risk** (equal-weight continues only if the strategy itself does not require the regime gate).
- If detectors conflict → label `UNCERTAIN`; same abstain/de-risk.
- If data-quality gate fails → fail closed; no classification-driven trade.

Hard regime flattening already inflated turnover in Gate 3 D. Therefore regime labels may **gate or haircut** a strategy; they may not force high-frequency on/off switching without hysteresis (minimum dwell, design default: 1 decision cycle for D1/H4; longer for M15).

### 4.4 Causality

Features at decision time `t` use only closed bars `<= t` (or `t-1` if `shift_by_one=True`, matching Gate 3C Stage 1). Future perturbation must leave the label unchanged. The production classifier already has no-look-ahead tests (`docs/engineering/streams/alpha.md`).

---

## 5. Multi-factor strategy scoring

Each eligible strategy `s` on instrument `i` receives a score card. Factors are computed only from information strictly before the decision timestamp.

| Factor | What is measured | Fail / haircut rule |
| --- | --- | --- |
| Regime fit | Historical net payoff of `s` in the current label, with minimum sample | If sample < minimum, use unconditional score only; do not invent a regime edge |
| Long-term OOS reliability | Walk-forward OOS Sharpe, profit factor, trade count on frozen windows | Below pre-registered floor → ineligible |
| Recent OOS reliability | Trailing window (Gate 3C used 504 days) | Degradation vs long-term → haircut, not automatic promotion of a hotter neighbour |
| Expected net return after costs | Spread, slippage, swap, financing | If stressed costs (1.5× / 2.0×) flip the sign → ineligible |
| Drawdown / tail risk | Max DD, rolling 5d/20d DD, left-tail loss | Breach of forecast band or owner DD → suspend |
| Liquidity / spread | Current spread vs baseline; session | Spread > 2× baseline → no new entries |
| Signal quality | Hit rate, MAE/MFE, skip rate (`MIN_LOT_EXCEEDS_BUDGET`) | Skip rate above cap → ineligible on that profile |
| Model uncertainty | Parameter-neighbour stability; DSR; PBO of the **selection** study | DSR < 0.95 blocks production promotion |
| Correlation with active strategies | Return correlation and shared currency/cluster | Excess cluster risk → haircut or drop |
| Degradation indicators | Drift monitor alarms (`src/apex/monitoring/drift.py`) | CRITICAL → suspend; persistent WARN → review |

Scores are **not** a license to concentrate. Caps in §7 bind after scoring.

**Anti-fabrication:** live scores may use only recorded shadow/paper/live ledgers and frozen research windows. Illustrative numbers are forbidden.

---

## 6. Controlled adaptation methods

Gate 3C methods remain the reference implementations (`research/gate3c/selection/PLAN.md`, `src/apex/selection/selectors.py`).

| Method | Gate 3C ID | Authority today | Design role |
| --- | --- | --- | --- |
| Equal weight | M6 | **Yes** | Authoritative baseline until beaten prospectively |
| Skeptical BMA | M3 | No | Challenger logger |
| 50-draw Thompson contextual bandit | M4 | No | Challenger logger |
| Regime-conditioned deterministic | M5 | No | Research only; underperformed EW on Cent |
| Performance-weighted chasing | M2 | No | **Forbidden** as authority (holdout collapse in Gate 3C) |
| Static best walk-forward | M1 | No | Research comparator |
| NO-TRADE gate | M7 | No | Research comparator |

### 6.1 Regime-conditioned selection

Allowed only as a **challenger**. Must use causal labels, hysteresis, and `NO TRADE`. Gate 3C M5 Cent development Sharpe +0.59 versus M6 +0.97. Not eligible for authority on that evidence.

### 6.2 Bayesian model averaging

Skeptical prior as in Gate 3C (`tau_0 = 0.35 / sqrt(252)`). Posterior weight only if posterior mean > 0. Quarterly re-estimation. Challenger only.

### 6.3 Constrained contextual bandits

Context = causal regime label + cost/spread state. Constraints: weight caps, hysteresis `ΔSR = 0.15` as in Gate 3C, 50-draw smoothing, deterministic seed logged. Single-draw Thompson is forbidden for any authority decision (Gate 3C seed instability). Challenger only.

### 6.4 Bounded online updates

If later authorized, online updates may change **selection weights** only inside a published envelope:

- Update frequency no faster than the pre-registered cycle (Gate 3C: quarterly).
- Learning rate / posterior update bounded.
- No intra-day weight chasing.
- No parameter mutation of the underlying strategy.
- Every update written to the hash-chained ledger.

Unbounded online learning is forbidden.

---

## 7. Anti-winner-chasing safeguards

These safeguards are mandatory for any selector, including equal weight.

| Safeguard | Specification |
| --- | --- |
| Minimum evidence | No weight increase without a pre-registered minimum trade count and minimum calendar span. Design default: ≥ 30 closed trades **and** ≥ 90 days of prospective shadow/paper, unless the owner records a different number **before** seeing results. |
| Confidence thresholds | Regime confidence and score-card confidence must clear thresholds; else abstain. |
| Cooldown | After a switch, the new incumbent is locked for a cooldown (design default: one quarterly cycle, matching Gate 3C minimum hold). |
| Hysteresis | Challenger must beat incumbent by a pre-registered margin (`ΔSR = 0.15` in Gate 3C) . |
| Per-strategy cap | Design default: no strategy above 30% of risk budget (Gate 3C M2 cap, reused as a hard limit). |
| Per-instrument cap | Design default: no instrument above 40% of risk budget. |
| Currency / cluster cap | `src/apex/risk/exposure.py` defaults: 1.5% equity per currency and per cluster. |
| `INACTIVE` instruments | Weight forced to 0. |
| Degradation | Drift CRITICAL or persistent RETURN_DEGRADATION → strategy weight 0 pending review. |
| Multiple testing | Selection-method choice itself is a trial. Gate 3C PBO 0.7284 means historical winner-picking among selectors is not trusted. |
| Independent Risk Authority veto | Always on. Selection cannot override. |

Winner-chasing without these controls is a documented failure mode (Gate 3C M2: contaminated holdout Sharpe −0.13, max DD 40.3%).

---

## 8. Independent Risk Authority veto

The Risk Authority (`src/apex/risk/authority.py`) has unconditional veto over every `OrderIntent`. Selection and portfolio construction cannot bypass it.

Owner limits enforced (charter + authority docstring):

| Limit | Value |
| --- | --- |
| Reference account | **USD 500** |
| Risk per trade | **1%** ($5), fixed-fractional ATR, round **down** to lot step, skip below min lot |
| Minimum R:R | **1:2.5** when a target is present |
| Max concurrent positions | **4** |
| Max aggregate open risk | **2%** ($10) |
| Daily DD ceiling | **2.5%** |
| Rolling breakers | **4% / 5-day**, **6% / 20-day** |

Additional CODE-14 controls: currency caps, cluster caps, margin/leverage, stops level, kill switch, durable state. Fail closed on missing specs, missing FX rates, corrupt state, or clock anomalies.

OMS requires a verified HMAC-SHA256 `RiskDecision`. `ExecutionInterlock.assert_live_allowed()` raises in every default path.

If selection proposes a book that violates any limit, the authority **vetoes or resizes down**. It never sizes up.

---

## 9. Research adaptation vs production adaptation

| Dimension | Research adaptation | Production adaptation |
| --- | --- | --- |
| Purpose | Compare selectors, regimes, scores | Operate a frozen, owner-approved envelope |
| Data | Historical + shadow logs | Prospective paper/live only after authorization |
| Parameter changes | Allowed inside a pre-registered grid; every trial logged | **Forbidden** outside the approved envelope |
| Selector authority | Challengers log only | Only the owner-approved selector has authority |
| Model refit | Walk-forward, purged, embargoed | Refit only on the approved schedule, same spec |
| Live mutation | N/A | **No unsupervised live mutation** |
| Promotion | Cannot skip lifecycle stages | Requires stages 5–9 evidence and owner approval |
| Failure | Record REJECTED / DEFER | Suspend; revert to equal weight or `NO TRADE` |

**Approved parameter envelope** means: strategy parameters, selector hyperparameters, regime windows, caps, and cooldowns written down, hashed, and owner-approved **before** the production window. Any change is a new research trial, not a silent live edit.

Research may run BMA, bandits, HMM labelers, and score-card variants. Production may not inherit those results without a new ratification.

---

## 10. Monitoring, ledger, and degradation

`src/apex/monitoring/drift.py` already encodes forecast-band rules: drawdown breach, return degradation, trade-frequency anomaly, feed staleness, ledger invalid. Selection must consume suspension outcomes; it must not re-enable a suspended strategy.

Every selection decision records:

- timestamp, selector id, `has_authority`
- regime label, confidence, conflict flags
- score card per strategy
- weights before and after caps
- Risk Authority verdicts
- data-quality and drift states

Records go to the hash-chained ledger (`src/apex/monitoring/ledger.py`). Challenger decisions use `ChallengerLogger` with `has_authority=False`.

---

## 11. Abstain and de-risk policy

The engine prefers **flat** over a low-confidence trade.

| Condition | Action |
| --- | --- |
| Instrument `INACTIVE` for the run mode | Weight 0 |
| Regime `UNKNOWN` / `UNCERTAIN` | Regime-conditioned books abstain; EW may continue only for strategies that do not require the gate |
| Confidence below threshold | Abstain or de-risk |
| Spread or news window | No new entries |
| Daily or rolling DD breaker | Risk Authority halts new entries |
| Kill switch | Halt |
| No strategy passes score floors | `NO TRADE` |

---

## 12. Validation plan before any authority change

Adaptive authority may be reconsidered only after:

1. Frozen equal-weight baseline remains the control.
2. ≥ 6 months of clean prospective shadow/paper logs (Gate 3C recommendation), inside pre-registered bands.
3. Challenger beats equal weight on a pre-registered metric **after costs**, with PBO and DSR reported.
4. No lifecycle stage skipped.
5. Live Exness specs verified.
6. Owner approval.

Until then: equal weight remains authoritative; BMA and bandit remain zero-authority loggers; all 34 instruments remain production-`INACTIVE`.

---

## 13. Implementation mapping (future work, not authorized here)

If the owner later authorizes implementation, the work belongs in:

- `src/apex/regimes/` — extended labels, confidence, conflict
- `src/apex/selection/` — score card, caps, cooldown, still behind `has_authority`
- `src/apex/runtime/pipeline.py` — wiring only
- `src/apex/monitoring/` — selection decision events
- tests under `tests/` for causality, fail-closed authority, and veto

This deliverable does **not** modify those files.

---

## 14. Disclaimer

This architecture is a research specification. It is not a production approval, not financial advice, and not authorization to trade. No strategy is `PRODUCTION APPROVED`.

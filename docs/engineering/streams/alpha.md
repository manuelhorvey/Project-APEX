# Wave 2 Stream 2 — Alpha, Regimes, Selection & Portfolio (`alpha`)

## Ownership

- `src/apex/strategies/**` (Layer 3)
- `src/apex/regimes/**` (Layer 3)
- `src/apex/selection/**` (Layer 4)
- `src/apex/portfolio/**` (Layer 4)
- Matching unit, integration/parity, and failure-mode tests

## Architectural Boundaries (ADR-0005)

- `apex.strategies` and `apex.regimes` are pure causal Layer 3 packages with zero imports of `apex.brokers`, `apex.risk`, `apex.execution`, `apex.reconciliation`, or `apex.cli`.
- `apex.selection` and `apex.portfolio` are Layer 4 packages. `EqualWeightPortfolioConstructor` proposes `OrderIntent` objects only; independent risk approval/veto belongs exclusively to `apex.risk`.
- Zero third-party array dependencies (`numpy`/`pandas` not required in runtime `pyproject.toml`). All indicators, percentiles, regime statistics, and BMA/Thompson posteriors are strictly typed pure Python.

## Implemented Components

### 1. `apex.strategies`
- `InMemoryStrategyRegistry`: implements `StrategyRegistry` Protocol with duplicate/missing fail-closed `GovernanceError`, research lifecycle catalog loader (`research/registry/strategy_registry.json`), and SHA-256 pinned-file verification (`shadow_candidates_p1_p3_pinned_hashes.json`).
- Live shadow strategies ported with **exact bar-by-bar parity** against `apexlive`/`apexbt`:
  - `T09DonchianEnsembleStrategy` (`T09_BTC_D1_CENT`, `T09_BTC_H4_CENT`, `T09_BTC_H1_CENT`)
  - `T09ReplicaStrategy` (`BTC_T09_H4_STOP3` portfolio slot)
  - `XauT09DonchianStrategy` (`P1_XAUUSD_T09_H4_CENT`: `T09_20_10_atr_trail`)
  - `VolSqueezeBreakoutStrategy` (`P1_NZDJPY_SQZ_H4_STD`: `SQZ_p60_fixed_2p5r`)
  - `BtcRocTrendStrategy` (`P2_BTCUSD_ROC_H4_CENT`: `ROC_EXITS`)
  - `BtcVolExpansionStrategy` (`P3_BTCUSD_VOLEXP_H4_CENT`: `VOLEXP_EXITS`)
  - `SessionOrbStrategy` (`P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` with `ZoneInfo('Europe/London')` BST/GMT DST handling, and `P3_USDJPY_ORBASIA_M15_STD` on UTC)
- `build_shadow_strategy_registry`: builds the complete 10-strategy registry matching `research/live/forecasts/*.json`.

### 2. `apex.regimes`
- `CausalTrendVolRegimeClassifier`: strictly causal Q07-style 4-state baseline (`TRENDING_LOW_VOL`, `TRENDING_HIGH_VOL`, `RANGING_LOW_VOL`, `RANGING_HIGH_VOL`, plus `UNKNOWN` during warmup and optional `STRESS`).
- Verified 0/250 mismatches against Gate 3C `stage1_generate_components.py` on `btc_d1_2025_fixture.csv`, plus strict no-look-ahead causality tests.

### 3. `apex.selection`
- `EqualWeightSelector` (`M6_EQUAL_WEIGHT`): approved authoritative live baseline (`has_authority=True`).
- `BmaSkepticalSelector` (`M3_BMA_SKEPTICAL`): exact conjugate Normal-Normal BMA port (< 1e-12 numerical parity vs Gate 3C Stage 2), strictly `has_authority=False`.
- `ThompsonBanditSelector` (`M4_BANDIT_THOMPSON`): regime-conditional empirical Bayes Thompson sampling with deterministic per-date seeding and hysteresis, strictly `has_authority=False`.
- `InMemoryChallengerLogger` and `JsonlChallengerLogger`: fail-closed `GovernanceError` if `has_authority=True` is ever passed, with quarterly deduplication.

### 4. `apex.portfolio`
- `EqualWeightPortfolioConstructor`: 0.5% slot risk (`slot_risk_pct=0.005`), close-before-open processing, deterministic priority ordering when `max_concurrent_positions` is reached, `floor_to_lot_step` sizing, and `SkippedSignal` audit records.
- `default_shadow_portfolio_slots`: builds the 4 pre-registered `PORTFOLIO_EQW_M6` slots.

## Parity Verification Summary

| Strategy / Component | Fixture | Bars | Signals | Mismatches vs Reference |
| --- | --- | ---: | ---: | ---: |
| `T09_BTC_D1_CENT` | `btc_d1_2025_fixture.csv` | 250 | 169 | 0 |
| `T09_BTC_H4_CENT` | `btcusd_h4_fixture.csv` | 2,370 | 2,209 | 0 |
| `BTC_T09_H4_STOP3` | `btcusd_h4_fixture.csv` | 2,370 | 2,209 | 0 |
| `P1_XAUUSD_T09_H4_CENT` | `xauusd_h4_fixture.csv` | 1,725 | 124 | 0 |
| `P1_NZDJPY_SQZ_H4_STD` | `nzdjpy_h4_fixture.csv` | 1,735 | 24 | 0 |
| `P2_BTCUSD_ROC_H4_CENT` | `btcusd_h4_fixture.csv` | 2,370 | 1,769 | 0 |
| `P3_BTCUSD_VOLEXP_H4_CENT` | `btcusd_h4_fixture.csv` | 2,370 | 2,249 | 0 |
| `P3_USDJPY_ORBLON_M15` | `usdjpy_m15_fixture.csv` | 10,227 | 152 | 0 |
| `P3_USDJPY_ORBASIA_M15` | `usdjpy_m15_fixture.csv` | 10,227 | 129 | 0 |
| `CausalTrendVolRegimeClassifier` | `btc_d1_2025_fixture.csv` | 250 | 250 | 0 |
| `BmaSkepticalSelector` | synthetic 300d panel | 300 | 3 inst | 0 (diff < 1e-12) |

## Needs Contract Change

- None required. All 4 subpackages satisfy the frozen `src/apex/domain`, `src/apex/config`, `src/apex/observability`, and subpackage `interfaces.py` contracts cleanly.
- Note for future director review (optional enhancement): `PortfolioConstructor.build_intents(signals, weights, state)` currently takes reference entry prices via constructor state (`update_reference_prices`) or optional keyword `entry_prices` because `PortfolioState` does not carry a `mark_prices: Mapping[str, float]` field; adding `mark_prices` to `PortfolioState` in a future batched contract update would eliminate stateful price caching.

"""Strategy selection implementations (equal-weight baseline + challengers).

Ported from ``research/gate3c/selection/stage2_selection_engine.py``:
- ``EqualWeightSelector`` (``M6_EQUAL_WEIGHT``, approved live baseline)
- ``BmaSkepticalSelector`` (``M3_BMA_SKEPTICAL``, zero-authority challenger)
- ``ThompsonBanditSelector`` (``M4_BANDIT_THOMPSON``, zero-authority challenger)
"""

from __future__ import annotations

import math
import random
import statistics
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import MappingProxyType

from apex.observability import MetricsRegistry, get_logger
from apex.regimes import RegimeState, to_research_regime_code
from apex.selection.interfaces import SelectionWeights

__all__ = [
    "BmaSkepticalSelector",
    "ChallengerDecision",
    "EqualWeightSelector",
    "ReturnStats",
    "ThompsonBanditSelector",
    "compute_return_stats",
]

LOGGER = get_logger("apex.selection.selectors")


@dataclass(frozen=True, slots=True)
class ReturnStats:
    """Causal summary statistics over a slice of daily strategy returns."""

    n: int
    sharpe: float
    max_dd: float
    pf: float
    mean: float
    std: float


def compute_return_stats(rets: Sequence[float]) -> ReturnStats:
    """Compute Sharpe, max drawdown, and profit factor matching Stage 2 exactly."""
    n = len(rets)
    if n < 20:
        return ReturnStats(n=n, sharpe=0.0, max_dd=0.0, pf=0.0, mean=0.0, std=0.0)
    mu = sum(rets) / float(n)
    sd = statistics.stdev(rets)
    sr = (mu / sd * math.sqrt(252.0)) if sd > 1e-12 else 0.0
    eq = 1.0
    peak = 1.0
    mdd = 0.0
    pos = 0.0
    neg = 0.0
    for r in rets:
        eq *= 1.0 + r
        if eq > peak:
            peak = eq
        dd = (peak - eq) / peak if peak > 0.0 else 0.0
        if dd > mdd:
            mdd = dd
        if r > 0.0:
            pos += r
        elif r < 0.0:
            neg += abs(r)
    pf = (pos / neg) if neg > 1e-12 else (9.99 if pos > 0.0 else 0.0)
    return ReturnStats(n=n, sharpe=sr, max_dd=mdd, pf=pf, mean=mu, std=sd)


@dataclass(frozen=True, slots=True)
class ChallengerDecision:
    """Full zero-authority challenger output (weights + diagnostics)."""

    weights: SelectionWeights
    expected_sharpe: Mapping[str, float] = field(
        default_factory=lambda: MappingProxyType({})
    )
    chosen_per_instrument: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({})
    )


def _causal_dates(
    return_history: Mapping[str, Mapping[str, float]],
    decision_date: str,
    lookback_days: int,
) -> list[str]:
    """Return sorted dates strictly before ``decision_date`` (capped at lookback)."""
    dates: set[str] = set()
    for series in return_history.values():
        for d in series:
            if d < decision_date:
                dates.add(d)
    ordered = sorted(dates)
    if len(ordered) > lookback_days:
        ordered = ordered[-lookback_days:]
    return ordered


def _date_to_utc(decision_date: str) -> datetime:
    return datetime.fromisoformat(f"{decision_date}T00:00:00+00:00").astimezone(UTC)


class EqualWeightSelector:
    """Approved live baseline: equal risk weight across all active strategies.

    Port of ``M6_EQUAL_WEIGHT`` from Gate 3C ``stage2_selection_engine.py``.
    """

    def __init__(
        self,
        *,
        selector_id: str = "M6_EQUAL_WEIGHT",
        has_authority: bool = True,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._selector_id = selector_id
        self._has_authority = has_authority
        self._metrics = metrics

    @property
    def selector_id(self) -> str:
        """Unique identifier for this selector."""
        return self._selector_id

    def compute_weights(
        self,
        strategy_ids: Sequence[str],
        regime: RegimeState | None = None,
        *,
        timestamp: datetime | None = None,
    ) -> SelectionWeights:
        """Assign equal normalized weights ``1 / N`` across ``strategy_ids``."""
        if not strategy_ids:
            msg = "EqualWeightSelector requires at least one strategy_id"
            raise ValueError(msg)
        if len(set(strategy_ids)) != len(strategy_ids):
            msg = "strategy_ids must not contain duplicates"
            raise ValueError(msg)
        w = 1.0 / float(len(strategy_ids))
        weights = MappingProxyType(dict.fromkeys(strategy_ids, w))
        ts = (
            timestamp
            if timestamp is not None
            else (regime.timestamp if regime is not None else datetime.now(UTC))
        )
        if self._metrics is not None:
            self._metrics.inc("apex.selection.equal_weight_calls")
        return SelectionWeights(
            selector_id=self._selector_id,
            timestamp=ts,
            weights=weights,
            has_authority=self._has_authority,
        )


class BmaSkepticalSelector:
    """Zero-authority conjugate Normal-Normal BMA selector (``M3_BMA_SKEPTICAL``).

    Exact causal port of ``M3_BMA_SKEPTICAL`` from ``stage2_selection_engine.py``.
    Always emits ``has_authority=False``.
    """

    def __init__(
        self,
        *,
        selector_id: str = "M3_BMA_SKEPTICAL",
        prior_annual_sharpe: float = 0.35,
        temperature: float = 2.0,
        min_observations: int = 60,
        min_posterior_sharpe: float = 0.05,
        min_posterior_prob: float = 0.05,
        lookback_days: int = 504,
        return_history: Mapping[str, Mapping[str, float]] | None = None,
        instrument_map: Mapping[str, str] | None = None,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._selector_id = selector_id
        self._tau0_sq = (prior_annual_sharpe / math.sqrt(252.0)) ** 2
        self._temp = float(temperature)
        self._min_obs = int(min_observations)
        self._min_post_sr = float(min_posterior_sharpe)
        self._min_post_prob = float(min_posterior_prob)
        self._lookback_days = int(lookback_days)
        self._return_history = return_history or {}
        self._instrument_map = instrument_map or {}
        self._metrics = metrics

    @property
    def selector_id(self) -> str:
        """Unique identifier for this challenger selector."""
        return self._selector_id

    def evaluate(
        self,
        *,
        decision_date: str,
        instruments: Sequence[str],
        inst_to_cands: Mapping[str, Sequence[str]],
        return_history: Mapping[str, Mapping[str, float]],
    ) -> ChallengerDecision:
        """Run strictly causal BMA-skeptical allocation for ``decision_date``."""
        hist_dates = _causal_dates(return_history, decision_date, self._lookback_days)
        raw_w: dict[str, float] = {}
        exp_sharpe: dict[str, float] = {}
        chosen: dict[str, str] = {}

        for inst in instruments:
            log_ml: dict[str, float] = {"NO_TRADE": 0.0}
            post_sr: dict[str, float] = {"NO_TRADE": 0.0}
            for cand in inst_to_cands.get(inst, ()):
                series = return_history.get(cand, {})
                s = [
                    series[d]
                    for d in hist_dates
                    if d in series and math.isfinite(series[d])
                ]
                n = len(s)
                if n < self._min_obs:
                    continue
                sd = statistics.stdev(s)
                if sd <= 1e-12:
                    continue
                z_bar = (sum(s) / float(n)) / sd
                se_sq = 1.0 / float(n)
                post_var = 1.0 / (1.0 / self._tau0_sq + float(n))
                post_mu = post_var * (float(n) * z_bar)
                lbf = 0.5 * math.log(se_sq / (se_sq + self._tau0_sq)) + 0.5 * (
                    z_bar**2
                ) * (self._tau0_sq / (se_sq * (se_sq + self._tau0_sq)))
                log_ml[cand] = lbf
                post_sr[cand] = post_mu * math.sqrt(252.0)

            max_l = max(log_ml.values())
            probs = {k: math.exp((v - max_l) / self._temp) for k, v in log_ml.items()}
            z_sum = sum(probs.values())
            probs = {k: v / z_sum for k, v in probs.items()}

            inst_active = {
                k: probs[k]
                for k in probs
                if k != "NO_TRADE"
                and post_sr[k] > self._min_post_sr
                and probs[k] > self._min_post_prob
            }
            if inst_active:
                for k, p in inst_active.items():
                    raw_w[k] = p
                    exp_sharpe[k] = post_sr[k]
                chosen[inst] = max(inst_active, key=lambda k: inst_active[k])
            else:
                chosen[inst] = "NO_TRADE"

        tot = sum(raw_w.values())
        norm_w = {c: v / tot for c, v in raw_w.items()} if tot > 0.0 else {}
        if self._metrics is not None:
            self._metrics.inc("apex.selection.bma_calls")
        return ChallengerDecision(
            weights=SelectionWeights(
                selector_id=self._selector_id,
                timestamp=_date_to_utc(decision_date),
                weights=MappingProxyType(norm_w),
                has_authority=False,
            ),
            expected_sharpe=MappingProxyType(exp_sharpe),
            chosen_per_instrument=MappingProxyType(chosen),
        )

    def compute_weights(
        self,
        strategy_ids: Sequence[str],
        regime: RegimeState | None = None,
    ) -> SelectionWeights:
        """Protocol adapter computing zero-authority BMA weights."""
        ts = regime.timestamp if regime is not None else datetime.now(UTC)
        decision_date = ts.astimezone(UTC).strftime("%Y-%m-%d")
        inst_to_cands: dict[str, list[str]] = defaultdict(list)
        for sid in strategy_ids:
            inst = self._instrument_map.get(sid, sid)
            inst_to_cands[inst].append(sid)
        instruments = sorted(inst_to_cands)
        decision = self.evaluate(
            decision_date=decision_date,
            instruments=instruments,
            inst_to_cands=inst_to_cands,
            return_history=self._return_history,
        )
        return decision.weights


class ThompsonBanditSelector:
    """Zero-authority regime-conditional Thompson bandit (``M4_BANDIT_THOMPSON``).

    Causal port of ``M4_BANDIT_THOMPSON`` from Gate 3C ``stage2_selection_engine.py``.
    Uses deterministic per-date seeding and empirical Bayes pooling between
    regime-specific and global shrunk Sharpe ratios. Always ``has_authority=False``.
    """

    def __init__(
        self,
        *,
        selector_id: str = "M4_BANDIT_THOMPSON",
        n_draws: int = 50,
        hysteresis: float = 0.15,
        lookback_days: int = 504,
        seed: int = 42,
        return_history: Mapping[str, Mapping[str, float]] | None = None,
        instrument_map: Mapping[str, str] | None = None,
        regime_map: Mapping[str, Mapping[str, str]] | None = None,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._selector_id = selector_id
        self._n_draws = int(n_draws)
        self._hysteresis = float(hysteresis)
        self._lookback_days = int(lookback_days)
        self._seed = int(seed)
        self._return_history = return_history or {}
        self._instrument_map = instrument_map or {}
        self._regime_map = regime_map or {}
        self._metrics = metrics

    @property
    def selector_id(self) -> str:
        """Unique identifier for this challenger selector."""
        return self._selector_id

    def compute_posteriors(
        self,
        *,
        decision_date: str,
        instrument: str,
        candidates: Sequence[str],
        return_history: Mapping[str, Mapping[str, float]],
        regime_map: Mapping[str, Mapping[str, str]],
    ) -> dict[str, tuple[float, float]]:
        """Compute causal ``(mu_sr, se_sr)`` posterior parameters for one instrument."""
        hist_dates = _causal_dates(return_history, decision_date, self._lookback_days)
        reg_dict = regime_map.get(instrument, {})
        cur_reg = reg_dict.get(decision_date, "RANGE_LOWVOL")

        post_params: dict[str, tuple[float, float]] = {"NO_TRADE": (0.0, 0.05)}
        for cand in candidates:
            series = return_history.get(cand)
            if series is None:
                continue
            s_glob: list[float] = []
            s_reg: list[float] = []
            for d in hist_dates:
                val = series.get(d)
                if val is None or not math.isfinite(val):
                    continue
                s_glob.append(val)
                if reg_dict.get(d, "") == cur_reg:
                    s_reg.append(val)

            st_glob = compute_return_stats(s_glob)
            sr_glob = st_glob.sharpe * (st_glob.n / (st_glob.n + 252.0))
            if len(s_reg) >= 60:
                st_reg = compute_return_stats(s_reg)
                w_reg = len(s_reg) / (len(s_reg) + 126.0)
                mu_sr = w_reg * st_reg.sharpe + (1.0 - w_reg) * sr_glob
                se_sr = math.sqrt(252.0 / float(max(30, len(s_reg))))
            else:
                mu_sr = sr_glob
                se_sr = (
                    math.sqrt(252.0 / float(max(60, len(s_glob))))
                    if len(s_glob) >= 20
                    else 1.0
                )
            post_params[cand] = (mu_sr, se_sr)
        return post_params

    def evaluate(
        self,
        *,
        decision_date: str,
        instruments: Sequence[str],
        inst_to_cands: Mapping[str, Sequence[str]],
        return_history: Mapping[str, Mapping[str, float]],
        regime_map: Mapping[str, Mapping[str, str]] | None = None,
        prev_choice: Mapping[str, str] | None = None,
    ) -> ChallengerDecision:
        """Run strictly causal Thompson Sampling allocation for ``decision_date``."""
        date_int = int(decision_date.replace("-", ""))
        rng = random.Random(self._seed + date_int)  # noqa: S311
        regimes = regime_map or {}
        prev = prev_choice or {}

        active_w: dict[str, float] = {}
        exp_sharpe: dict[str, float] = {}
        chosen: dict[str, str] = {}

        for inst in instruments:
            post_params = self.compute_posteriors(
                decision_date=decision_date,
                instrument=inst,
                candidates=inst_to_cands.get(inst, ()),
                return_history=return_history,
                regime_map=regimes,
            )
            win_counts: dict[str, int] = defaultdict(int)
            for _ in range(self._n_draws):
                best_k = "NO_TRADE"
                best_val = -1e9
                for k, (mu_sr, se_sr) in post_params.items():
                    val = rng.gauss(mu_sr, se_sr)
                    if val > best_val:
                        best_val = val
                        best_k = k
                win_counts[best_k] += 1

            top_k = max(win_counts, key=lambda k: (win_counts[k], k))
            inc = prev.get(inst, "NO_TRADE")
            if (
                self._hysteresis > 0.0
                and inc in post_params
                and inc != top_k
                and post_params[top_k][0] < post_params[inc][0] + self._hysteresis
            ):
                top_k = inc
            chosen[inst] = top_k
            if top_k != "NO_TRADE":
                active_w[top_k] = (
                    win_counts[top_k] / float(self._n_draws)
                    if self._n_draws > 1
                    else 1.0
                )
                exp_sharpe[top_k] = post_params[top_k][0]

        tot = sum(active_w.values())
        norm_w = {c: v / tot for c, v in active_w.items()} if tot > 0.0 else {}
        if self._metrics is not None:
            self._metrics.inc("apex.selection.bandit_calls")
        return ChallengerDecision(
            weights=SelectionWeights(
                selector_id=self._selector_id,
                timestamp=_date_to_utc(decision_date),
                weights=MappingProxyType(norm_w),
                has_authority=False,
            ),
            expected_sharpe=MappingProxyType(exp_sharpe),
            chosen_per_instrument=MappingProxyType(chosen),
        )

    def compute_weights(
        self,
        strategy_ids: Sequence[str],
        regime: RegimeState | None = None,
    ) -> SelectionWeights:
        """Protocol adapter computing zero-authority Thompson bandit weights."""
        ts = regime.timestamp if regime is not None else datetime.now(UTC)
        decision_date = ts.astimezone(UTC).strftime("%Y-%m-%d")
        inst_to_cands: dict[str, list[str]] = defaultdict(list)
        for sid in strategy_ids:
            inst = self._instrument_map.get(sid, sid)
            inst_to_cands[inst].append(sid)
        instruments = sorted(inst_to_cands)

        regimes: dict[str, dict[str, str]] = {
            k: dict(v) for k, v in self._regime_map.items()
        }
        if regime is not None:
            regimes.setdefault(regime.symbol, {})[decision_date] = (
                to_research_regime_code(regime.label)
            )

        decision = self.evaluate(
            decision_date=decision_date,
            instruments=instruments,
            inst_to_cands=inst_to_cands,
            return_history=self._return_history,
            regime_map=regimes,
        )
        return decision.weights

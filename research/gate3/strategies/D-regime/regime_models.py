"""Strictly causal regime models for Project APEX Gate 3 Specialist D.

Implements:
- Q07 indicators: Wilder ADX(14), realized-volatility percentile, Kaufman efficiency ratio
- Q01: Diagonal-covariance Gaussian HMM (Baum-Welch EM in-sample; strictly causal forward-algorithm
       filtered state probabilities out-of-sample, O(K^2) per bar)
- Q02: Nystrup et al.-style Statistical Jump Model (coordinate descent + DP in-sample; strictly
       causal online DP filtering out-of-sample, O(K^2) per bar)
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


def _logsumexp_1d(a: np.ndarray) -> float:
    m = float(np.max(a))
    if not math.isfinite(m):
        return -math.inf
    return m + float(np.log(np.sum(np.exp(a - m))))


def compute_wilder_adx(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    period: int = 14,
) -> np.ndarray:
    """Strictly causal Wilder ADX array of length len(close). NaN until 2*period."""
    n = len(close)
    adx = np.full(n, np.nan, dtype=np.float64)
    if n < 2 * period + 1:
        return adx

    up_move = high[1:] - high[:-1]
    down_move = low[:-1] - low[1:]
    plus_dm = np.where((up_move > down_move) & (up_move > 0.0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0.0), down_move, 0.0)
    tr = np.maximum(
        high[1:] - low[1:],
        np.maximum(np.abs(high[1:] - close[:-1]), np.abs(low[1:] - close[:-1])),
    )

    tr_s = float(np.sum(tr[:period]))
    pdm_s = float(np.sum(plus_dm[:period]))
    mdm_s = float(np.sum(minus_dm[:period]))

    dx = np.full(n, np.nan, dtype=np.float64)
    tr_l = tr.tolist()
    pdm_l = plus_dm.tolist()
    mdm_l = minus_dm.tolist()
    for i in range(period, n - 1):
        if i > period:
            tr_s = tr_s - tr_s / period + tr_l[i]
            pdm_s = pdm_s - pdm_s / period + pdm_l[i]
            mdm_s = mdm_s - mdm_s / period + mdm_l[i]
        if tr_s > 1e-12:
            pdi = 100.0 * pdm_s / tr_s
            mdi = 100.0 * mdm_s / tr_s
            denom = pdi + mdi
            dx[i + 1] = 100.0 * abs(pdi - mdi) / denom if denom > 1e-12 else 0.0
        else:
            dx[i + 1] = 0.0

    first_idx = 2 * period
    valid_init = dx[period + 1 : first_idx + 1]
    if np.all(np.isfinite(valid_init)):
        adx_val = float(np.mean(valid_init))
        adx[first_idx] = adx_val
        dx_l = dx.tolist()
        for i in range(first_idx + 1, n):
            v = dx_l[i]
            if math.isfinite(v):
                adx_val = (adx_val * (period - 1) + v) / period
                adx[i] = adx_val
    return adx


def compute_log_returns(close: np.ndarray) -> np.ndarray:
    """Strictly causal log returns; ret[0] = 0.0."""
    n = len(close)
    ret = np.zeros(n, dtype=np.float64)
    if n > 1:
        c0 = np.maximum(close[:-1], 1e-12)
        c1 = np.maximum(close[1:], 1e-12)
        ret[1:] = np.log(c1 / c0)
    return ret


def compute_realized_vol(close: np.ndarray, window: int = 20) -> np.ndarray:
    """Strictly causal rolling std of log returns over trailing window bars."""
    n = len(close)
    rv = np.full(n, np.nan, dtype=np.float64)
    if n <= window:
        return rv
    ret = compute_log_returns(close)
    csum = np.cumsum(ret)
    csum2 = np.cumsum(ret * ret)
    idx = np.arange(window, n)
    s1 = csum[idx] - csum[idx - window]
    s2 = csum2[idx] - csum2[idx - window]
    var = np.maximum(s2 / window - (s1 / window) ** 2, 0.0)
    rv[idx] = np.sqrt(var)
    return rv


def compute_rv_percentile(
    close: np.ndarray,
    rv_window: int = 20,
    pct_window: int = 252,
) -> np.ndarray:
    """Strictly causal trailing percentile rank of realized vol in [0, 1]."""
    rv = compute_realized_vol(close, window=rv_window)
    n = len(close)
    pct = np.full(n, np.nan, dtype=np.float64)
    start = rv_window + min(pct_window, 40)
    if n <= start:
        return pct
    for i in range(start, n):
        lo = max(rv_window, i - pct_window + 1)
        win = rv[lo : i + 1]
        cur = rv[i]
        if math.isfinite(cur):
            pct[i] = float(np.mean(win <= cur))
    return pct


def compute_efficiency_ratio(close: np.ndarray, window: int = 20) -> np.ndarray:
    """Strictly causal Kaufman Efficiency Ratio in [0, 1]."""
    n = len(close)
    er = np.full(n, np.nan, dtype=np.float64)
    if n <= window:
        return er
    abs_diff = np.abs(np.diff(close))
    csum = np.concatenate([[0.0], np.cumsum(abs_diff)])
    idx = np.arange(window, n)
    net = np.abs(close[idx] - close[idx - window])
    path = csum[idx] - csum[idx - window]
    er[idx] = np.where(path > 1e-12, net / path, 0.0)
    return er


def extract_hmm_features(close: np.ndarray, rv_window: int = 10) -> np.ndarray:
    """Extract causal 2D HMM features: [ret_t, log(rv_t + eps)]. Shape (N, 2)."""
    ret = compute_log_returns(close)
    rv = compute_realized_vol(close, window=rv_window)
    log_rv = np.where(np.isfinite(rv), np.log(np.maximum(rv, 1e-8)), np.nan)
    return np.column_stack([ret, log_rv])


def extract_jump_features(
    close: np.ndarray,
    rv_window: int = 10,
    er_window: int = 20,
) -> np.ndarray:
    """Extract causal 4D Jump Model features: [ret_t, |ret_t|, log(rv_t), er_t]. Shape (N, 4)."""
    ret = compute_log_returns(close)
    abs_ret = np.abs(ret)
    rv = compute_realized_vol(close, window=rv_window)
    log_rv = np.where(np.isfinite(rv), np.log(np.maximum(rv, 1e-8)), np.nan)
    er = compute_efficiency_ratio(close, window=er_window)
    return np.column_stack([ret, abs_ret, log_rv, er])


def _forward_backward_fast(
    log_pi: np.ndarray,
    log_trans: np.ndarray,
    log_b: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, float]:
    """Fast pure-Python scalar forward-backward pass for small K (K=2 or K=3)."""
    t_len, k = log_b.shape
    lt = log_trans.tolist()
    lb = log_b.tolist()
    lpi = log_pi.tolist()
    _exp = math.exp
    _log = math.log

    la = [[0.0] * k for _ in range(t_len)]
    for j in range(k):
        la[0][j] = lpi[j] + lb[0][j]

    if k == 2:
        lt00, lt01 = lt[0][0], lt[0][1]
        lt10, lt11 = lt[1][0], lt[1][1]
        for t in range(1, t_len):
            p0, p1 = la[t - 1][0], la[t - 1][1]
            # j = 0
            a, b = p0 + lt00, p1 + lt10
            m = a if a > b else b
            s0 = m + _log(_exp(a - m) + _exp(b - m)) + lb[t][0]
            # j = 1
            a, b = p0 + lt01, p1 + lt11
            m = a if a > b else b
            s1 = m + _log(_exp(a - m) + _exp(b - m)) + lb[t][1]
            la[t][0], la[t][1] = s0, s1

        p0, p1 = la[-1][0], la[-1][1]
        m = p0 if p0 > p1 else p1
        ll = m + _log(_exp(p0 - m) + _exp(p1 - m))

        lbe = [[0.0] * 2 for _ in range(t_len)]
        for t in range(t_len - 2, -1, -1):
            n0 = lb[t + 1][0] + lbe[t + 1][0]
            n1 = lb[t + 1][1] + lbe[t + 1][1]
            # i = 0
            a, b = lt00 + n0, lt01 + n1
            m = a if a > b else b
            lbe[t][0] = m + _log(_exp(a - m) + _exp(b - m))
            # i = 1
            a, b = lt10 + n0, lt11 + n1
            m = a if a > b else b
            lbe[t][1] = m + _log(_exp(a - m) + _exp(b - m))
    else:
        for t in range(1, t_len):
            prev = la[t - 1]
            cur_b = lb[t]
            row = la[t]
            for j in range(k):
                vals = [prev[i] + lt[i][j] for i in range(k)]
                m = max(vals)
                row[j] = m + _log(sum(_exp(v - m) for v in vals)) + cur_b[j]

        last = la[-1]
        m = max(last)
        ll = m + _log(sum(_exp(v - m) for v in last))

        lbe = [[0.0] * k for _ in range(t_len)]
        for t in range(t_len - 2, -1, -1):
            nxt_b = lb[t + 1]
            nxt_be = lbe[t + 1]
            nb = [nxt_b[j] + nxt_be[j] for j in range(k)]
            row = lbe[t]
            for i in range(k):
                lti = lt[i]
                vals = [lti[j] + nb[j] for j in range(k)]
                m = max(vals)
                row[i] = m + _log(sum(_exp(v - m) for v in vals))

    return np.array(la, dtype=np.float64), np.array(lbe, dtype=np.float64), ll


def _jump_dp_fast(loss: np.ndarray, jump_penalty: float) -> np.ndarray:
    """Fast pure-Python scalar DP for Jump Model optimal state sequence."""
    t_len, k = loss.shape
    loss_l = loss.tolist()
    dp_prev = list(loss_l[0])
    backptr = [[0] * k for _ in range(t_len)]

    if k == 2:
        for t in range(1, t_len):
            p0, p1 = dp_prev[0], dp_prev[1]
            l0, l1 = loss_l[t][0], loss_l[t][1]
            # to 0: from 0 (p0) vs from 1 (p1 + pen)
            if p0 <= p1 + jump_penalty:
                c0, b0 = l0 + p0, 0
            else:
                c0, b0 = l0 + p1 + jump_penalty, 1
            # to 1: from 0 (p0 + pen) vs from 1 (p1)
            if p1 <= p0 + jump_penalty:
                c1, b1 = l1 + p1, 1
            else:
                c1, b1 = l1 + p0 + jump_penalty, 0
            m = c0 if c0 < c1 else c1
            dp_prev[0], dp_prev[1] = c0 - m, c1 - m
            backptr[t][0], backptr[t][1] = b0, b1
    else:
        for t in range(1, t_len):
            cur_loss = loss_l[t]
            new_dp = [0.0] * k
            bp_row = backptr[t]
            for j in range(k):
                best_c = math.inf
                best_i = 0
                for i in range(k):
                    c = dp_prev[i] + (0.0 if i == j else jump_penalty)
                    if c < best_c:
                        best_c = c
                        best_i = i
                new_dp[j] = cur_loss[j] + best_c
                bp_row[j] = best_i
            m = min(new_dp)
            dp_prev = [v - m for v in new_dp]

    states = [0] * t_len
    best_last = 0
    best_v = dp_prev[0]
    for j in range(1, k):
        if dp_prev[j] < best_v:
            best_v = dp_prev[j]
            best_last = j
    states[-1] = best_last
    for t in range(t_len - 2, -1, -1):
        states[t] = backptr[t + 1][states[t + 1]]
    return np.array(states, dtype=np.int64)


@dataclass
class CausalGaussianHMM:
    """Diagonal-covariance Gaussian HMM fitted IS, with causal O(K^2) forward filtering OOS."""

    n_states: int
    pi: np.ndarray  # (K,)
    trans: np.ndarray  # (K, K)
    means: np.ndarray  # (K, D)
    vars_: np.ndarray  # (K, D)
    feat_mean: np.ndarray  # (D,)
    feat_std: np.ndarray  # (D,)
    log_pi: np.ndarray
    log_trans: np.ndarray

    @classmethod
    def fit(
        cls,
        raw_features: np.ndarray,
        n_states: int = 2,
        n_iter: int = 25,
        n_restarts: int = 2,
        tol: float = 5e-4,
        var_floor: float = 1e-3,
        seed: int = 42,
    ) -> CausalGaussianHMM:
        """Fit strictly on in-sample raw_features (rows with NaN are dropped)."""
        valid = np.all(np.isfinite(raw_features), axis=1)
        x_raw = raw_features[valid]
        if len(x_raw) < max(30, n_states * 10):
            raise ValueError(
                f"Insufficient valid IS rows ({len(x_raw)}) for {n_states}-state HMM"
            )

        feat_mean = np.mean(x_raw, axis=0)
        feat_std = np.std(x_raw, axis=0)
        feat_std = np.where(feat_std > 1e-10, feat_std, 1.0)
        x = np.clip((x_raw - feat_mean) / feat_std, -6.0, 6.0)

        t_len, d = x.shape
        rng = np.random.default_rng(seed)

        best_ll = -math.inf
        best_params: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None = None

        vol_col = x[:, 1]
        base_vol_centers = np.quantile(vol_col, np.linspace(0.15, 0.85, n_states))

        for restart in range(n_restarts):
            pi = np.full(n_states, 1.0 / n_states, dtype=np.float64)
            trans = np.full(
                (n_states, n_states), 0.05 / max(1, n_states - 1), dtype=np.float64
            )
            np.fill_diagonal(trans, 0.95)
            means = np.zeros((n_states, d), dtype=np.float64)
            means[:, 1] = base_vol_centers
            if restart > 0:
                means += rng.normal(0.0, 0.25, size=(n_states, d))
            vars_ = np.ones((n_states, d), dtype=np.float64)

            prev_ll = -math.inf
            for _ in range(n_iter):
                log_pi = np.log(np.maximum(pi, 1e-12))
                log_trans = np.log(np.maximum(trans, 1e-12))
                log_b = cls._log_emission_batch(x, means, vars_)

                log_alpha, log_beta, ll = _forward_backward_fast(
                    log_pi, log_trans, log_b
                )
                if not math.isfinite(ll):
                    break

                log_gamma = log_alpha + log_beta
                m_g = np.max(log_gamma, axis=1, keepdims=True)
                log_gamma = log_gamma - (
                    m_g + np.log(np.sum(np.exp(log_gamma - m_g), axis=1, keepdims=True))
                )
                gamma = np.exp(log_gamma)

                log_xi_all = (
                    log_alpha[:-1, :, None]
                    + log_trans[None, :, :]
                    + (log_b[1:] + log_beta[1:])[:, None, :]
                    - ll
                )
                xi_sum = np.sum(np.exp(np.clip(log_xi_all, -50.0, 0.0)), axis=0)

                pi = np.maximum(gamma[0], 1e-6)
                pi /= np.sum(pi)

                trans = xi_sum + 1e-3
                trans /= np.sum(trans, axis=1, keepdims=True)

                g_sum = np.sum(gamma, axis=0) + 1e-6
                means = (gamma.T @ x) / g_sum[:, None]
                diff = x[:, None, :] - means[None, :, :]
                vars_ = (
                    np.sum(gamma[:, :, None] * (diff * diff), axis=0) / g_sum[:, None]
                )
                vars_ = np.maximum(vars_, var_floor)

                if abs(ll - prev_ll) < tol:
                    prev_ll = ll
                    break
                prev_ll = ll

            if prev_ll > best_ll:
                best_ll = prev_ll
                best_params = (pi.copy(), trans.copy(), means.copy(), vars_.copy())

        assert best_params is not None
        pi, trans, means, vars_ = best_params

        order = np.argsort(means[:, 1])
        pi = pi[order]
        trans = trans[np.ix_(order, order)]
        means = means[order]
        vars_ = vars_[order]

        return cls(
            n_states=n_states,
            pi=pi,
            trans=trans,
            means=means,
            vars_=vars_,
            feat_mean=feat_mean,
            feat_std=feat_std,
            log_pi=np.log(np.maximum(pi, 1e-12)),
            log_trans=np.log(np.maximum(trans, 1e-12)),
        )

    @staticmethod
    def _log_emission_batch(
        x: np.ndarray, means: np.ndarray, vars_: np.ndarray
    ) -> np.ndarray:
        d = x.shape[1]
        log_det = np.sum(np.log(vars_), axis=1)
        diff = x[:, None, :] - means[None, :, :]
        quad = np.sum((diff * diff) / vars_[None, :, :], axis=2)
        return -0.5 * (d * math.log(2.0 * math.pi) + log_det[None, :] + quad)

    def _log_emission_single(self, x_std: np.ndarray) -> np.ndarray:
        d = len(x_std)
        diff = x_std[None, :] - self.means
        quad = np.sum((diff * diff) / self.vars_, axis=1)
        log_det = np.sum(np.log(self.vars_), axis=1)
        return -0.5 * (d * math.log(2.0 * math.pi) + log_det + quad)

    def step_filter(
        self,
        raw_x_t: np.ndarray,
        prev_log_prob: np.ndarray | None,
    ) -> np.ndarray:
        """Strictly causal single-step forward filter: P(S_t | y_{1:t}) in log-space."""
        if not np.all(np.isfinite(raw_x_t)):
            return self.log_pi.copy() if prev_log_prob is None else prev_log_prob
        x_std = np.clip((raw_x_t - self.feat_mean) / self.feat_std, -6.0, 6.0)
        log_b = self._log_emission_single(x_std)
        if prev_log_prob is None:
            log_p = self.log_pi + log_b
        else:
            scores = prev_log_prob[:, None] + self.log_trans
            m = np.max(scores, axis=0)
            log_pred = m + np.log(np.sum(np.exp(scores - m), axis=0))
            log_p = log_pred + log_b
        return log_p - _logsumexp_1d(log_p)


@dataclass
class CausalJumpModel:
    """Nystrup et al.-style Statistical Jump Model fitted IS, with causal O(K^2) online DP OOS."""

    n_states: int
    jump_penalty: float
    centroids: np.ndarray  # (K, D)
    feat_mean: np.ndarray  # (D,)
    feat_std: np.ndarray  # (D,)

    @classmethod
    def fit(
        cls,
        raw_features: np.ndarray,
        n_states: int = 2,
        jump_penalty: float = 15.0,
        n_iter: int = 25,
        seed: int = 42,
    ) -> CausalJumpModel:
        """Fit strictly on in-sample raw_features via coordinate descent + DP."""
        valid = np.all(np.isfinite(raw_features), axis=1)
        x_raw = raw_features[valid]
        if len(x_raw) < max(30, n_states * 10):
            raise ValueError(
                f"Insufficient valid IS rows ({len(x_raw)}) for {n_states}-state JumpModel"
            )

        feat_mean = np.mean(x_raw, axis=0)
        feat_std = np.std(x_raw, axis=0)
        feat_std = np.where(feat_std > 1e-10, feat_std, 1.0)
        x = np.clip((x_raw - feat_mean) / feat_std, -6.0, 6.0)

        t_len, d = x.shape
        vol_col = x[:, 2]
        edges = np.quantile(vol_col, np.linspace(0.0, 1.0, n_states + 1))
        centroids = np.zeros((n_states, d), dtype=np.float64)
        for k in range(n_states):
            mask = (vol_col >= edges[k]) & (vol_col <= edges[k + 1])
            if np.any(mask):
                centroids[k] = np.mean(x[mask], axis=0)
            else:
                centroids[k, 2] = 0.5 * (edges[k] + edges[k + 1])

        prev_states = np.full(t_len, -1, dtype=np.int64)
        for _ in range(n_iter):
            diff = x[:, None, :] - centroids[None, :, :]
            loss = np.sum(diff * diff, axis=2)
            states = _jump_dp_fast(loss, jump_penalty)
            if np.array_equal(states, prev_states):
                break
            prev_states = states
            for k in range(n_states):
                mask = states == k
                if np.any(mask):
                    centroids[k] = np.mean(x[mask], axis=0)

        order = np.argsort(centroids[:, 2])
        centroids = centroids[order]

        return cls(
            n_states=n_states,
            jump_penalty=jump_penalty,
            centroids=centroids,
            feat_mean=feat_mean,
            feat_std=feat_std,
        )

    def step_online(
        self,
        raw_x_t: np.ndarray,
        prev_costs: np.ndarray | None,
    ) -> tuple[int, np.ndarray]:
        """Strictly causal online DP assignment."""
        if not np.all(np.isfinite(raw_x_t)):
            costs = (
                np.zeros(self.n_states, dtype=np.float64)
                if prev_costs is None
                else prev_costs
            )
            return int(np.argmin(costs)), costs

        x_std = np.clip((raw_x_t - self.feat_mean) / self.feat_std, -6.0, 6.0)
        diff = x_std[None, :] - self.centroids
        loss = np.sum(diff * diff, axis=1)

        if prev_costs is None:
            new_costs = loss.copy()
        else:
            new_costs = np.empty(self.n_states, dtype=np.float64)
            for k in range(self.n_states):
                best = math.inf
                for j in range(self.n_states):
                    c = float(prev_costs[j]) + (0.0 if j == k else self.jump_penalty)
                    if c < best:
                        best = c
                new_costs[k] = float(loss[k]) + best

        new_costs = new_costs - float(np.min(new_costs))
        return int(np.argmin(new_costs)), new_costs

"""WP-08: CSCV probability of backtest overfitting and purged/embargoed cross-validation."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from apexbt.validation import (
    cscv_pbo,
    purged_kfold_splits,
    purged_walk_forward_splits,
)

G3C = Path(__file__).resolve().parents[3] / "gate3c" / "selection" / "results"


# ---------------------------------------------------------------------------------------------
# CSCV PBO
# ---------------------------------------------------------------------------------------------
def test_pbo_known_answer_two_configs_four_blocks() -> None:
    # 4 blocks of 2 rows. Config A is best in blocks 0,1 and worst in 2,3; B the opposite.
    a = np.array([0.02, 0.01, 0.03, 0.02, -0.01, -0.02, -0.02, -0.01])
    b = -a
    mat = np.column_stack([a, b])
    res = cscv_pbo(mat, n_blocks=4)
    assert res.n_splits == math.comb(4, 2) == 6
    # Splits and the in-sample winner:
    # (0,1): A wins IS, A loses OOS (blocks 2,3) -> overfit
    # (2,3): B wins IS, B loses OOS -> overfit
    # (0,2),(0,3),(1,2),(1,3): IS and OOS each contain one good and one bad block for each
    #   config; A and B are mirror images, so the IS winner is exactly the OOS loser -> overfit
    # With N=2 the OOS rank of the loser is 1, omega = 1/3, logit = ln(1/2) < 0.
    assert res.pbo == pytest.approx(1.0)
    assert all(x == pytest.approx(math.log(0.5)) for x in res.logits)


def test_pbo_persistent_skill_is_low() -> None:
    rng = np.random.default_rng(7)
    t = 1200
    noise = rng.normal(0.0, 0.01, size=(t, 10))
    noise[:, 0] += 0.004  # one config has a genuine, stable edge
    res = cscv_pbo(noise, n_blocks=10)
    assert res.n_splits == math.comb(10, 5)
    assert res.pbo < 0.05
    assert res.median_logit > 0.0


def test_pbo_pure_noise_is_near_half() -> None:
    rng = np.random.default_rng(11)
    mats = [rng.normal(0.0, 0.01, size=(1600, 20)) for _ in range(5)]
    pbos = [cscv_pbo(m, n_blocks=8).pbo for m in mats]
    assert 0.3 < float(np.mean(pbos)) < 0.7


def test_pbo_is_invariant_to_annualisation_and_validates_inputs() -> None:
    rng = np.random.default_rng(3)
    m = rng.normal(0.0, 0.01, size=(240, 5))
    base = cscv_pbo(m, n_blocks=6)
    scaled = cscv_pbo(
        m, n_blocks=6, metric=lambda x: np.mean(x, axis=0) / np.std(x, axis=0, ddof=1) * 16.0
    )
    assert scaled.pbo == base.pbo
    with pytest.raises(ValueError):
        cscv_pbo(m, n_blocks=5)
    with pytest.raises(ValueError):
        cscv_pbo(m[:, :1], n_blocks=6)
    with pytest.raises(ValueError):
        cscv_pbo(m[:6], n_blocks=6)


def test_pbo_reproduces_gate3c() -> None:
    path = G3C / "pbo_input_matrices.json"
    if not path.exists():
        pytest.skip("Gate 3C PBO input matrices not present")
    mats = json.loads(path.read_text())
    ref = json.loads((G3C / "pbo_cscv.json").read_text())
    for key in ("cent_breaker_on", "cent_all_configs", "standard_breaker_on"):
        res = cscv_pbo(np.asarray(mats[key]["matrix"]), n_blocks=12)
        assert res.n_splits == ref[key]["n_splits"] == 924
        assert res.n_configs == ref[key]["n_configs"]
        assert round(res.pbo, 4) == ref[key]["pbo"], key
    assert round(cscv_pbo(np.asarray(mats["cent_breaker_on"]["matrix"])).pbo, 4) == 0.7284


# ---------------------------------------------------------------------------------------------
# Purged / embargoed CV
# ---------------------------------------------------------------------------------------------
def test_purged_kfold_known_answer() -> None:
    # 20 samples, 4 folds of 5, label horizon 2, embargo 10% = 2 samples.
    splits = purged_kfold_splits(20, n_splits=4, label_horizon=2, embargo_pct=0.10)
    assert [s.test_idx.tolist() for s in splits] == [
        [0, 1, 2, 3, 4],
        [5, 6, 7, 8, 9],
        [10, 11, 12, 13, 14],
        [15, 16, 17, 18, 19],
    ]
    # Fold 0 (test 0..4): purge none before; embargo removes 5, 6.
    assert splits[0].train_idx.tolist() == list(range(7, 20))
    # Fold 1 (test 5..9): labels of 3, 4 end at 5, 6 -> overlap -> purged; embargo 10, 11.
    assert splits[1].train_idx.tolist() == [0, 1, 2, *range(12, 20)]
    # Fold 3 (test 15..19): labels of 13, 14 reach 15, 16 -> purged; nothing after.
    assert splits[3].train_idx.tolist() == list(range(13))


def test_purged_kfold_without_purge_or_embargo_is_plain_kfold() -> None:
    splits = purged_kfold_splits(12, n_splits=3)
    for s in splits:
        assert sorted(s.train_idx.tolist() + s.test_idx.tolist()) == list(range(12))


def test_purged_kfold_custom_label_end() -> None:
    # Sample 0 has a label that runs to sample 9.
    ends = np.arange(10)
    ends[0] = 9
    splits = purged_kfold_splits(10, n_splits=2, label_end=ends)
    # Second fold test 5..9: sample 0's label overlaps it -> purged.
    assert 0 not in splits[1].train_idx.tolist()
    assert splits[1].train_idx.tolist() == [1, 2, 3, 4]


def test_no_training_label_overlaps_test_fold() -> None:
    n, horizon = 100, 7
    ends = np.minimum(np.arange(n) + horizon, n - 1)
    for s in purged_kfold_splits(n, 5, label_horizon=horizon, embargo_pct=0.02):
        t0, t1 = int(s.test_idx[0]), int(s.test_idx[-1])
        for i in s.train_idx:
            assert ends[i] < t0 or i > t1
            assert not (t1 < i <= t1 + 2)
    for s in purged_walk_forward_splits(n, 4, label_horizon=horizon):
        t0 = int(s.test_idx[0])
        assert np.all(s.train_idx < t0)
        assert np.all(ends[s.train_idx] < t0)


def test_purged_walk_forward_known_answer() -> None:
    # 30 samples, 2 test folds after the first third: tests 10..19 and 20..29.
    splits = purged_walk_forward_splits(30, n_splits=2, label_horizon=3)
    assert [s.test_idx.tolist() for s in splits] == [list(range(10, 20)), list(range(20, 30))]
    # Labels of 7, 8, 9 end at 10, 11, 12 -> purged.
    assert splits[0].train_idx.tolist() == list(range(7))
    assert splits[1].train_idx.tolist() == list(range(17))
    rolling = purged_walk_forward_splits(
        30, n_splits=2, label_horizon=3, anchored=False, train_size=8, embargo_pct=0.0
    )
    assert rolling[1].train_idx.tolist() == list(range(12, 17))
    emb = purged_walk_forward_splits(30, n_splits=2, label_horizon=0, embargo_pct=0.1)
    # embargo 3 samples: training stops before 20 - 3 = 17 for the second fold.
    assert emb[1].train_idx.tolist() == list(range(17))


def test_cv_input_validation() -> None:
    with pytest.raises(ValueError):
        purged_kfold_splits(10, n_splits=1)
    with pytest.raises(ValueError):
        purged_kfold_splits(10, n_splits=3, embargo_pct=1.0)
    with pytest.raises(ValueError):
        purged_walk_forward_splits(10, n_splits=2, anchored=False)
    with pytest.raises(ValueError):
        purged_kfold_splits(5, n_splits=2, label_end=np.array([0, 0, 2, 3, 4]))

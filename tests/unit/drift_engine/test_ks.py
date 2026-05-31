from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.drift_engine.ks import compute_ks


def test_ks_identical_distributions_high_pvalue() -> None:
    rng = np.random.default_rng(0)
    data = pd.Series(rng.normal(0, 1, 1000))
    stat, p = compute_ks(data, data.copy())
    assert stat < 0.05
    assert p > 0.05


def test_ks_different_distributions_low_pvalue() -> None:
    rng = np.random.default_rng(1)
    baseline = pd.Series(rng.normal(0, 1, 1000))
    current = pd.Series(rng.normal(5, 1, 1000))  # shifted mean
    stat, p = compute_ks(baseline, current)
    assert stat > 0.5
    assert p < 0.001


def test_ks_samples_large_baseline() -> None:
    rng = np.random.default_rng(2)
    baseline = pd.Series(rng.normal(0, 1, 100_000))  # over limit
    current = pd.Series(rng.normal(0, 1, 1000))
    stat, p = compute_ks(baseline, current)
    assert 0.0 <= stat <= 1.0
    assert 0.0 <= p <= 1.0


def test_ks_empty_baseline_raises() -> None:
    with pytest.raises(ValueError, match="baseline"):
        compute_ks(pd.Series([], dtype=float), pd.Series([1.0, 2.0]))


def test_ks_empty_current_raises() -> None:
    baseline = pd.Series(np.random.default_rng(3).normal(0, 1, 100))
    with pytest.raises(ValueError, match="current"):
        compute_ks(baseline, pd.Series([], dtype=float))


def test_ks_all_nan_baseline_raises() -> None:
    with pytest.raises(ValueError):
        compute_ks(pd.Series([None, None], dtype=float), pd.Series([1.0, 2.0]))


def test_ks_handles_nan_in_current() -> None:
    rng = np.random.default_rng(4)
    baseline = pd.Series(rng.normal(0, 1, 500))
    current = pd.Series([np.nan, np.nan, *rng.normal(0, 1, 498)])
    stat, _p = compute_ks(baseline, current)
    assert 0.0 <= stat <= 1.0

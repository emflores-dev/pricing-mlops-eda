from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.drift_engine.psi import compute_bin_edges, compute_psi

# ── compute_bin_edges ────────────────────────────────────────────────────────


def test_compute_bin_edges_returns_correct_length() -> None:
    values = pd.Series(np.random.default_rng(0).uniform(1, 100, 1000))
    edges = compute_bin_edges(values, n_bins=10)
    assert len(edges) >= 2
    assert len(edges) <= 11  # may be fewer after dedup


def test_compute_bin_edges_monotonic() -> None:
    values = pd.Series(np.random.default_rng(1).uniform(0, 1000, 5000))
    edges = compute_bin_edges(values, n_bins=10)
    assert all(edges[i] <= edges[i + 1] for i in range(len(edges) - 1))


def test_compute_bin_edges_log_scale() -> None:
    # Price-like data spanning orders of magnitude
    values = pd.Series([0.1, 1, 10, 100, 1000, 10000, 100000])
    edges = compute_bin_edges(values, n_bins=5, log_scale=True)
    assert edges[0] >= 0
    assert edges[-1] <= 100001  # roughly the max


def test_compute_bin_edges_empty_raises() -> None:
    with pytest.raises(ValueError, match="empty"):
        compute_bin_edges(pd.Series([], dtype=float), n_bins=10)


def test_compute_bin_edges_all_null_raises() -> None:
    with pytest.raises(ValueError):
        compute_bin_edges(pd.Series([None, None, None], dtype=float), n_bins=10)


def test_compute_bin_edges_ignores_nulls() -> None:
    values = pd.Series([1.0, 2.0, None, 3.0, 4.0, None])
    edges = compute_bin_edges(values, n_bins=3)
    assert len(edges) >= 2


# ── compute_psi ──────────────────────────────────────────────────────────────


def _make_uniform(n: int, seed: int = 0) -> pd.Series:
    return pd.Series(np.random.default_rng(seed).uniform(1, 100, n))


def test_psi_identical_distributions_is_near_zero() -> None:
    baseline = _make_uniform(5000, seed=1)
    edges = compute_bin_edges(baseline, n_bins=10)
    psi = compute_psi(baseline, baseline.copy(), bin_edges=edges)
    assert psi < 0.01, f"PSI of identical distributions should be ~0, got {psi}"


def test_psi_shifted_distribution_exceeds_yellow_threshold() -> None:
    rng = np.random.default_rng(42)
    baseline = pd.Series(rng.uniform(1, 100, 5000))
    # Shift current distribution significantly
    current = pd.Series(rng.uniform(50, 150, 5000))
    edges = compute_bin_edges(baseline, n_bins=10)
    psi = compute_psi(baseline, current, bin_edges=edges)
    assert psi >= 0.10, f"Shifted distribution should exceed 0.10, got {psi}"


def test_psi_heavily_shifted_exceeds_red_threshold() -> None:
    rng = np.random.default_rng(7)
    baseline = pd.Series(rng.uniform(1, 10, 5000))
    current = pd.Series(rng.uniform(100, 1000, 5000))
    edges = compute_bin_edges(baseline, n_bins=10)
    psi = compute_psi(baseline, current, bin_edges=edges)
    assert psi >= 0.25, f"Heavily shifted distribution should be RED (>=0.25), got {psi}"


def test_psi_log_scale() -> None:
    # Log-scale data: prices spanning many orders of magnitude
    rng = np.random.default_rng(3)
    baseline = pd.Series(np.exp(rng.uniform(0, 10, 5000)))
    current = pd.Series(np.exp(rng.uniform(0, 10, 5000)))
    edges = compute_bin_edges(baseline, n_bins=10, log_scale=True)
    psi = compute_psi(baseline, current, bin_edges=edges, log_scale=True)
    assert psi < 0.05  # same distribution, should be near zero


def test_psi_empty_baseline_raises() -> None:
    edges = np.array([0.0, 1.0, 2.0])
    with pytest.raises(ValueError, match="baseline"):
        compute_psi(pd.Series([], dtype=float), pd.Series([1.0, 2.0]), bin_edges=edges)


def test_psi_empty_current_raises() -> None:
    baseline = _make_uniform(100)
    edges = compute_bin_edges(baseline, n_bins=5)
    with pytest.raises(ValueError, match="current"):
        compute_psi(baseline, pd.Series([], dtype=float), bin_edges=edges)


def test_psi_handles_nan_in_series() -> None:
    rng = np.random.default_rng(5)
    baseline = pd.Series(rng.uniform(1, 100, 1000))
    current_with_nan = pd.Series(rng.uniform(1, 100, 1000))
    current_with_nan.iloc[::10] = np.nan  # 10% NaN
    edges = compute_bin_edges(baseline, n_bins=10)
    psi = compute_psi(baseline, current_with_nan, bin_edges=edges)
    assert psi >= 0.0  # should complete without error

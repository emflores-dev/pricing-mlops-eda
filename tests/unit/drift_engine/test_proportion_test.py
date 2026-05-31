from __future__ import annotations

import pytest

from src.drift_engine.proportion_test import compute_proportion_z


def test_same_rate_returns_zero() -> None:
    z = compute_proportion_z(
        baseline_rate=0.0031,
        baseline_n=8000,
        current_rate=0.0031,
        current_n=8000,
    )
    assert abs(z) < 1e-6


def test_higher_current_rate_returns_positive_z() -> None:
    z = compute_proportion_z(
        baseline_rate=0.0031,
        baseline_n=8000,
        current_rate=0.05,
        current_n=8000,
    )
    assert z > 0


def test_lower_current_rate_returns_negative_z() -> None:
    z = compute_proportion_z(
        baseline_rate=0.05,
        baseline_n=8000,
        current_rate=0.001,
        current_n=8000,
    )
    assert z < 0


def test_large_shift_exceeds_red_threshold() -> None:
    # Baseline ~0.31%, current ~5% — should be very high z
    z = compute_proportion_z(
        baseline_rate=0.0031,
        baseline_n=8314,
        current_rate=0.05,
        current_n=8314,
    )
    assert abs(z) > 3.5, f"Expected RED level z, got {z}"


def test_small_shift_within_yellow_threshold() -> None:
    # Tiny shift — should be below yellow threshold
    z = compute_proportion_z(
        baseline_rate=0.0031,
        baseline_n=8314,
        current_rate=0.0035,
        current_n=8314,
    )
    assert abs(z) < 2.0, f"Expected GREEN level z, got {z}"


def test_zero_baseline_n_raises() -> None:
    with pytest.raises(ValueError, match="baseline_n"):
        compute_proportion_z(0.01, 0, 0.01, 100)


def test_zero_current_n_raises() -> None:
    with pytest.raises(ValueError, match="current_n"):
        compute_proportion_z(0.01, 100, 0.01, 0)


def test_invalid_baseline_rate_raises() -> None:
    with pytest.raises(ValueError, match="baseline_rate"):
        compute_proportion_z(-0.1, 100, 0.01, 100)


def test_invalid_current_rate_raises() -> None:
    with pytest.raises(ValueError, match="current_rate"):
        compute_proportion_z(0.01, 100, 1.5, 100)


def test_both_zero_rate_returns_zero() -> None:
    z = compute_proportion_z(0.0, 1000, 0.0, 1000)
    assert z == 0.0

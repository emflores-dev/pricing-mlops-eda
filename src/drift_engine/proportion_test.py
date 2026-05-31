"""Two-proportion z-test for the P20_Was_Adjusted rate.

The baseline rate (~0.31%) is encoded in the baseline file, not hardcoded here.
A rising rate signals margin compression — the leading indicator we care about most.

Thresholds:
  Yellow: |z| > 2.0
  Red:    |z| > 3.5
"""

from __future__ import annotations

import math


def compute_proportion_z(
    baseline_rate: float,
    baseline_n: int,
    current_rate: float,
    current_n: int,
) -> float:
    """Compute the two-proportion z-statistic.

    Uses the pooled proportion under H0 (rates are equal).

    Args:
        baseline_rate: Proportion of True rows in the baseline.
        baseline_n: Number of rows in the baseline.
        current_rate: Proportion of True rows in the current period.
        current_n: Number of rows in the current period.

    Returns:
        z-statistic. Positive means current > baseline (rising rate = margin risk).

    Raises:
        ValueError: If n values are zero or rates are outside [0, 1].
    """
    if baseline_n <= 0:
        raise ValueError("baseline_n must be positive")
    if current_n <= 0:
        raise ValueError("current_n must be positive")
    if not (0.0 <= baseline_rate <= 1.0):
        raise ValueError(f"baseline_rate must be in [0, 1], got {baseline_rate}")
    if not (0.0 <= current_rate <= 1.0):
        raise ValueError(f"current_rate must be in [0, 1], got {current_rate}")

    pooled = (baseline_rate * baseline_n + current_rate * current_n) / (baseline_n + current_n)

    variance = pooled * (1 - pooled) * (1 / baseline_n + 1 / current_n)
    if variance <= 0:
        # Both rates are 0 or 1 — no variation, no drift
        return 0.0

    z = (current_rate - baseline_rate) / math.sqrt(variance)
    return z

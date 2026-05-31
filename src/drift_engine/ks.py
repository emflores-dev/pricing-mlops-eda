"""Kolmogorov-Smirnov two-sample test for drift detection.

Use KS for symmetric features where mode shifts matter
(elasticity_mean, elasticity_sd). Use PSI for everything else.

Baseline sampling: max 50,000 rows to control memory in Functions.
"""

from __future__ import annotations

import pandas as pd
from scipy.stats import ks_2samp

_MAX_BASELINE_ROWS = 50_000


def compute_ks(
    baseline: pd.Series,
    current: pd.Series,
    baseline_sample_seed: int = 42,
) -> tuple[float, float]:
    """Run a two-sample KS test between baseline and current.

    Args:
        baseline: Baseline distribution values. Sampled to 50k rows if larger.
        current: Current period values. All rows used.
        baseline_sample_seed: RNG seed for reproducible sampling.

    Returns:
        (statistic, p_value) from scipy.stats.ks_2samp.
        Higher statistic = more drift. Lower p_value = more drift.
    """
    if len(baseline) == 0:
        raise ValueError("baseline series is empty")
    if len(current) == 0:
        raise ValueError("current series is empty")

    b = baseline.dropna()
    c = current.dropna()

    if len(b) == 0:
        raise ValueError("baseline has no non-null values")
    if len(c) == 0:
        raise ValueError("current has no non-null values")

    if len(b) > _MAX_BASELINE_ROWS:
        b = b.sample(n=_MAX_BASELINE_ROWS, random_state=baseline_sample_seed)

    statistic, p_value = ks_2samp(b.values, c.values)
    return float(statistic), float(p_value)

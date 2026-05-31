"""Population Stability Index (PSI) computation.

Design invariants (from CLAUDE.md §5):
- Bin edges are frozen in the baseline — never recomputed at runtime.
- Log-scale bins for prices, costs, and quantities.
- Empty bins get a smoothing constant to avoid log(0).
- Per-feature thresholds from thresholds.yml.

Use this metric for all features except elasticity_mean / elasticity_sd
(which are symmetric and mode-shift sensitive — use KS for those).
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def compute_bin_edges(
    baseline_values: pd.Series,
    n_bins: int = 10,
    log_scale: bool = False,
) -> np.ndarray:
    """Compute quantile-based bin edges from baseline values.

    These edges must be persisted with the baseline and reused at runtime.
    Never recompute bin edges from current-period data.

    Args:
        baseline_values: Series of non-null values from the baseline period.
        n_bins: Number of bins (default 10).
        log_scale: If True, compute edges in log1p space then invert back.

    Returns:
        Array of n_bins+1 monotonically increasing edge values.
    """
    if len(baseline_values) == 0:
        raise ValueError("baseline_values is empty — cannot compute bin edges")

    values = baseline_values.dropna()
    if len(values) == 0:
        raise ValueError("baseline_values has no non-null entries")

    if log_scale:
        values = np.log1p(values)

    quantiles = np.linspace(0, 100, n_bins + 1)
    edges = np.percentile(values, quantiles)

    # Deduplicate edges (can happen with heavy ties)
    edges = np.unique(edges)
    if len(edges) < 2:
        raise ValueError(
            f"Deduplication produced fewer than 2 unique bin edges. "
            f"Data may have insufficient variance (n_unique={values.nunique()})."
        )

    if log_scale:
        edges = np.expm1(edges)

    return np.asarray(edges)


def _bin_proportions(
    values: pd.Series,
    edges: np.ndarray,
    log_scale: bool,
    smoothing: float,
) -> np.ndarray:
    """Bin values using frozen edges and return smoothed proportions.

    Values outside the frozen edge range are clipped into the outermost bins so
    that a distribution which has shifted entirely beyond the baseline range
    still registers as drift (large PSI) rather than raising.
    """
    if log_scale:
        v = np.log1p(values.dropna())
        e = np.log1p(edges)
    else:
        v = values.dropna()
        e = edges

    if len(v) == 0:
        raise ValueError("All values are NaN — cannot compute PSI.")

    # Clip out-of-range values onto the boundary edges so np.histogram counts
    # them in the first/last bin instead of dropping them.
    v = np.clip(v, e[0], e[-1])

    counts, _ = np.histogram(v, bins=e)
    n = counts.sum()
    if n == 0:
        raise ValueError("No values fell within the bin range — cannot compute PSI.")

    proportions = counts / n
    # Smoothing: avoid log(0) for empty bins
    proportions = np.where(proportions == 0, smoothing, proportions)
    # Re-normalise so proportions still sum to ~1
    proportions = proportions / proportions.sum()
    return np.asarray(proportions)


def compute_psi(
    baseline: pd.Series,
    current: pd.Series,
    bin_edges: np.ndarray,
    log_scale: bool = False,
    smoothing: float = 0.0001,
) -> float:
    """Compute PSI between baseline and current distributions.

    PSI = sum((current_i - baseline_i) * ln(current_i / baseline_i))

    Args:
        baseline: Baseline period values (used to compute reference proportions).
        current: Current period values.
        bin_edges: Frozen edges computed from baseline via compute_bin_edges().
                   Must NOT be recomputed from current-period data.
        log_scale: Work in log1p space (required for prices, quantities, costs).
        smoothing: Additive constant applied to zero-proportion bins.

    Returns:
        PSI value. 0 = identical distributions.
        ~0.10 = minor drift (Yellow threshold).
        ~0.25 = significant drift (Red threshold).
    """
    if len(baseline) == 0:
        raise ValueError("baseline series is empty")
    if len(current) == 0:
        raise ValueError("current series is empty")
    if len(bin_edges) < 2:
        raise ValueError("bin_edges must have at least 2 elements")

    baseline_props = _bin_proportions(baseline, bin_edges, log_scale, smoothing)
    current_props = _bin_proportions(current, bin_edges, log_scale, smoothing)

    psi = float(np.sum((current_props - baseline_props) * np.log(current_props / baseline_props)))
    return psi

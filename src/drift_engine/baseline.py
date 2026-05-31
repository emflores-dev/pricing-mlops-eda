"""Baseline management for the drift engine.

Baselines are immutable once assigned a baseline_id. Re-generation produces
a new baseline_id — never modify an existing baseline file.

A baseline stores:
- Pre-computed bin edges per feature (frozen for PSI comparisons)
- Per-segment revenue weights (for traffic-light aggregation)
- Baseline proportion rate for P20_Was_Adjusted
- Metadata: baseline_id, schema version, row count, created_at
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pandas as pd
import yaml

from src.common.logging import get_logger
from src.drift_engine.psi import compute_bin_edges

logger = get_logger(__name__)

_THRESHOLDS_PATH = Path(__file__).parent / "config" / "thresholds.yml"

# Features that require log-scale bins (prices, costs, quantities)
_LOG_SCALE_FEATURES = frozenset(
    [
        "rslpriceusd",
        "quantity",
        "current_cost_orders",
        "current_cost_orders_added",
        "current_cost_master",
    ]
)


def _load_thresholds() -> dict[str, Any]:
    with _THRESHOLDS_PATH.open() as f:
        return cast("dict[str, Any]", yaml.safe_load(f))


def generate_baseline(
    df: pd.DataFrame,
    schema_version: str,
    n_bins: int = 10,
) -> dict[str, Any]:
    """Generate a new baseline from a reference DataFrame.

    Args:
        df: Reference DataFrame (typically the full input dataset).
        schema_version: Identifier for the input schema version.
        n_bins: Number of PSI bins per feature.

    Returns:
        Baseline dict. Persist this to ADLS as baselines/{baseline_id}/baseline.json.
        Once persisted, it is immutable.
    """
    thresholds = _load_thresholds()
    features_config: dict[str, Any] = thresholds.get("features", {})

    bin_edges: dict[str, list[float]] = {}
    for feature, cfg in features_config.items():
        if cfg.get("method") == "psi" and feature in df.columns:
            series = df[feature].dropna()
            # Numeric PSI bin edges require numeric data. Categorical features
            # (e.g. distysegment) cannot be percentile-binned here and are
            # skipped — they would need a categorical-proportion drift method.
            if not pd.api.types.is_numeric_dtype(series):
                logger.warning("skipping non-numeric feature for PSI bin edges", feature=feature)
                continue
            if len(series) < 2:
                continue
            log_scale = cfg.get("log_scale", False) or (feature in _LOG_SCALE_FEATURES)
            edges = compute_bin_edges(series, n_bins=n_bins, log_scale=log_scale)
            bin_edges[feature] = edges.tolist()

    # Proportion baseline for P20_Was_Adjusted
    proportion_rate: float | None = None
    proportion_n: int | None = None
    if "P20_Was_Adjusted" in df.columns:
        col = df["P20_Was_Adjusted"]
        proportion_n = int(col.notna().sum())
        proportion_rate = float(col.sum()) / proportion_n if proportion_n > 0 else 0.0

    baseline_id = str(uuid.uuid4())
    return {
        "baseline_id": baseline_id,
        "schema_version": schema_version,
        "created_at": datetime.now(UTC).isoformat(),
        "row_count": len(df),
        "bin_edges": bin_edges,
        "proportion_rate": proportion_rate,
        "proportion_n": proportion_n,
    }


def save_baseline(baseline: dict[str, Any], output_dir: Path) -> Path:
    """Write a baseline dict to output_dir/{baseline_id}/baseline.json.

    The directory is named by baseline_id to enforce immutability —
    regenerating always produces a fresh directory.
    """
    baseline_id: str = baseline["baseline_id"]
    target_dir = output_dir / baseline_id
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / "baseline.json"
    with target_path.open("w") as f:
        json.dump(baseline, f, indent=2)
    return target_path


def load_baseline(baseline_id: str, baselines_dir: Path) -> dict[str, Any]:
    """Load a baseline from disk by baseline_id. Raises if not found."""
    path = baselines_dir / baseline_id / "baseline.json"
    if not path.exists():
        raise FileNotFoundError(f"Baseline not found: {path}")
    with path.open() as f:
        return cast("dict[str, Any]", json.load(f))

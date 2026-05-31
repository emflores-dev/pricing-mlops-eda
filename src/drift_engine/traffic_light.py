"""Traffic-light aggregation for the drift engine.

Produces a GREEN / YELLOW / RED decision from per-feature drift metrics.

Key invariants (CLAUDE.md §5):
- Revenue-weighted by distysegment x vpareadescription.
- Final decision is the weighted MAX across segments, not unweighted average.
- All inputs stored in drift_results so auditors can reconstruct "why RED?"
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, cast

import yaml

TrafficLight = Literal["GREEN", "YELLOW", "RED"]

_THRESHOLDS_PATH = Path(__file__).parent / "config" / "thresholds.yml"

_LIGHT_ORDER = {"GREEN": 0, "YELLOW": 1, "RED": 2}
_LIGHT_FROM_ORDER = {0: "GREEN", 1: "YELLOW", 2: "RED"}


def _load_thresholds() -> dict[str, Any]:
    with _THRESHOLDS_PATH.open() as f:
        return cast("dict[str, Any]", yaml.safe_load(f))


def _psi_light(psi_value: float, yellow: float, red: float) -> TrafficLight:
    if psi_value >= red:
        return "RED"
    if psi_value >= yellow:
        return "YELLOW"
    return "GREEN"


def _ks_light(p_value: float, yellow_p: float, red_p: float) -> TrafficLight:
    if p_value <= red_p:
        return "RED"
    if p_value <= yellow_p:
        return "YELLOW"
    return "GREEN"


def _proportion_light(z: float, yellow_z: float, red_z: float) -> TrafficLight:
    if abs(z) >= red_z:
        return "RED"
    if abs(z) >= yellow_z:
        return "YELLOW"
    return "GREEN"


def evaluate_feature_lights(
    feature_metrics: dict[str, dict[str, Any]],
    thresholds: dict[str, Any] | None = None,
) -> dict[str, TrafficLight]:
    """Assign a traffic-light status to each feature based on its drift metric.

    Args:
        feature_metrics: {feature_name: {"psi": float} | {"ks_statistic": float, "ks_p": float}
                          | {"z": float}}
        thresholds: Optional override for thresholds.yml content.

    Returns:
        {feature_name: "GREEN" | "YELLOW" | "RED"}
    """
    cfg = thresholds or _load_thresholds()
    defaults = cfg.get("defaults", {})
    features_cfg = cfg.get("features", {})

    lights: dict[str, TrafficLight] = {}
    for feature, metrics in feature_metrics.items():
        feature_cfg = features_cfg.get(feature, {})

        if "psi" in metrics:
            psi_cfg = feature_cfg.get("psi", defaults.get("psi", {}))
            lights[feature] = _psi_light(
                metrics["psi"],
                yellow=psi_cfg.get("yellow", 0.10),
                red=psi_cfg.get("red", 0.25),
            )
        elif "ks_p" in metrics:
            ks_cfg = feature_cfg.get("ks", defaults.get("ks", {}))
            lights[feature] = _ks_light(
                metrics["ks_p"],
                yellow_p=ks_cfg.get("yellow_p", 0.05),
                red_p=ks_cfg.get("red_p", 0.01),
            )
        elif "z" in metrics:
            prop_cfg = feature_cfg.get("proportion", defaults.get("proportion", {}))
            lights[feature] = _proportion_light(
                metrics["z"],
                yellow_z=prop_cfg.get("yellow_z", 2.0),
                red_z=prop_cfg.get("red_z", 3.5),
            )
        else:
            lights[feature] = "GREEN"

    return lights


def aggregate_traffic_light(
    segment_lights: dict[str, dict[str, TrafficLight]],
    revenue_weights: dict[str, dict[str, float]],
) -> tuple[TrafficLight, dict[str, Any]]:
    """Compute the revenue-weighted final traffic light.

    Per CLAUDE.md §5 this is a revenue-weighted **max**, not an average: the
    final decision is the worst (most severe) light among revenue-bearing
    segments. A RED in any segment that carries revenue weight makes the whole
    run RED — it is never diluted by greener, possibly larger, segments. This
    matters under the severe segment imbalance in production, where an averaged
    decision would let a RED in a minority segment vanish.

    Args:
        segment_lights: {distysegment: {feature: light}}
        revenue_weights: {distysegment: {vpareadescription: weight}}
                         Loaded from thresholds.yml.

    Returns:
        (final_light, per_segment_scores) where per_segment_scores contains
        the intermediate inputs for audit reconstruction.
    """
    # For each segment, compute the worst (max) light across features.
    segment_worst: dict[str, TrafficLight] = {}
    for segment, feature_lights in segment_lights.items():
        worst = max(
            (_LIGHT_ORDER[light] for light in feature_lights.values()),
            default=0,
        )
        segment_worst[segment] = _LIGHT_FROM_ORDER[worst]  # type: ignore[assignment]

    per_segment_scores: dict[str, Any] = {}
    weighted_orders: list[int] = []  # severity of segments that carry revenue weight
    for segment, worst_light in segment_worst.items():
        seg_weight = sum(revenue_weights.get(segment, {}).values())
        per_segment_scores[segment] = {
            "worst_light": worst_light,
            "weight": seg_weight,
        }
        if seg_weight > 0:
            weighted_orders.append(_LIGHT_ORDER[worst_light])

    if not segment_worst:
        return "GREEN", per_segment_scores

    # Weighted max over revenue-bearing segments. If no segment carries weight
    # (misconfigured weights), fail safe by taking the max across all segments
    # rather than silently downgrading real drift to GREEN.
    candidate_orders = weighted_orders or [_LIGHT_ORDER[w] for w in segment_worst.values()]
    final_order = max(candidate_orders)
    final_light: TrafficLight = _LIGHT_FROM_ORDER[final_order]  # type: ignore[assignment]

    return final_light, per_segment_scores

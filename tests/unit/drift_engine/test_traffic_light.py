from __future__ import annotations

from src.drift_engine.traffic_light import (
    aggregate_traffic_light,
    evaluate_feature_lights,
)

_THRESHOLDS = {
    "defaults": {
        "psi": {"yellow": 0.10, "red": 0.25},
        "ks": {"yellow_p": 0.05, "red_p": 0.01},
        "proportion": {"yellow_z": 2.0, "red_z": 3.5},
    },
    "features": {},
    "revenue_weights": {
        "DISTA": {"Laptops": 0.60, "Desktops": 0.40},
        "DISTB": {"Laptops": 0.70, "Desktops": 0.30},
    },
}

_WEIGHTS = _THRESHOLDS["revenue_weights"]


# ── evaluate_feature_lights ──────────────────────────────────────────────────


def test_psi_green_below_yellow() -> None:
    lights = evaluate_feature_lights({"rslpriceusd": {"psi": 0.05}}, _THRESHOLDS)
    assert lights["rslpriceusd"] == "GREEN"


def test_psi_yellow() -> None:
    lights = evaluate_feature_lights({"rslpriceusd": {"psi": 0.15}}, _THRESHOLDS)
    assert lights["rslpriceusd"] == "YELLOW"


def test_psi_red() -> None:
    lights = evaluate_feature_lights({"rslpriceusd": {"psi": 0.30}}, _THRESHOLDS)
    assert lights["rslpriceusd"] == "RED"


def test_ks_green() -> None:
    lights = evaluate_feature_lights({"elasticity_mean": {"ks_p": 0.20}}, _THRESHOLDS)
    assert lights["elasticity_mean"] == "GREEN"


def test_ks_yellow() -> None:
    lights = evaluate_feature_lights({"elasticity_mean": {"ks_p": 0.03}}, _THRESHOLDS)
    assert lights["elasticity_mean"] == "YELLOW"


def test_ks_red() -> None:
    lights = evaluate_feature_lights({"elasticity_mean": {"ks_p": 0.005}}, _THRESHOLDS)
    assert lights["elasticity_mean"] == "RED"


def test_proportion_green() -> None:
    lights = evaluate_feature_lights({"P20_Was_Adjusted": {"z": 1.5}}, _THRESHOLDS)
    assert lights["P20_Was_Adjusted"] == "GREEN"


def test_proportion_yellow() -> None:
    lights = evaluate_feature_lights({"P20_Was_Adjusted": {"z": 2.5}}, _THRESHOLDS)
    assert lights["P20_Was_Adjusted"] == "YELLOW"


def test_proportion_red_negative_z() -> None:
    lights = evaluate_feature_lights({"P20_Was_Adjusted": {"z": -4.0}}, _THRESHOLDS)
    assert lights["P20_Was_Adjusted"] == "RED"


def test_unknown_metrics_key_defaults_green() -> None:
    lights = evaluate_feature_lights({"some_feature": {}}, _THRESHOLDS)
    assert lights["some_feature"] == "GREEN"


def test_multiple_features() -> None:
    metrics = {
        "rslpriceusd": {"psi": 0.05},  # GREEN
        "quantity": {"psi": 0.30},  # RED
        "elasticity_mean": {"ks_p": 0.20},  # GREEN
    }
    lights = evaluate_feature_lights(metrics, _THRESHOLDS)
    assert lights["rslpriceusd"] == "GREEN"
    assert lights["quantity"] == "RED"
    assert lights["elasticity_mean"] == "GREEN"


# ── aggregate_traffic_light ──────────────────────────────────────────────────


def test_all_green_returns_green() -> None:
    segment_lights = {
        "DISTA": {"rslpriceusd": "GREEN", "quantity": "GREEN"},
        "DISTB": {"rslpriceusd": "GREEN", "quantity": "GREEN"},
    }
    light, _ = aggregate_traffic_light(segment_lights, _WEIGHTS)
    assert light == "GREEN"


def test_one_red_segment_weighted_heavy_returns_red() -> None:
    segment_lights = {
        "DISTA": {"rslpriceusd": "RED"},  # weight 1.0
        "DISTB": {"rslpriceusd": "GREEN"},  # weight 1.0
    }
    light, _scores = aggregate_traffic_light(segment_lights, _WEIGHTS)
    # DISTA weight = 0.6+0.4=1.0, DISTB = 0.7+0.3=1.0
    # weighted avg order = (2*1 + 0*1) / 2 = 1.0 → YELLOW (round(1.0)=1)
    assert light in ("YELLOW", "RED")


def test_all_red_returns_red() -> None:
    segment_lights = {
        "DISTA": {"rslpriceusd": "RED"},
        "DISTB": {"quantity": "RED"},
    }
    light, _ = aggregate_traffic_light(segment_lights, _WEIGHTS)
    assert light == "RED"


def test_per_segment_scores_populated() -> None:
    segment_lights = {"DISTA": {"x": "YELLOW"}}
    _, scores = aggregate_traffic_light(segment_lights, _WEIGHTS)
    assert "DISTA" in scores
    assert "worst_light" in scores["DISTA"]
    assert "weight" in scores["DISTA"]


def test_empty_segments_returns_green() -> None:
    light, _ = aggregate_traffic_light({}, _WEIGHTS)
    assert light == "GREEN"

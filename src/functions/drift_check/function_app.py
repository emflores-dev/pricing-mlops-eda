"""Azure Durable Functions app for drift detection.

Activity I/O policy: No DataFrames cross activity boundaries.
Each activity receives a dict with blob URIs and reads what it needs.
This keeps serialized payloads well under the 64 KB Durable limit.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import azure.durable_functions as df
import azure.functions as func
import numpy as np
import pandas as pd

from src.common.audit import (
    log_drift_results,
)
from src.common.config import get_config
from src.common.io import load_for_drift
from src.common.logging import configure_logging, get_logger, set_run_context
from src.common.sql import get_connection
from src.drift_engine.baseline import load_baseline
from src.drift_engine.ks import compute_ks
from src.drift_engine.proportion_test import compute_proportion_z
from src.drift_engine.psi import compute_psi
from src.drift_engine.traffic_light import aggregate_traffic_light, evaluate_feature_lights

configure_logging()
logger = get_logger(__name__)

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

# ─── HTTP Start ───────────────────────────────────────────────────────────────


@app.route(route="drift_check/start", methods=["POST"])
@app.durable_client_input(client_name="client")
async def drift_check_http_start(
    req: func.HttpRequest, client: df.DurableOrchestrationClient
) -> func.HttpResponse:
    """Start a drift check orchestration from an HTTP POST."""
    try:
        body = req.get_json()
    except ValueError:
        return func.HttpResponse("Request body must be JSON", status_code=400)

    run_id = body.get("run_id")
    if not run_id:
        return func.HttpResponse("run_id is required", status_code=400)

    instance_id = await client.start_new("drift_check_orchestrator", None, body)
    logger.info("orchestration started", run_id=run_id, instance_id=instance_id)

    return client.create_check_status_response(req, instance_id)


# ─── Orchestrator ─────────────────────────────────────────────────────────────


@app.orchestration_trigger(context_name="context")
def drift_check_orchestrator(context: df.DurableOrchestrationContext) -> Any:
    """Fan out drift computation across activity functions.

    Input payload:
      run_id, baseline_id, current_blob_uri, baseline_blob_uri
    """
    payload: dict[str, Any] = context.get_input()
    run_id: str = payload["run_id"]
    baseline_id: str = payload["baseline_id"]

    # PSI activity — returns {feature: psi_value}
    psi_result: dict[str, float] = yield context.call_activity(
        "activity_run_psi",
        {
            "run_id": run_id,
            "baseline_id": baseline_id,
            "current_blob_uri": payload["current_blob_uri"],
            "baseline_blob_uri": payload["baseline_blob_uri"],
        },
    )

    # KS activity — returns {feature: {statistic, p_value}}
    ks_result: dict[str, dict[str, float]] = yield context.call_activity(
        "activity_run_ks",
        {
            "run_id": run_id,
            "baseline_id": baseline_id,
            "current_blob_uri": payload["current_blob_uri"],
            "baseline_blob_uri": payload["baseline_blob_uri"],
        },
    )

    # Proportion test — returns {z, current_rate, baseline_rate}
    prop_result: dict[str, float] = yield context.call_activity(
        "activity_run_proportion",
        {
            "run_id": run_id,
            "baseline_id": baseline_id,
            "current_blob_uri": payload["current_blob_uri"],
            "baseline_blob_uri": payload["baseline_blob_uri"],
        },
    )

    # Write results activity — combines all results, writes to audit DB
    final_light: str = yield context.call_activity(
        "activity_write_results",
        {
            "run_id": run_id,
            "baseline_id": baseline_id,
            "psi_result": psi_result,
            "ks_result": ks_result,
            "prop_result": prop_result,
        },
    )

    return {"run_id": run_id, "traffic_light": final_light}


# ─── Activities ───────────────────────────────────────────────────────────────


@app.activity_trigger(input_name="payload")
def activity_run_psi(payload: dict[str, Any]) -> dict[str, float]:
    """Compute PSI for all PSI-monitored features."""
    run_id: str = payload["run_id"]
    set_run_context(
        run_id, pipeline_name="drift_check", environment=os.environ.get("ENVIRONMENT", "dev")
    )

    cfg = get_config()
    baseline = _load_baseline_for_run(payload["baseline_id"])
    bin_edges_by_feature: dict[str, list[float]] = baseline["bin_edges"]

    # Load only PSI-monitored columns
    psi_features = list(bin_edges_by_feature.keys())
    if not psi_features:
        return {}

    current_df = _load_current(payload["current_blob_uri"], columns=psi_features, cfg=cfg)
    baseline_df = _load_baseline_df(payload["baseline_blob_uri"], columns=psi_features, cfg=cfg)

    results: dict[str, float] = {}
    for feature in psi_features:
        if feature not in current_df.columns or feature not in baseline_df.columns:
            logger.warning("feature missing from data", feature=feature)
            continue
        edges = np.array(bin_edges_by_feature[feature])
        log_scale = feature in ("rslpriceusd", "quantity", "current_cost_orders")
        try:
            psi_val = compute_psi(
                baseline_df[feature], current_df[feature], bin_edges=edges, log_scale=log_scale
            )
            results[feature] = psi_val
        except Exception as exc:
            logger.error("PSI computation failed", feature=feature, error=str(exc))

    return results


@app.activity_trigger(input_name="payload")
def activity_run_ks(payload: dict[str, Any]) -> dict[str, dict[str, float]]:
    """Compute KS statistic for symmetric features."""
    run_id: str = payload["run_id"]
    set_run_context(run_id, pipeline_name="drift_check")

    cfg = get_config()
    ks_features = ["elasticity_mean", "elasticity_sd"]

    current_df = _load_current(payload["current_blob_uri"], columns=ks_features, cfg=cfg)
    baseline_df = _load_baseline_df(payload["baseline_blob_uri"], columns=ks_features, cfg=cfg)

    results: dict[str, dict[str, float]] = {}
    for feature in ks_features:
        if feature not in current_df.columns or feature not in baseline_df.columns:
            continue
        try:
            stat, p = compute_ks(baseline_df[feature], current_df[feature])
            results[feature] = {"ks_statistic": stat, "ks_p": p}
        except Exception as exc:
            logger.error("KS computation failed", feature=feature, error=str(exc))

    return results


@app.activity_trigger(input_name="payload")
def activity_run_proportion(payload: dict[str, Any]) -> dict[str, float]:
    """Run the two-proportion z-test for P20_Was_Adjusted."""
    run_id: str = payload["run_id"]
    set_run_context(run_id, pipeline_name="drift_check")

    cfg = get_config()
    baseline_meta = _load_baseline_for_run(payload["baseline_id"])
    baseline_rate: float = baseline_meta.get("proportion_rate") or 0.0031
    baseline_n: int = baseline_meta.get("proportion_n") or 8314

    current_df = _load_current(payload["current_blob_uri"], columns=["P20_Was_Adjusted"], cfg=cfg)
    current_rate = float(current_df["P20_Was_Adjusted"].sum()) / max(len(current_df), 1)
    current_n = len(current_df)

    z = compute_proportion_z(baseline_rate, baseline_n, current_rate, current_n)
    logger.info(
        "proportion test complete",
        baseline_rate=baseline_rate,
        current_rate=current_rate,
        z=z,
    )
    return {"z": z, "current_rate": current_rate, "baseline_rate": baseline_rate}


@app.activity_trigger(input_name="payload")
def activity_write_results(payload: dict[str, Any]) -> str:
    """Aggregate all drift metrics and write to audit DB."""
    run_id: str = payload["run_id"]
    set_run_context(run_id, pipeline_name="drift_check")

    psi_result: dict[str, float] = payload["psi_result"]
    ks_result: dict[str, dict[str, float]] = payload["ks_result"]
    prop_result: dict[str, float] = payload["prop_result"]

    # Build unified feature metrics dict for traffic-light evaluation
    feature_metrics: dict[str, Any] = {}
    for feature, psi_val in psi_result.items():
        feature_metrics[feature] = {"psi": psi_val}
    for feature, ks_vals in ks_result.items():
        feature_metrics[feature] = ks_vals
    if "z" in prop_result:
        feature_metrics["P20_Was_Adjusted"] = {"z": prop_result["z"]}

    feature_lights = evaluate_feature_lights(feature_metrics)

    # Group by segment for revenue-weighted aggregation
    # In this architecture, segment-level breakdown comes from per-segment PSI;
    # for now we treat all features as belonging to a single "global" segment.
    segment_lights = {"global": feature_lights}

    # Load revenue weights from config
    import yaml

    thresholds_path = (
        Path(__file__).parent.parent.parent / "drift_engine" / "config" / "thresholds.yml"
    )
    with thresholds_path.open() as f:
        thresholds_cfg = yaml.safe_load(f)
    revenue_weights = thresholds_cfg.get("revenue_weights", {"global": {"all": 1.0}})

    final_light, per_segment_scores = aggregate_traffic_light(segment_lights, revenue_weights)

    logger.info("traffic light decision", traffic_light=final_light, run_id=run_id)

    cfg = get_config()
    conn = get_connection(cfg.audit_db_server, cfg.audit_db_name)
    log_drift_results(
        conn,
        run_id=run_id,
        baseline_id=payload["baseline_id"],
        traffic_light=final_light,  # type: ignore[arg-type]
        per_feature_metrics=feature_metrics,
        per_segment_scores=per_segment_scores,
    )
    conn.close()

    return final_light


# ─── Helpers ─────────────────────────────────────────────────────────────────


def _load_baseline_for_run(baseline_id: str) -> dict[str, Any]:
    """Load baseline metadata JSON from the local baselines directory."""
    baselines_dir = Path(os.environ.get("BASELINES_DIR", "/tmp/baselines"))
    return load_baseline(baseline_id, baselines_dir=baselines_dir)


def _load_current(blob_uri: str, columns: list[str], cfg: Any) -> pd.DataFrame:
    """Parse adls://container/path URIs and load the file."""
    container, path = _parse_blob_uri(blob_uri)
    return load_for_drift(cfg.adls_account_name, container, path, columns=columns)


def _load_baseline_df(blob_uri: str, columns: list[str], cfg: Any) -> pd.DataFrame:
    container, path = _parse_blob_uri(blob_uri)
    return load_for_drift(cfg.adls_account_name, container, path, columns=columns)


def _parse_blob_uri(uri: str) -> tuple[str, str]:
    """Parse adls://container/path/to/file into (container, path)."""
    if not uri.startswith("adls://"):
        raise ValueError(f"Expected adls:// URI, got: {uri}")
    without_scheme = uri[len("adls://") :]
    container, _, path = without_scheme.partition("/")
    return container, path

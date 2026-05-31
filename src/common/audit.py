from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, Literal

import pyodbc

from src.common.sql import execute_non_query

RunStatus = Literal[
    "STARTED",
    "COMPLETED",
    "FAILED_VALIDATION",
    "FAILED_DRIFT",
    "FAILED_RUNTIME",
    "CANCELLED",
]


def start_run(
    conn: pyodbc.Connection,
    run_id: str,
    pipeline_name: str,
    code_commit_sha: str,
    dataset_version: str,
    model_version: str,
    baseline_id: str,
) -> None:
    """Insert the initial STARTED row for a pipeline run. Idempotent on run_id."""
    sql = """
        IF NOT EXISTS (SELECT 1 FROM model_run_log WHERE run_id = ?)
        INSERT INTO model_run_log (
            run_id, pipeline_name, status,
            code_commit_sha, dataset_version, model_version, baseline_id,
            started_at
        ) VALUES (?, ?, 'STARTED', ?, ?, ?, ?, ?)
    """
    now = datetime.now(UTC)
    execute_non_query(
        conn,
        sql,
        (
            run_id,
            run_id,
            pipeline_name,
            code_commit_sha,
            dataset_version,
            model_version,
            baseline_id,
            now,
        ),
    )


def finish_run(
    conn: pyodbc.Connection,
    run_id: str,
    status: RunStatus,
    error_message: str | None = None,
) -> None:
    """Update model_run_log to a terminal status. Only updates if still STARTED."""
    sql = """
        UPDATE model_run_log
        SET status = ?, finished_at = ?, error_message = ?
        WHERE run_id = ? AND status = 'STARTED'
    """
    now = datetime.now(UTC)
    execute_non_query(conn, sql, (status, now, error_message, run_id))


def log_snapshot_metadata(
    conn: pyodbc.Connection,
    run_id: str,
    adls_path: str,
    content_hash: str,
    row_count: int,
) -> None:
    """Append a row to model_output_snapshot_metadata (append-only via trigger)."""
    sql = """
        INSERT INTO model_output_snapshot_metadata
            (run_id, adls_path, content_hash, row_count, recorded_at)
        VALUES (?, ?, ?, ?, ?)
    """
    now = datetime.now(UTC)
    execute_non_query(conn, sql, (run_id, adls_path, content_hash, row_count, now))


def log_data_quality(
    conn: pyodbc.Connection,
    run_id: str,
    suite_name: str,
    passed: bool,
    failed_expectations: list[dict[str, Any]],
    validation_id: str,
) -> None:
    """Append a GX validation result to data_quality_log (append-only via trigger)."""
    sql = """
        INSERT INTO data_quality_log
            (run_id, suite_name, passed, failed_expectations, validation_id, evaluated_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """
    now = datetime.now(UTC)
    execute_non_query(
        conn,
        sql,
        (
            run_id,
            suite_name,
            1 if passed else 0,
            json.dumps(failed_expectations),
            validation_id,
            now,
        ),
    )


def log_drift_results(
    conn: pyodbc.Connection,
    run_id: str,
    baseline_id: str,
    traffic_light: Literal["GREEN", "YELLOW", "RED"],
    per_feature_metrics: dict[str, Any],
    per_segment_scores: dict[str, Any],
) -> None:
    """Write a drift evaluation result row to drift_results."""
    sql = """
        INSERT INTO drift_results
            (run_id, baseline_id, traffic_light,
             per_feature_metrics, per_segment_scores, evaluated_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """
    now = datetime.now(UTC)
    execute_non_query(
        conn,
        sql,
        (
            run_id,
            baseline_id,
            traffic_light,
            json.dumps(per_feature_metrics),
            json.dumps(per_segment_scores),
            now,
        ),
    )

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from src.common.audit import (
    finish_run,
    log_data_quality,
    log_drift_results,
    start_run,
)


@pytest.fixture()
def mock_conn() -> MagicMock:
    conn = MagicMock()
    conn.cursor.return_value.__enter__ = MagicMock(return_value=conn.cursor.return_value)
    conn.cursor.return_value.__exit__ = MagicMock(return_value=False)
    return conn


@patch("src.common.audit.execute_non_query")
def test_start_run_calls_non_query(mock_enq: MagicMock, mock_conn: MagicMock) -> None:
    start_run(
        mock_conn,
        run_id="abc-123",
        pipeline_name="test_pipeline",
        code_commit_sha="deadbeef",
        dataset_version="v1",
        model_version="dummy-1.0",
        baseline_id="bl-001",
    )
    mock_enq.assert_called_once()
    sql, params = mock_enq.call_args[0][1], mock_enq.call_args[0][2]
    assert "abc-123" in params
    assert "STARTED" in sql


@patch("src.common.audit.execute_non_query")
def test_finish_run_passes_status(mock_enq: MagicMock, mock_conn: MagicMock) -> None:
    finish_run(mock_conn, run_id="abc-123", status="COMPLETED")
    _, params = mock_enq.call_args[0][1], mock_enq.call_args[0][2]
    assert "COMPLETED" in params
    assert "abc-123" in params


@patch("src.common.audit.execute_non_query")
def test_log_drift_results_serializes_json(mock_enq: MagicMock, mock_conn: MagicMock) -> None:
    per_feature = {"rslpriceusd": {"psi": 0.05, "status": "GREEN"}}
    per_segment = {"seg_a": {"score": 0.03}}
    log_drift_results(mock_conn, "run-1", "bl-001", "GREEN", per_feature, per_segment)
    _, params = mock_enq.call_args[0][1], mock_enq.call_args[0][2]
    assert json.loads(params[3]) == per_feature
    assert json.loads(params[4]) == per_segment


@patch("src.common.audit.execute_non_query")
def test_log_data_quality_serializes_failures(mock_enq: MagicMock, mock_conn: MagicMock) -> None:
    failures = [{"expectation_type": "expect_column_values_to_not_be_null", "column": "kpn"}]
    log_data_quality(mock_conn, "run-1", "curated_features", False, failures, "val-001")
    _, params = mock_enq.call_args[0][1], mock_enq.call_args[0][2]
    assert json.loads(params[3]) == failures
    assert params[2] == 0  # passed = False → 0

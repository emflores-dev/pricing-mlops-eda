"""Great Expectations runner.

Executes a named suite against a DataFrame, and logs the outcome to the audit
DB. Called as a Python step inside orchestration — not a hosted server.

Written against the Great Expectations 1.x API (ephemeral context + pandas
batch definition). Suites are stored as JSON in suites/ using the classic
{expectation_type, kwargs, meta} shape; each entry is resolved to a 1.x
Expectation class via the registry.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import great_expectations as gx
import pandas as pd
import pyodbc
from great_expectations.core.expectation_suite import ExpectationSuite
from great_expectations.expectations.registry import get_expectation_impl

from src.common.audit import log_data_quality
from src.common.logging import get_logger

# Importing the custom-expectation module registers both its metric and the
# `expect_margin_adjustment_rate_to_be_within_bounds` expectation with GX so the
# registry can resolve it by name when a suite references it.
from src.data_quality.custom_expectations import margin_floor  # noqa: F401

logger = get_logger(__name__)

_SUITES_DIR = Path(__file__).parent / "suites"
_SEVERITY_CRITICAL = "critical"


def _load_suite_from_json(suite_name: str) -> dict[str, Any]:
    suite_path = _SUITES_DIR / f"{suite_name}.json"
    if not suite_path.exists():
        raise FileNotFoundError(f"Expectation suite not found: {suite_path}")
    with suite_path.open() as f:
        return json.load(f)  # type: ignore[no-any-return]


def _build_expectation(exp_config: dict[str, Any]) -> Any:
    """Resolve a stored {expectation_type, kwargs, meta} entry to a GX 1.x Expectation."""
    cls = get_expectation_impl(exp_config["expectation_type"])
    return cls(**exp_config["kwargs"], meta=exp_config.get("meta", {}))


def _is_critical_failure(result: Any) -> bool:
    """Return True if any failed expectation has severity=critical."""
    for er in result.results:
        if not er.success:
            severity = er.expectation_config.meta.get("severity", _SEVERITY_CRITICAL)
            if severity == _SEVERITY_CRITICAL:
                return True
    return False


def _extract_failures(result: Any) -> list[dict[str, Any]]:
    failures = []
    for er in result.results:
        if not er.success:
            ec = er.expectation_config
            failures.append(
                {
                    "expectation_type": ec.type,
                    "kwargs": dict(ec.kwargs),
                    "severity": ec.meta.get("severity", "critical"),
                    "observed": er.result,
                }
            )
    return failures


def run_suite(
    suite_name: str,
    df: pd.DataFrame,
    run_id: str,
    audit_conn: pyodbc.Connection,
) -> tuple[bool, bool]:
    """Execute a GX expectation suite against a DataFrame.

    Args:
        suite_name: Name of the suite (must match a file in suites/).
        df: DataFrame to validate.
        run_id: Pipeline run correlation ID.
        audit_conn: Open DB connection for writing to data_quality_log.

    Returns:
        (passed, has_critical_failure)
        - passed: True if all expectations passed.
        - has_critical_failure: True if any failed expectation is severity=critical.
    """
    validation_id = str(uuid.uuid4())
    logger.info(
        "starting GX validation",
        suite_name=suite_name,
        validation_id=validation_id,
        row_count=len(df),
    )

    suite_json = _load_suite_from_json(suite_name)

    ctx = gx.get_context(mode="ephemeral")
    suite = ExpectationSuite(name=suite_name)
    ctx.suites.add(suite)
    for exp_config in suite_json["expectations"]:
        suite.add_expectation(_build_expectation(exp_config))

    data_source = ctx.data_sources.add_pandas(f"runtime_{validation_id}")
    asset = data_source.add_dataframe_asset(name=suite_name)
    batch_definition = asset.add_batch_definition_whole_dataframe("batch")
    batch = batch_definition.get_batch(batch_parameters={"dataframe": df})
    result = batch.validate(suite)

    passed: bool = result.success
    has_critical = _is_critical_failure(result) if not passed else False
    failures = _extract_failures(result)

    logger.info(
        "GX validation complete",
        suite_name=suite_name,
        passed=passed,
        critical_failures=sum(1 for f in failures if f.get("severity") == _SEVERITY_CRITICAL),
        total_failures=len(failures),
    )

    log_data_quality(
        audit_conn,
        run_id=run_id,
        suite_name=suite_name,
        passed=passed,
        failed_expectations=failures,
        validation_id=validation_id,
    )

    return passed, has_critical

from __future__ import annotations

from unittest.mock import MagicMock

import pandas as pd
import pytest

from src.data_quality.runner import (
    _build_expectation,
    _extract_failures,
    _is_critical_failure,
    _load_suite_from_json,
    run_suite,
)


def _make_mock_result(
    successes: list[bool],
    severities: list[str],
) -> MagicMock:
    results = []
    for success, severity in zip(successes, severities, strict=True):
        er = MagicMock()
        er.success = success
        er.expectation_config.meta = {"severity": severity}
        er.expectation_config.type = "expect_something"
        er.expectation_config.kwargs = {}
        er.result = {}
        results.append(er)
    mock_result = MagicMock()
    mock_result.results = results
    mock_result.success = all(successes)
    return mock_result


def test_is_critical_failure_detects_critical() -> None:
    result = _make_mock_result([True, False], ["warning", "critical"])
    assert _is_critical_failure(result) is True


def test_is_critical_failure_warning_only_is_not_critical() -> None:
    result = _make_mock_result([True, False], ["warning", "warning"])
    assert _is_critical_failure(result) is False


def test_is_critical_failure_all_pass_is_not_critical() -> None:
    result = _make_mock_result([True, True], ["critical", "critical"])
    assert _is_critical_failure(result) is False


def test_extract_failures_only_returns_failures() -> None:
    result = _make_mock_result([True, False, False], ["critical", "warning", "critical"])
    failures = _extract_failures(result)
    assert len(failures) == 2
    severities = {f["severity"] for f in failures}
    assert "critical" in severities
    assert "warning" in severities


def test_load_suite_from_json_curated_features() -> None:
    suite = _load_suite_from_json("curated_features")
    assert suite["expectation_suite_name"] == "curated_features"
    assert len(suite["expectations"]) > 0


def test_load_suite_from_json_model_inputs() -> None:
    suite = _load_suite_from_json("model_inputs")
    assert suite["expectation_suite_name"] == "model_inputs"
    # Must include compound uniqueness check
    types = [e["expectation_type"] for e in suite["expectations"]]
    assert "expect_compound_columns_to_be_unique" in types


def test_load_suite_from_json_raises_on_missing() -> None:
    with pytest.raises(FileNotFoundError):
        _load_suite_from_json("nonexistent_suite")


# ── GX 1.x runtime port (exercises the real engine) ──────────────────────────

_CURATED_COLUMNS = [
    "kpn",
    "vpareadescription",
    "distysegment",
    "dateperiod",
    "rslpriceusd",
    "quantity",
    "is_discounted",
    "current_cost_orders",
    "current_cost_orders_added",
    "current_cost_master",
    "hier_level1",
    "hier_level2",
    "hier_level3",
    "hier_level4",
    "hier_level5",
    "hier_level6",
]


def _curated_df() -> pd.DataFrame:
    return pd.DataFrame({c: ["x"] for c in _CURATED_COLUMNS})


def test_build_expectation_resolves_registry_class() -> None:
    exp = _build_expectation(
        {
            "expectation_type": "expect_column_values_to_not_be_null",
            "kwargs": {"column": "kpn"},
            "meta": {"severity": "critical"},
        }
    )
    assert type(exp).__name__ == "ExpectColumnValuesToNotBeNull"


def test_run_suite_executes_against_gx_engine() -> None:
    """End-to-end through the GX 1.x engine; a 1-row df fails the row-count
    expectation, proving the suite runs and failures are extracted/logged."""
    audit_conn = MagicMock()
    passed, has_critical = run_suite("curated_features", _curated_df(), "run-1", audit_conn)
    assert passed is False  # 1 row fails the ~234k row-count expectation
    assert has_critical is True
    # log_data_quality wrote to the audit DB via the connection cursor.
    assert audit_conn.cursor.called


def test_run_suite_resolves_custom_margin_expectation() -> None:
    """model_inputs references the custom expectation; if it weren't registered,
    building the suite would raise. Running it proves registration works."""
    df = pd.DataFrame({"P20_Was_Adjusted": [True] + [False] * 99})
    # Just assert it runs end-to-end without an ExpectationNotFoundError.
    passed, _ = run_suite("model_inputs", df, "run-2", MagicMock())
    assert isinstance(passed, bool)

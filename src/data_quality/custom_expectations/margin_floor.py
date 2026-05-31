"""Custom GX expectation: expect_margin_adjustment_rate_to_be_within_bounds.

Checks that the rate of P20_Was_Adjusted == True rows is within the
expected band relative to the baseline rate (~0.31%). Importing this module
registers both the metric and the expectation with Great Expectations, so the
runner can resolve `expect_margin_adjustment_rate_to_be_within_bounds` by name.

When this rate rises, it signals margin compression — the highest-priority
leading indicator tracked by this platform.

Written against the Great Expectations 1.x Expectation/Metric API.
"""

from __future__ import annotations

from typing import Any, ClassVar

# PandasExecutionEngine is re-exported at runtime but not declared in __all__.
from great_expectations.execution_engine import PandasExecutionEngine  # type: ignore[attr-defined]
from great_expectations.expectations.expectation import ColumnAggregateExpectation
from great_expectations.expectations.metrics.column_aggregate_metric_provider import (
    ColumnAggregateMetricProvider,
    column_aggregate_value,
)


class ColumnMarginAdjustmentRate(ColumnAggregateMetricProvider):
    """Proportion of rows where the named boolean column is True."""

    metric_name = "column.margin_adjustment_rate"

    @column_aggregate_value(engine=PandasExecutionEngine)
    def _pandas(cls, column: Any, **kwargs: Any) -> float:  # noqa: N805
        # Drop nulls and coerce to bool: the source column may be object-dtype
        # (True/False/NaN as read from CSV), where a raw .sum() yields NaN.
        col = column.dropna()
        if len(col) == 0:
            return 0.0
        return float(col.astype(bool).sum()) / len(col)


class ExpectMarginAdjustmentRateToBeWithinBounds(ColumnAggregateExpectation):
    """Expect the proportion of True values in a boolean column to be within bounds.

    Use for the P20_Was_Adjusted column. The baseline rate is ~0.31%; a warning
    fires when it drifts past the warning band and a critical failure past the
    critical band (the band is supplied per-suite via min_rate / max_rate).

    Args:
        column: Column to evaluate (must be boolean).
        min_rate: Minimum acceptable proportion (default 0.0).
        max_rate: Maximum acceptable proportion (default 1.0).
    """

    # Expectation kwargs are declared as fields (GX 1.x is Pydantic-based).
    min_rate: float = 0.0
    max_rate: float = 1.0

    metric_dependencies: ClassVar[tuple[str, ...]] = ("column.margin_adjustment_rate",)
    success_keys: ClassVar[tuple[str, ...]] = ("min_rate", "max_rate")
    args_keys: ClassVar[tuple[str, ...]] = ("column", "min_rate", "max_rate")

    library_metadata: ClassVar[dict[str, Any]] = {
        "maturity": "production",
        "tags": ["pricing", "margin", "drift"],
        "contributors": ["pricing-mlops"],
    }

    def _validate(
        self,
        metrics: dict[str, Any],
        runtime_configuration: dict[str, Any] | None = None,
        execution_engine: Any = None,
    ) -> dict[str, Any]:
        if self.min_rate > self.max_rate:
            raise ValueError("min_rate must be <= max_rate")
        rate = metrics["column.margin_adjustment_rate"]
        success = self.min_rate <= rate <= self.max_rate
        return {
            "success": success,
            "result": {"observed_value": rate},
        }

"""Integration checks that the GX suites pass against the real reference data.

Skipped unless INTEGRATION_TESTS=1 (see tests/conftest.py) and the reference
CSVs are present locally — they are anonymized but supplied out-of-band and
gitignored, so they are absent in CI.
"""

from __future__ import annotations

import csv
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest

from src.data_loader.loader import INPUT_CSV_COLUMNS, _coerce_row
from src.data_quality.runner import run_suite

pytestmark = pytest.mark.integration

_REF = Path(__file__).resolve().parents[2] / "data" / "reference"
_OUTPUT_CSV = _REF / "masked_output_recommendations.csv"
_INPUT_CSV = _REF / "masked_input_dataset.csv"


@pytest.mark.skipif(not _OUTPUT_CSV.exists(), reason="reference output CSV not present")
def test_model_inputs_suite_passes_on_reference_output() -> None:
    """masked_output_recommendations.csv is the source of truth for the output
    contract — the model_inputs suite must validate it cleanly."""
    df = pd.read_csv(_OUTPUT_CSV)
    passed, has_critical = run_suite("model_inputs", df, "integration-model-inputs", MagicMock())
    assert passed is True
    assert has_critical is False


@pytest.mark.skipif(not _INPUT_CSV.exists(), reason="reference input CSV not present")
def test_curated_features_suite_passes_on_reference_input() -> None:
    """masked_input_dataset.csv is the source of truth for the input schema —
    no critical curated_features expectations may fail on it."""
    df = pd.read_csv(_INPUT_CSV)
    _, has_critical = run_suite("curated_features", df, "integration-curated", MagicMock())
    assert has_critical is False


@pytest.mark.skipif(not _INPUT_CSV.exists(), reason="reference input CSV not present")
def test_loader_coerces_real_input_header() -> None:
    """The loader's columns must match the actual CSV header, and a real row
    must coerce without raising."""
    with _INPUT_CSV.open(newline="") as fh:
        reader = csv.DictReader(fh)
        assert reader.fieldnames is not None
        assert set(INPUT_CSV_COLUMNS) == set(reader.fieldnames)
        first = next(reader)
    coerced = _coerce_row(first)
    assert len(coerced) == len(INPUT_CSV_COLUMNS)

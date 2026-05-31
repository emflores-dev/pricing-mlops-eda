from __future__ import annotations

import csv
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.dummy_model.model import _load_output_csv, run


@pytest.fixture()
def sample_output_csv(tmp_path: Path) -> Path:
    """Minimal output CSV matching the model output schema."""
    p = tmp_path / "masked_output_recommendations.csv"
    rows = [
        {
            "kpn": "K001",
            "vpareadescription": "Laptops",
            "distysegment": "DISTA",
            "P0_PRICE": "100.0",
            "P20_PRICE": "120.0",
            "P50_PRICE": "150.0",
            "P85_PRICE": "180.0",
            "P100_PRICE": "200.0",
            "P20_Was_Adjusted": "False",
            "q0_method": "local_avg",
        }
    ]
    with p.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    return p


def test_load_output_csv_applies_dtypes(sample_output_csv: Path) -> None:
    df = _load_output_csv(sample_output_csv)
    assert str(df["kpn"].dtype) == "category"
    assert df["P20_Was_Adjusted"].dtype == bool
    assert df["P0_PRICE"].dtype == "float32"


@patch("src.dummy_model.model.upload_parquet_atomic")
def test_run_returns_correct_shape(mock_upload: MagicMock, sample_output_csv: Path) -> None:
    mock_upload.return_value = "abc123deadbeef"

    blob_path, content_hash, row_count = run(
        run_id="run-xyz",
        adls_account_name="myaccount",
        handoff_container="handoff",
        output_csv_path=sample_output_csv,
    )

    assert blob_path == "run-xyz/recommendations.parquet"
    assert content_hash == "abc123deadbeef"
    assert row_count == 1
    mock_upload.assert_called_once()


def test_run_raises_on_missing_csv(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        run(
            run_id="r1",
            adls_account_name="a",
            handoff_container="h",
            output_csv_path=tmp_path / "nonexistent.csv",
        )

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pyarrow as pa
import pytest

from src.common.io import load_local_parquet, upload_parquet_atomic


@pytest.fixture()
def sample_parquet(tmp_path: Path) -> Path:
    df = pd.DataFrame(
        {
            "kpn": ["K001", "K002", "K003"],
            "rslpriceusd": [10.5, 200.0, 9999.99],
            "quantity": [1.0, 5.0, 100.0],
            "distysegment": ["DISTA", "DISTB", "DISTA"],
        }
    )
    parquet_path = tmp_path / "test.parquet"
    df.to_parquet(parquet_path, index=False)
    return parquet_path


def test_load_local_parquet_projects_columns(sample_parquet: Path) -> None:
    df = load_local_parquet(sample_parquet, columns=["kpn", "rslpriceusd"])
    assert list(df.columns) == ["kpn", "rslpriceusd"]
    assert "quantity" not in df.columns


def test_load_local_parquet_applies_dtypes(sample_parquet: Path) -> None:
    df = load_local_parquet(sample_parquet, columns=["kpn", "rslpriceusd", "distysegment"])
    assert df["rslpriceusd"].dtype == "float32"
    assert str(df["kpn"].dtype) == "category"
    assert str(df["distysegment"].dtype) == "category"


def test_load_local_parquet_dtype_override(sample_parquet: Path) -> None:
    df = load_local_parquet(
        sample_parquet,
        columns=["rslpriceusd"],
        dtype_overrides={"rslpriceusd": "float64"},
    )
    assert df["rslpriceusd"].dtype == "float64"


def test_load_local_parquet_missing_column_raises(sample_parquet: Path) -> None:
    with pytest.raises(pa.lib.ArrowInvalid):
        load_local_parquet(sample_parquet, columns=["nonexistent_column"])


@patch("src.common.io._get_datalake_client")
def test_upload_parquet_atomic_returns_hash(mock_svc_factory: MagicMock, tmp_path: Path) -> None:
    mock_svc = MagicMock()
    mock_svc_factory.return_value = mock_svc
    mock_fs = MagicMock()
    mock_svc.get_file_system_client.return_value = mock_fs
    mock_tmp_client = MagicMock()
    mock_fs.get_file_client.return_value = mock_tmp_client

    df = pd.DataFrame({"a": [1, 2, 3]})
    content_hash = upload_parquet_atomic(df, "myaccount", "mycontainer", "path/to/file.parquet")

    assert len(content_hash) == 64  # SHA-256 hex
    mock_tmp_client.upload_data.assert_called_once()
    mock_tmp_client.rename_file.assert_called_once_with("mycontainer/path/to/file.parquet")

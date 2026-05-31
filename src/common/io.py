from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from azure.identity import DefaultAzureCredential
from azure.storage.filedatalake import DataLakeServiceClient

if TYPE_CHECKING:
    from azure.storage.filedatalake import DataLakeFileClient

# Dtype map for the ~234k-row input dataset (column names mirror
# masked_input_dataset.csv). Keeps memory inside Function limits
# (~25 MB optimized vs 245 MB raw). Only columns present in a projected read
# are cast, so this can safely be a superset of any single query's columns.
INPUT_DTYPES: dict[str, str] = {
    "kpn": "category",
    "vpareadescription": "category",
    "distysegment": "category",
    "rslpriceusd": "float32",
    "quantity": "float32",
    "into_stock_price": "float32",
    "current_cost_orders": "float32",
    "current_cost_orders_added": "float32",
    "current_cost_master": "float32",
    "current_cost_auth": "float32",
    "variablecostabb": "float32",
    "elasticity_mean": "float32",
    "elasticity_sd": "float32",
    "hdi_3%_elasticity": "float32",
    "hdi_97%_elasticity": "float32",
    "dateperiod": "int32",
    "is_discounted": "bool",
    "hier_lev1": "category",
    "hier_level2": "category",
    "hier_level3": "category",
    "hier_level4": "category",
    "hier_level5": "category",
    "hier_level6": "category",
    "lvl2_3_4_5_kpn": "category",
    "lvl2": "category",
    "lvl3": "category",
    "lvl4": "category",
    "lvl5": "category",
}

# Output dataset dtypes for the ~8,314-row recommendations file.
OUTPUT_DTYPES: dict[str, str] = {
    "kpn": "category",
    "vpareadescription": "category",
    "distysegment": "category",
    "P20_Was_Adjusted": "bool",
}


def _get_datalake_client(account_name: str) -> DataLakeServiceClient:
    credential = DefaultAzureCredential()
    return DataLakeServiceClient(
        account_url=f"https://{account_name}.dfs.core.windows.net",
        credential=credential,
    )


def _file_client(account_name: str, container: str, path: str) -> DataLakeFileClient:
    svc = _get_datalake_client(account_name)
    fs = svc.get_file_system_client(container)
    return fs.get_file_client(path)


def load_for_drift(
    account_name: str,
    container: str,
    blob_path: str,
    columns: list[str],
    dtype_overrides: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Canonical Parquet loader for the drift engine.

    Always column-projected and dtype-optimized. Never call pd.read_parquet
    directly in production code — use this function instead.
    """
    fc = _file_client(account_name, container, blob_path)
    download = fc.download_file()
    raw_bytes = download.readall()

    table = pq.read_table(pa.BufferReader(raw_bytes), columns=columns)  # type: ignore[no-untyped-call]
    df = cast("pd.DataFrame", table.to_pandas())

    dtypes = {**INPUT_DTYPES, **(dtype_overrides or {})}
    for col in df.columns:
        if col in dtypes:
            df[col] = df[col].astype(dtypes[col])  # type: ignore[call-overload]

    return df


def load_local_parquet(
    path: str | Path,
    columns: list[str],
    dtype_overrides: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Load a local Parquet file with the same dtype treatment as load_for_drift.

    Used in tests and the dummy model (which reads from local fixtures).
    """
    table = pq.read_table(str(path), columns=columns)  # type: ignore[no-untyped-call]
    df = cast("pd.DataFrame", table.to_pandas())

    dtypes = {**INPUT_DTYPES, **(dtype_overrides or {})}
    for col in df.columns:
        if col in dtypes:
            df[col] = df[col].astype(dtypes[col])  # type: ignore[call-overload]

    return df


def upload_parquet_atomic(
    df: pd.DataFrame,
    account_name: str,
    container: str,
    blob_path: str,
) -> str:
    """Write a DataFrame to ADLS Gen2 atomically via a _tmp file + rename.

    Returns the SHA-256 hex digest of the written bytes, for use in audit rows.
    """
    buf = io.BytesIO()
    df.to_parquet(buf, engine="pyarrow", index=False)
    parquet_bytes = buf.getvalue()
    content_hash = hashlib.sha256(parquet_bytes).hexdigest()

    tmp_path = blob_path + "._tmp"
    svc = _get_datalake_client(account_name)
    fs = svc.get_file_system_client(container)

    tmp_client = fs.get_file_client(tmp_path)
    tmp_client.upload_data(parquet_bytes, overwrite=True)

    # Rename is atomic in ADLS Gen2
    tmp_client.rename_file(f"{container}/{blob_path}")

    return content_hash


def blob_exists(account_name: str, container: str, blob_path: str) -> bool:
    """Check whether a blob exists without downloading it."""
    try:
        fc = _file_client(account_name, container, blob_path)
        fc.get_file_properties()
        return True
    except Exception:
        return False


def read_blob_bytes(account_name: str, container: str, blob_path: str) -> bytes:
    """Download a blob as raw bytes."""
    fc = _file_client(account_name, container, blob_path)
    return fc.download_file().readall()

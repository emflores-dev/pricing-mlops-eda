"""Dummy Model — unblocks end-to-end pipeline development before the real model exists.

Contract:
  - Reads the input Parquet from ADLS (same location the real model will read).
  - Returns the fixed pre-computed masked_output_recommendations.csv converted to Parquet.
  - Writes to the handoff container at handoff/{run_id}/recommendations.parquet.
  - Produces a content hash for the audit row.

The output schema and file location defined here are the binding contract.
Any downstream code that processes model output must work identically whether
the source is this module or the real model.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.common.io import upload_parquet_atomic
from src.common.logging import get_logger

logger = get_logger(__name__)

# Path to the fixed output fixture shipped with the repo
_DEFAULT_OUTPUT_CSV = (
    Path(__file__).parent.parent.parent / "data" / "reference" / "masked_output_recommendations.csv"
)

# Output column dtypes matching the enforced model output schema
OUTPUT_DTYPES: dict[str, str] = {
    "kpn": "category",
    "vpareadescription": "category",
    "distysegment": "category",
    "P20_Was_Adjusted": "bool",
}

# Float32 columns — all price, quantity, resale percentile columns
_FLOAT32_PREFIXES = ("P0_", "P20_", "P50_", "P85_", "P100_")
_FLOAT32_SUFFIXES = ("_PRICE", "_RESALE", "_QTY")


def _load_output_csv(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)

    # Apply category dtypes
    for col in ("kpn", "vpareadescription", "distysegment"):
        if col in df.columns:
            df[col] = df[col].astype("category")

    # Apply bool dtype
    if "P20_Was_Adjusted" in df.columns:
        df["P20_Was_Adjusted"] = df["P20_Was_Adjusted"].astype(bool)

    # Apply float32 to percentile price/qty/resale columns only — i.e. columns
    # matching a P{0,20,50,85,100}_ prefix AND a _PRICE/_RESALE/_QTY suffix.
    # Requiring both avoids clobbering boolean flags like P20_Was_Adjusted.
    for col in df.columns:
        if col.startswith(_FLOAT32_PREFIXES) and col.endswith(_FLOAT32_SUFFIXES):
            df[col] = df[col].astype("float32")

    return df


def run(
    run_id: str,
    adls_account_name: str,
    handoff_container: str,
    output_csv_path: Path | None = None,
) -> tuple[str, str, int]:
    """Execute the dummy model pass-through.

    Reads the fixed output CSV, writes it as Parquet to:
      handoff/{run_id}/recommendations.parquet

    Returns:
        (blob_path, content_hash, row_count)
    """
    csv_path = output_csv_path or _DEFAULT_OUTPUT_CSV
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Dummy model output CSV not found at {csv_path}. "
            "Place masked_output_recommendations.csv in data/reference/."
        )

    logger.info("dummy model: loading fixed output CSV", path=str(csv_path))
    df = _load_output_csv(csv_path)
    row_count = len(df)

    blob_path = f"{run_id}/recommendations.parquet"

    logger.info(
        "dummy model: uploading recommendations",
        blob_path=blob_path,
        row_count=row_count,
    )
    content_hash = upload_parquet_atomic(
        df,
        account_name=adls_account_name,
        container=handoff_container,
        blob_path=blob_path,
    )

    logger.info(
        "dummy model: upload complete",
        content_hash=content_hash,
        row_count=row_count,
    )
    return blob_path, content_hash, row_count

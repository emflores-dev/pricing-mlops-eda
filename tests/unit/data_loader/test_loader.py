from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.data_loader.loader import INPUT_CSV_COLUMNS, _coerce_row, load_csv_to_db


def _make_csv(tmp_path: Path, rows: list[dict[str, str]]) -> Path:
    p = tmp_path / "input.csv"
    if not rows:
        return p
    with p.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    return p


# A full 30-column row mirroring masked_input_dataset.csv.
_SAMPLE_ROW: dict[str, str] = {
    "dateperiod": "202401",
    "date": "2024-01-15",
    "kpn": "KPN_00000001",
    "invoicenumber": "INV_00000001",
    "vpareadescription": "VPAREA_00000002",
    "distysegment": "DISTSEG_00000002",
    "rslpriceusd": "999.99",
    "quantity": "5",
    "into_stock_price": "0.0339",
    "is_discounted": "True",
    "current_cost_master": "0.15",
    "current_cost_orders": "",  # structural null
    "current_cost_orders_added": "0.1488",
    "current_cost_auth": "0.0339",
    "variablecostabb": "0.0278",
    "hier_lev1": "HIER1_00000048",
    "hier_level2": "HIER2_00000088",
    "hier_level3": "HIER3_00000030",
    "hier_level4": "",  # null
    "hier_level5": "",
    "hier_level6": "",
    "lvl2_3_4_5_kpn": "LVL2345_00006098",
    "lvl2": "LVL2_00000088",
    "lvl3": "LVL3_00000030",
    "lvl4": "LVL4_00000010",
    "lvl5": "LVL5_00000016",
    "elasticity_mean": "-3.8665934",
    "elasticity_sd": "0.11559279",
    "hdi_3%_elasticity": "-4.0852504",
    "hdi_97%_elasticity": "-3.6536472",
}

# Column name -> position in the coerced tuple, derived from the loader's order.
_IDX = {c: i for i, c in enumerate(INPUT_CSV_COLUMNS)}


def test_coerce_row_length_matches_schema() -> None:
    assert len(_coerce_row(_SAMPLE_ROW)) == len(INPUT_CSV_COLUMNS) == 30


def test_coerce_row_typed_scalars() -> None:
    row = _coerce_row(_SAMPLE_ROW)
    assert row[_IDX["dateperiod"]] == 202401
    assert row[_IDX["date"]] == date(2024, 1, 15)
    assert row[_IDX["kpn"]] == "KPN_00000001"
    assert abs(row[_IDX["rslpriceusd"]] - 999.99) < 0.01
    assert row[_IDX["is_discounted"]] == 1


def test_coerce_row_structural_null_cost_and_hier() -> None:
    row = _coerce_row(_SAMPLE_ROW)
    assert row[_IDX["current_cost_orders"]] is None
    assert row[_IDX["hier_level4"]] is None
    assert row[_IDX["hier_lev1"]] == "HIER1_00000048"


def test_coerce_row_elasticity_and_percent_columns() -> None:
    row = _coerce_row(_SAMPLE_ROW)
    assert abs(row[_IDX["elasticity_mean"]] - (-3.8665934)) < 1e-6
    assert abs(row[_IDX["hdi_3%_elasticity"]] - (-4.0852504)) < 1e-6


def test_coerce_row_is_discounted_variants() -> None:
    assert _coerce_row({**_SAMPLE_ROW, "is_discounted": "false"})[_IDX["is_discounted"]] == 0
    assert _coerce_row({**_SAMPLE_ROW, "is_discounted": "1"})[_IDX["is_discounted"]] == 1


def test_coerce_row_empty_date_is_none() -> None:
    assert _coerce_row({**_SAMPLE_ROW, "date": ""})[_IDX["date"]] is None


@patch("src.data_loader.loader.get_connection")
@patch("src.data_loader.loader.execute_non_query")
@patch("src.data_loader.loader._insert_batch")
def test_load_csv_truncates_then_inserts(
    mock_insert: MagicMock,
    mock_enq: MagicMock,
    mock_conn: MagicMock,
    tmp_path: Path,
) -> None:
    csv_path = _make_csv(tmp_path, [_SAMPLE_ROW, _SAMPLE_ROW])
    total = load_csv_to_db(csv_path, server="srv", database="db")
    assert total == 2
    # First call must be TRUNCATE
    first_sql = mock_enq.call_args_list[0][0][1]
    assert "TRUNCATE" in first_sql
    mock_insert.assert_called_once()


def test_load_csv_raises_on_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_csv_to_db(tmp_path / "nonexistent.csv", server="s", database="d")

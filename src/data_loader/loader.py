from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from typing import Any

import pyodbc

from src.common.logging import get_logger
from src.common.sql import execute_non_query, get_connection

logger = get_logger(__name__)

# Columns of masked_input_dataset.csv, in the order they are inserted. Names
# mirror the CSV exactly (the CSV is the source of truth) — note `hier_lev1`
# (not hier_level1) and the percent-signed hdi_* elasticity-bound columns.
INPUT_CSV_COLUMNS: list[str] = [
    "dateperiod",
    "date",
    "kpn",
    "invoicenumber",
    "vpareadescription",
    "distysegment",
    "rslpriceusd",
    "quantity",
    "into_stock_price",
    "is_discounted",
    "current_cost_master",
    "current_cost_orders",
    "current_cost_orders_added",
    "current_cost_auth",
    "variablecostabb",
    "hier_lev1",
    "hier_level2",
    "hier_level3",
    "hier_level4",
    "hier_level5",
    "hier_level6",
    "lvl2_3_4_5_kpn",
    "lvl2",
    "lvl3",
    "lvl4",
    "lvl5",
    "elasticity_mean",
    "elasticity_sd",
    "hdi_3%_elasticity",
    "hdi_97%_elasticity",
]

# Float measure columns and string/category columns, used by _coerce_row.
_FLOAT_COLS = frozenset(
    {
        "rslpriceusd",
        "quantity",
        "into_stock_price",
        "current_cost_master",
        "current_cost_orders",
        "current_cost_orders_added",
        "current_cost_auth",
        "variablecostabb",
        "elasticity_mean",
        "elasticity_sd",
        "hdi_3%_elasticity",
        "hdi_97%_elasticity",
    }
)


def _coerce_row(row: dict[str, str]) -> tuple[Any, ...]:
    """Convert a raw CSV row dict to a typed tuple for parameterized INSERT.

    Output order matches INPUT_CSV_COLUMNS / the INSERT column list.
    """

    def _float_or_none(val: str | None) -> float | None:
        stripped = (val or "").strip()
        return float(stripped) if stripped else None

    def _int_or_none(val: str | None) -> int | None:
        stripped = (val or "").strip()
        return int(stripped) if stripped else None

    def _date_or_none(val: str | None) -> date | None:
        stripped = (val or "").strip()
        return date.fromisoformat(stripped) if stripped else None

    def _str_or_none(val: str | None) -> str | None:
        return (val or "").strip() or None

    is_discounted = (
        1 if (row.get("is_discounted") or "").strip().lower() in ("1", "true", "yes") else 0
    )

    values: list[Any] = []
    for col in INPUT_CSV_COLUMNS:
        if col == "dateperiod":
            values.append(_int_or_none(row.get(col)))
        elif col == "date":
            values.append(_date_or_none(row.get(col)))
        elif col == "is_discounted":
            values.append(is_discounted)
        elif col in _FLOAT_COLS:
            values.append(_float_or_none(row.get(col)))
        else:
            values.append(_str_or_none(row.get(col)))
    return tuple(values)


_TRUNCATE_SQL = "TRUNCATE TABLE pricing_transactions"


def _build_insert_sql() -> str:
    # Bracket-quote every column so reserved words ([date]) and percent-signed
    # names ([hdi_3%_elasticity]) are valid identifiers.
    columns = ", ".join(f"[{c}]" for c in INPUT_CSV_COLUMNS)
    placeholders = ", ".join(["?"] * len(INPUT_CSV_COLUMNS))
    return f"INSERT INTO pricing_transactions ({columns}) VALUES ({placeholders})"


_INSERT_SQL = _build_insert_sql()


def load_csv_to_db(
    csv_path: str | Path,
    server: str,
    database: str,
    batch_size: int = 5000,
) -> int:
    """Idempotently load the input CSV into pricing_transactions.

    Strategy: TRUNCATE then batched INSERT.
    Safe to re-run — produces identical state regardless of run count.
    Returns total rows inserted.
    """
    csv_path = Path(csv_path)
    if not csv_path.exists():
        raise FileNotFoundError(f"Input CSV not found: {csv_path}")

    conn = get_connection(server, database)
    logger.info("truncating pricing_transactions before load")
    execute_non_query(conn, _TRUNCATE_SQL)

    total = 0
    batch: list[tuple[Any, ...]] = []

    with csv_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for raw_row in reader:
            batch.append(_coerce_row(raw_row))
            if len(batch) >= batch_size:
                _insert_batch(conn, batch)
                total += len(batch)
                logger.debug("inserted batch", rows_so_far=total)
                batch = []

    if batch:
        _insert_batch(conn, batch)
        total += len(batch)

    conn.close()
    logger.info("csv load complete", total_rows=total)
    return total


def _insert_batch(conn: pyodbc.Connection, batch: list[tuple[Any, ...]]) -> None:
    with conn.cursor() as cur:
        cur.fast_executemany = True
        cur.executemany(_INSERT_SQL, batch)
    conn.commit()

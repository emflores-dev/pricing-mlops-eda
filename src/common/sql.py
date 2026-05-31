from __future__ import annotations

import struct
from typing import Any

import pyodbc
from azure.identity import DefaultAzureCredential


def _get_aad_token(server: str) -> str:
    """Acquire an AAD access token for Azure SQL via DefaultAzureCredential."""
    credential = DefaultAzureCredential()
    token = credential.get_token("https://database.windows.net/.default")
    return token.token


def _token_bytes(token: str) -> bytes:
    """Convert a bearer token string to the byte format pyodbc expects."""
    token_bytes = token.encode("utf-16-le")
    token_struct = struct.pack(f"<I{len(token_bytes)}s", len(token_bytes), token_bytes)
    return token_struct


def get_connection(server: str, database: str) -> pyodbc.Connection:
    """Return an AAD-authenticated pyodbc connection. No password ever touches the wire."""
    driver = "ODBC Driver 18 for SQL Server"
    conn_str = (
        f"Driver={{{driver}}};"
        f"Server={server},1433;"
        f"Database={database};"
        "Encrypt=yes;"
        "TrustServerCertificate=no;"
        "Connection Timeout=30;"
    )
    token = _get_aad_token(server)
    conn = pyodbc.connect(
        conn_str,
        attrs_before={1256: _token_bytes(token)},  # SQL_COPT_SS_ACCESS_TOKEN = 1256
    )
    return conn


def execute_non_query(conn: pyodbc.Connection, sql: str, params: tuple[Any, ...] = ()) -> int:
    """Execute a parameterized non-query statement. Returns rowcount."""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        conn.commit()
        return int(cur.rowcount)


def execute_scalar(conn: pyodbc.Connection, sql: str, params: tuple[Any, ...] = ()) -> Any:
    """Execute a parameterized query and return the first column of the first row."""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
        return row[0] if row else None


def execute_query(
    conn: pyodbc.Connection, sql: str, params: tuple[Any, ...] = ()
) -> list[pyodbc.Row]:
    """Execute a parameterized SELECT. Returns all rows."""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())

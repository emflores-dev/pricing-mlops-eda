from __future__ import annotations

import struct
from unittest.mock import MagicMock

from src.common.sql import (
    _token_bytes,
    execute_non_query,
    execute_query,
    execute_scalar,
)


def _mock_conn_with_cursor() -> tuple[MagicMock, MagicMock]:
    """Build a mock pyodbc connection whose cursor works as a context manager."""
    cur = MagicMock()
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    return conn, cur


def test_token_bytes_has_utf16_length_prefix() -> None:
    token = "abc"
    out = _token_bytes(token)
    expected_payload = token.encode("utf-16-le")
    length = struct.unpack("<I", out[:4])[0]
    assert length == len(expected_payload)
    assert out[4:] == expected_payload


def test_execute_non_query_returns_rowcount_and_commits() -> None:
    conn, cur = _mock_conn_with_cursor()
    cur.rowcount = 7
    result = execute_non_query(conn, "UPDATE t SET x = ?", (1,))
    assert result == 7
    cur.execute.assert_called_once_with("UPDATE t SET x = ?", (1,))
    conn.commit.assert_called_once()


def test_execute_scalar_returns_first_column() -> None:
    conn, cur = _mock_conn_with_cursor()
    cur.fetchone.return_value = (42, "ignored")
    assert execute_scalar(conn, "SELECT count(*) FROM t") == 42


def test_execute_scalar_returns_none_when_no_row() -> None:
    conn, cur = _mock_conn_with_cursor()
    cur.fetchone.return_value = None
    assert execute_scalar(conn, "SELECT x FROM t WHERE 1=0") is None


def test_execute_query_returns_all_rows() -> None:
    conn, cur = _mock_conn_with_cursor()
    cur.fetchall.return_value = [(1,), (2,)]
    assert execute_query(conn, "SELECT x FROM t") == [(1,), (2,)]

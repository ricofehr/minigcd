"""DuckDB adapter backing BigQuery, so ``jobs.query`` runs real SQL rather than a stub.

Two hard rules here, because the SQL that reaches this module comes straight off the wire:

* identifiers are quoted through :func:`quote_identifier`, never interpolated raw;
* the connection runs with external access disabled, so ``read_text``, ``COPY … TO`` and
  ``INSTALL httpfs`` cannot turn a query endpoint into arbitrary file access or an SSRF
  primitive.
"""

from __future__ import annotations

import threading
from typing import Any

from ..application.sql import MAX_RESULT_ROWS, quote_identifier
from ..domain.errors import InvalidArgument

BIGQUERY_TO_DUCKDB = {
    "STRING": "VARCHAR",
    "BYTES": "BLOB",
    "INTEGER": "BIGINT",
    "INT64": "BIGINT",
    "FLOAT": "DOUBLE",
    "FLOAT64": "DOUBLE",
    "NUMERIC": "DECIMAL(38,9)",
    "BOOLEAN": "BOOLEAN",
    "BOOL": "BOOLEAN",
    "TIMESTAMP": "TIMESTAMP",
    "DATE": "DATE",
    "TIME": "TIME",
    "DATETIME": "TIMESTAMP",
    "JSON": "JSON",
}

SANDBOX_SETTINGS = {"enable_external_access": False}
"""Blocks filesystem and network access from user-supplied SQL."""


class DuckDbEngine:
    """One in-process database; BigQuery datasets map to DuckDB schemas."""

    def __init__(self, database: str = ":memory:"):
        import duckdb

        self._connection = duckdb.connect(database, config=SANDBOX_SETTINGS)
        self._lock = threading.RLock()

    def create_namespace(self, namespace: str) -> None:
        with self._lock:
            self._connection.execute(f"CREATE SCHEMA IF NOT EXISTS {quote_identifier(namespace)}")

    def drop_namespace(self, namespace: str) -> None:
        with self._lock:
            self._connection.execute(f"DROP SCHEMA IF EXISTS {quote_identifier(namespace)} CASCADE")

    def create_table(self, table: str, columns: list[tuple[str, str]]) -> None:
        if not columns:
            columns = [("_placeholder", "STRING")]
        declarations = ", ".join(
            f"{quote_identifier(name)} {BIGQUERY_TO_DUCKDB.get(bq_type.upper(), 'VARCHAR')}"
            for name, bq_type in columns
        )
        with self._lock:
            self._connection.execute(f"CREATE OR REPLACE TABLE {table} ({declarations})")

    def drop_table(self, table: str) -> None:
        with self._lock:
            self._connection.execute(f"DROP TABLE IF EXISTS {table}")

    def insert(self, table: str, rows: list[dict[str, Any]]) -> int:
        if not rows:
            return 0
        with self._lock:
            described = self._connection.execute(f"DESCRIBE {table}").fetchall()
            column_names = [row[0] for row in described]
            placeholders = ", ".join("?" for _ in column_names)
            values = [tuple(row.get(name) for name in column_names) for row in rows]
            self._connection.executemany(f"INSERT INTO {table} VALUES ({placeholders})", values)
        return len(rows)

    def execute(self, sql: str, max_rows: int = MAX_RESULT_ROWS) -> tuple[list[str], list[tuple]]:
        import duckdb

        with self._lock:
            try:
                cursor = self._connection.execute(sql)
                rows = cursor.fetchmany(max_rows)
                columns = [description[0] for description in cursor.description or []]
            except duckdb.Error as error:
                raise InvalidArgument(f"Query failed: {error}") from error
        return columns, rows

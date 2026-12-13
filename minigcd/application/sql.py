"""SQL identifier rules shared by the BigQuery use cases and the engine adapter.

Lives in the application layer so the use cases can build qualified names without importing
an adapter; the DuckDB adapter reads it inward, which is the allowed direction.
"""

from __future__ import annotations

MAX_RESULT_ROWS = 100_000
"""Ceiling on rows materialised for one query, so a ``range(1e9)`` cannot exhaust memory."""


def quote_identifier(name: str) -> str:
    """Quote a SQL identifier, doubling embedded quotes so it cannot break out."""
    return '"{}"'.format(name.replace('"', '""'))

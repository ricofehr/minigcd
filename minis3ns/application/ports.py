"""Ports the use cases depend on. Adapters live in ``minis3ns.infrastructure``."""

from __future__ import annotations

from typing import Any, Iterator, Protocol


class Clock(Protocol):
    def now_rfc3339(self) -> str: ...

    def rfc3339_in(self, seconds: int) -> str: ...

    def now_epoch_millis(self) -> int: ...


class IdGenerator(Protocol):
    def next_id(self, prefix: str = "") -> str: ...


class StateStore(Protocol):
    """A namespaced key/value store holding every control-plane resource.

    Collections are flat and keyed by full resource name, which keeps prefix listing —
    the operation every GCP ``list`` method needs — a single scan.
    """

    def put(self, collection: str, key: str, value: dict[str, Any]) -> dict[str, Any]: ...

    def get(self, collection: str, key: str) -> dict[str, Any] | None: ...

    def delete(self, collection: str, key: str) -> bool: ...

    def scan(self, collection: str, prefix: str = "") -> Iterator[tuple[str, dict[str, Any]]]: ...

    def clear(self) -> None: ...


class ObjectStore(Protocol):
    """Bulk payload storage for Cloud Storage objects."""

    def write(self, key: str, data: bytes) -> None: ...

    def read(self, key: str) -> bytes: ...

    def remove(self, key: str) -> None: ...

    def exists(self, key: str) -> bool: ...


class SqlEngine(Protocol):
    """Executes BigQuery SQL. Backed by DuckDB."""

    def execute(self, sql: str) -> tuple[list[str], list[tuple[Any, ...]]]: ...

    def create_table(self, table: str, columns: list[tuple[str, str]]) -> None: ...

    def insert(self, table: str, rows: list[dict[str, Any]]) -> int: ...

    def drop_table(self, table: str) -> None: ...

    def create_namespace(self, namespace: str) -> None: ...

    def drop_namespace(self, namespace: str) -> None: ...


class PushDelivery(Protocol):
    """Delivers Pub/Sub push messages to a subscriber endpoint."""

    async def deliver(self, endpoint: str, payload: dict[str, Any]) -> bool: ...

"""Lakehouse for Apache Iceberg (BigLake) v1 — catalogs, databases and tables.

S3NS lists this as "Lakehouse"; the API, client libraries and IAM names all still say BigLake,
so the endpoint is ``biglake.s3nsapis.fr``. It is a metastore, not a query engine: a table here
records where the Iceberg or Hive metadata lives, and BigQuery — which minis3ns runs on
DuckDB — is what reads it.
"""

from __future__ import annotations

from typing import Any

from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ..payload import as_dict, as_str
from .base import ServiceDeps

CATALOGS = "biglake_catalogs"
DATABASES = "biglake_databases"
TABLES = "biglake_tables"

HIVE = "HIVE"


class BigLakeService:
    """Use cases for biglake.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    # --- catalogs -----------------------------------------------------------------------

    def create_catalog(
        self, project_id: str, location: str, catalog_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        del payload
        self.deps.parity.check_location(location)
        if not catalog_id:
            raise InvalidArgument("Query parameter 'catalogId' is required.")
        name = f"projects/{project_id}/locations/{location}/catalogs/{catalog_id}"
        if self.deps.store.get(CATALOGS, name) is not None:
            raise AlreadyExists(f"Catalog {name!r} already exists.")
        now = self.deps.clock.now_rfc3339()
        catalog = {"name": name, "createTime": now, "updateTime": now}
        self.deps.store.put(CATALOGS, name, catalog)
        return catalog

    def get_catalog(self, name: str) -> dict[str, Any]:
        catalog = self.deps.store.get(CATALOGS, name)
        if catalog is None:
            raise NotFound(f"Catalog {name!r} not found.")
        return catalog

    def list_catalogs(self, parent: str) -> dict[str, Any]:
        return {
            "catalogs": [
                catalog for _, catalog in self.deps.store.scan(CATALOGS, f"{parent}/catalogs/")
            ]
        }

    def delete_catalog(self, name: str) -> dict[str, Any]:
        catalog = self.get_catalog(name)
        self.deps.store.delete(CATALOGS, name)
        for collection in (DATABASES, TABLES):
            for key, _ in list(self.deps.store.scan(collection, f"{name}/")):
                self.deps.store.delete(collection, key)
        return {**catalog, "deleteTime": self.deps.clock.now_rfc3339()}

    # --- databases ----------------------------------------------------------------------

    def create_database(
        self, parent: str, database_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_catalog(parent)
        if not database_id:
            raise InvalidArgument("Query parameter 'databaseId' is required.")
        name = f"{parent}/databases/{database_id}"
        if self.deps.store.get(DATABASES, name) is not None:
            raise AlreadyExists(f"Database {name!r} already exists.")
        now = self.deps.clock.now_rfc3339()
        database = {
            "name": name,
            "type": as_str(payload, "type", HIVE),
            "hiveOptions": self._hive_options(payload),
            "createTime": now,
            "updateTime": now,
        }
        self.deps.store.put(DATABASES, name, database)
        return database

    def get_database(self, name: str) -> dict[str, Any]:
        database = self.deps.store.get(DATABASES, name)
        if database is None:
            raise NotFound(f"Database {name!r} not found.")
        return database

    def list_databases(self, parent: str) -> dict[str, Any]:
        return {
            "databases": [
                database for _, database in self.deps.store.scan(DATABASES, f"{parent}/databases/")
            ]
        }

    def patch_database(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        database = self.get_database(name)
        if "hiveOptions" in payload:
            database["hiveOptions"] = self._hive_options(payload)
        database["updateTime"] = self.deps.clock.now_rfc3339()
        self.deps.store.put(DATABASES, name, database)
        return database

    def delete_database(self, name: str) -> dict[str, Any]:
        database = self.get_database(name)
        self.deps.store.delete(DATABASES, name)
        for key, _ in list(self.deps.store.scan(TABLES, f"{name}/")):
            self.deps.store.delete(TABLES, key)
        return {**database, "deleteTime": self.deps.clock.now_rfc3339()}

    # --- tables -------------------------------------------------------------------------

    def create_table(self, parent: str, table_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.get_database(parent)
        if not table_id:
            raise InvalidArgument("Query parameter 'tableId' is required.")
        name = f"{parent}/tables/{table_id}"
        if self.deps.store.get(TABLES, name) is not None:
            raise AlreadyExists(f"Table {name!r} already exists.")
        now = self.deps.clock.now_rfc3339()
        table = {
            "name": name,
            "type": as_str(payload, "type", HIVE),
            "hiveOptions": self._hive_options(payload),
            "createTime": now,
            "updateTime": now,
            "etag": self.deps.ids.next_id()[:16],
        }
        self.deps.store.put(TABLES, name, table)
        return table

    def get_table(self, name: str) -> dict[str, Any]:
        table = self.deps.store.get(TABLES, name)
        if table is None:
            raise NotFound(f"Table {name!r} not found.")
        return table

    def list_tables(self, parent: str) -> dict[str, Any]:
        return {"tables": [table for _, table in self.deps.store.scan(TABLES, f"{parent}/tables/")]}

    def patch_table(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        table = self.get_table(name)
        if "hiveOptions" in payload:
            table["hiveOptions"] = self._hive_options(payload)
        table["updateTime"] = self.deps.clock.now_rfc3339()
        table["etag"] = self.deps.ids.next_id()[:16]
        self.deps.store.put(TABLES, name, table)
        return table

    def rename_table(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        table = self.get_table(name)
        new_name = as_str(payload, "newName")
        if not new_name:
            raise InvalidArgument("Field 'newName' is required.")
        if self.deps.store.get(TABLES, new_name) is not None:
            raise AlreadyExists(f"Table {new_name!r} already exists.")
        self.deps.store.delete(TABLES, name)
        renamed = {**table, "name": new_name, "updateTime": self.deps.clock.now_rfc3339()}
        self.deps.store.put(TABLES, new_name, renamed)
        return renamed

    def delete_table(self, name: str) -> dict[str, Any]:
        table = self.get_table(name)
        self.deps.store.delete(TABLES, name)
        return {**table, "deleteTime": self.deps.clock.now_rfc3339()}

    def _hive_options(self, payload: dict[str, Any]) -> dict[str, Any]:
        options = as_dict(payload, "hiveOptions")
        result = {
            "parameters": as_dict(options, "parameters"),
            "tableType": as_str(options, "tableType", "EXTERNAL_TABLE"),
        }
        if options.get("storageDescriptor"):
            result["storageDescriptor"] = options["storageDescriptor"]
        if options.get("locationUri"):
            result["locationUri"] = as_str(options, "locationUri")
        return result

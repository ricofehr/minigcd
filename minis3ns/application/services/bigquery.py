"""BigQuery v2, executed on DuckDB so queries return real results rather than a stub.

A BigQuery dataset maps to a DuckDB schema named ``<project>__<dataset>``. The project has
to be part of the schema name: two projects may each own a ``sales.orders``, and collapsing
them onto one DuckDB schema would let one project silently overwrite the other's table.

Query text is rewritten from BigQuery's ``project.dataset.table`` (usually backquoted,
always so on S3NS since project ids contain a colon) into that schema-qualified form.
"""

from __future__ import annotations

import re
from typing import Any

from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ...domain.names import validate_bigquery_id
from ...domain.universe import strip_project_prefix
from ..ports import SqlEngine
from ..sql import MAX_RESULT_ROWS, quote_identifier
from .base import IamPolicyMixin, ServiceDeps

DATASETS = "bq_datasets"
TABLES = "bq_tables"
JOBS = "bq_jobs"

_BACKQUOTED = re.compile(r"`([^`]+)`")


class BigQueryService(IamPolicyMixin):
    def __init__(self, deps: ServiceDeps, sql: SqlEngine):
        self.deps = deps
        self.sql = sql

    # --- datasets -----------------------------------------------------------------------
    def create_dataset(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        reference = payload.get("datasetReference", {})
        dataset_id = reference.get("datasetId")
        if not dataset_id:
            raise InvalidArgument("Field 'datasetReference.datasetId' is required.")
        validate_bigquery_id("dataset", dataset_id)

        location = payload.get("location", self.deps.universe.region)
        self.deps.parity.check_location(location)

        key = self._dataset_key(project_id, dataset_id)
        if self.deps.store.get(DATASETS, key) is not None:
            raise AlreadyExists(f"Already Exists: Dataset {project_id}:{dataset_id}")

        now = str(self.deps.clock.now_epoch_millis())
        dataset = {
            "kind": "bigquery#dataset",
            "id": f"{project_id}:{dataset_id}",
            "datasetReference": {"projectId": project_id, "datasetId": dataset_id},
            "location": location.upper(),
            "friendlyName": payload.get("friendlyName", ""),
            "description": payload.get("description", ""),
            "labels": payload.get("labels", {}),
            "creationTime": now,
            "lastModifiedTime": now,
            "etag": self.deps.ids.next_id()[:8],
            "selfLink": self._link(f"projects/{project_id}/datasets/{dataset_id}"),
        }
        self.deps.store.put(DATASETS, key, dataset)
        self.sql.create_namespace(schema_name(project_id, dataset_id))
        return dataset

    def get_dataset(self, project_id: str, dataset_id: str) -> dict[str, Any]:
        dataset = self.deps.store.get(DATASETS, self._dataset_key(project_id, dataset_id))
        if dataset is None:
            raise NotFound(f"Not found: Dataset {project_id}:{dataset_id}")
        return dataset

    def list_datasets(self, project_id: str) -> list[dict[str, Any]]:
        return [dataset for _, dataset in self.deps.store.scan(DATASETS, f"{project_id}/")]

    def update_dataset(
        self, project_id: str, dataset_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        dataset = self.get_dataset(project_id, dataset_id)
        for field in ("friendlyName", "description", "labels", "defaultTableExpirationMs"):
            if field in payload:
                dataset[field] = payload[field]
        dataset["lastModifiedTime"] = str(self.deps.clock.now_epoch_millis())
        self.deps.store.put(DATASETS, self._dataset_key(project_id, dataset_id), dataset)
        return dataset

    def delete_dataset(self, project_id: str, dataset_id: str, delete_contents: bool) -> None:
        self.get_dataset(project_id, dataset_id)
        tables = self.list_tables(project_id, dataset_id)
        if tables and not delete_contents:
            raise InvalidArgument(
                f"Dataset {project_id}:{dataset_id} is still in use; "
                "pass deleteContents=true to delete it and its tables."
            )
        for table in tables:
            self.deps.store.delete(
                TABLES, self._table_key(project_id, dataset_id, table["tableReference"]["tableId"])
            )
        self.deps.store.delete(DATASETS, self._dataset_key(project_id, dataset_id))
        self.sql.drop_namespace(schema_name(project_id, dataset_id))

    # --- tables -------------------------------------------------------------------------
    def create_table(
        self, project_id: str, dataset_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_dataset(project_id, dataset_id)
        reference = payload.get("tableReference", {})
        table_id = reference.get("tableId")
        if not table_id:
            raise InvalidArgument("Field 'tableReference.tableId' is required.")
        validate_bigquery_id("table", table_id)

        key = self._table_key(project_id, dataset_id, table_id)
        if self.deps.store.get(TABLES, key) is not None:
            raise AlreadyExists(f"Already Exists: Table {project_id}:{dataset_id}.{table_id}")

        schema = payload.get("schema", {"fields": []})
        now = str(self.deps.clock.now_epoch_millis())
        table = {
            "kind": "bigquery#table",
            "id": f"{project_id}:{dataset_id}.{table_id}",
            "tableReference": {
                "projectId": project_id,
                "datasetId": dataset_id,
                "tableId": table_id,
            },
            "schema": schema,
            "type": payload.get("type", "TABLE"),
            "location": self.deps.universe.region.upper(),
            "numRows": "0",
            "numBytes": "0",
            "creationTime": now,
            "lastModifiedTime": now,
            "etag": self.deps.ids.next_id()[:8],
            "selfLink": self._link(
                f"projects/{project_id}/datasets/{dataset_id}/tables/{table_id}"
            ),
        }
        self.deps.store.put(TABLES, key, table)
        self.sql.create_table(
            self._qualified(project_id, dataset_id, table_id),
            [(field["name"], field.get("type", "STRING")) for field in schema.get("fields", [])],
        )
        return table

    def get_table(self, project_id: str, dataset_id: str, table_id: str) -> dict[str, Any]:
        table = self.deps.store.get(TABLES, self._table_key(project_id, dataset_id, table_id))
        if table is None:
            raise NotFound(f"Not found: Table {project_id}:{dataset_id}.{table_id}")
        return table

    def list_tables(self, project_id: str, dataset_id: str) -> list[dict[str, Any]]:
        return [table for _, table in self.deps.store.scan(TABLES, f"{project_id}/{dataset_id}/")]

    def delete_table(self, project_id: str, dataset_id: str, table_id: str) -> None:
        self.get_table(project_id, dataset_id, table_id)
        self.deps.store.delete(TABLES, self._table_key(project_id, dataset_id, table_id))
        self.sql.drop_table(self._qualified(project_id, dataset_id, table_id))

    def insert_all(
        self, project_id: str, dataset_id: str, table_id: str, rows: list[dict[str, Any]]
    ) -> dict[str, Any]:
        table = self.get_table(project_id, dataset_id, table_id)
        payloads = [row.get("json", row) for row in rows]
        inserted = self.sql.insert(self._qualified(project_id, dataset_id, table_id), payloads)
        table["numRows"] = str(int(table["numRows"]) + inserted)
        self.deps.store.put(TABLES, self._table_key(project_id, dataset_id, table_id), table)
        return {"kind": "bigquery#tableDataInsertAllResponse"}

    # --- jobs ---------------------------------------------------------------------------
    def run_query(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        query = payload.get("query")
        if not query:
            raise InvalidArgument("Field 'query' is required.")

        job_id = payload.get("jobId") or self.deps.ids.next_id("job_")
        columns, rows = self.sql.execute(
            translate_query(query, project_id), max_rows=_max_rows(payload)
        )
        result = {
            "kind": "bigquery#queryResponse",
            "schema": {
                "fields": [
                    {"name": column, "type": "STRING", "mode": "NULLABLE"} for column in columns
                ]
            },
            "jobReference": {
                "projectId": project_id,
                "jobId": job_id,
                "location": "U-FRANCE-EAST1",
            },
            "totalRows": str(len(rows)),
            "rows": [{"f": [{"v": _stringify(value)} for value in row]} for row in rows],
            "totalBytesProcessed": "0",
            "jobComplete": True,
            "cacheHit": False,
        }
        self.deps.store.put(JOBS, f"{project_id}/{job_id}", {"query": query, "result": result})
        return result

    def insert_job(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        configuration = payload.get("configuration", {})
        query_config = configuration.get("query", {})
        job_id = payload.get("jobReference", {}).get("jobId") or self.deps.ids.next_id("job_")

        if not query_config:
            raise InvalidArgument("Only query jobs are supported by minis3ns.")
        self.run_query(project_id, {"query": query_config.get("query", ""), "jobId": job_id})
        return self.get_job(project_id, job_id)

    def get_job(self, project_id: str, job_id: str) -> dict[str, Any]:
        job = self.deps.store.get(JOBS, f"{project_id}/{job_id}")
        if job is None:
            raise NotFound(f"Not found: Job {project_id}:{job_id}")
        return {
            "kind": "bigquery#job",
            "id": f"{project_id}:{job_id}",
            "jobReference": {
                "projectId": project_id,
                "jobId": job_id,
                "location": "U-FRANCE-EAST1",
            },
            "configuration": {"query": {"query": job["query"]}, "jobType": "QUERY"},
            "status": {"state": "DONE"},
            "statistics": {"creationTime": str(self.deps.clock.now_epoch_millis())},
        }

    def get_query_results(self, project_id: str, job_id: str) -> dict[str, Any]:
        job = self.deps.store.get(JOBS, f"{project_id}/{job_id}")
        if job is None:
            raise NotFound(f"Not found: Job {project_id}:{job_id}")
        results = dict(job["result"])
        results["kind"] = "bigquery#getQueryResultsResponse"
        return results

    # --- helpers ------------------------------------------------------------------------
    def _dataset_key(self, project_id: str, dataset_id: str) -> str:
        return f"{project_id}/{dataset_id}"

    def _table_key(self, project_id: str, dataset_id: str, table_id: str) -> str:
        return f"{project_id}/{dataset_id}/{table_id}"

    def _qualified(self, project_id: str, dataset_id: str, table_id: str) -> str:
        schema = quote_identifier(schema_name(project_id, dataset_id))
        return f"{schema}.{quote_identifier(table_id)}"

    def _link(self, path: str) -> str:
        return self.deps.link_for("bigquery", f"/bigquery/v2/{path}")


def schema_name(project_id: str, dataset_id: str) -> str:
    """DuckDB schema for a dataset. Includes the project so two projects cannot collide."""
    return f"{strip_project_prefix(project_id)}__{dataset_id}"


def translate_query(query: str, default_project: str) -> str:
    """Rewrite BigQuery table references into the DuckDB schema layout.

    ```s3ns:demo.sales.orders``` becomes ``"demo__sales"."orders"``; a two-part
    ```sales.orders``` is resolved against the project the query was submitted to.
    """

    def rewrite(match: re.Match[str]) -> str:
        parts = match.group(1).split(".")
        if len(parts) >= 3:
            project, dataset, table = ".".join(parts[:-2]), parts[-2], parts[-1]
        elif len(parts) == 2:
            project, dataset, table = default_project, parts[0], parts[1]
        else:
            return quote_identifier(parts[0])
        return f"{quote_identifier(schema_name(project, dataset))}.{quote_identifier(table)}"

    return _BACKQUOTED.sub(rewrite, query)


def _max_rows(payload: dict[str, Any]) -> int:
    """Honour ``maxResults``, and cap it so one request cannot materialise a huge result."""
    requested = payload.get("maxResults")
    if isinstance(requested, int) and requested > 0:
        return min(requested, MAX_RESULT_ROWS)
    return MAX_RESULT_ROWS


def _stringify(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)

"""BigQuery on DuckDB: datasets, tables, inserts and real query execution."""

from __future__ import annotations

from pathlib import Path

import pytest

from minis3ns.application.services.bigquery import translate_query

from .conftest import PROJECT

DATASETS = f"/bigquery/v2/projects/{PROJECT}/datasets"


@pytest.fixture
def dataset(client) -> str:
    response = client.post(DATASETS, json={"datasetReference": {"datasetId": "sales"}})
    assert response.status_code == 200
    return "sales"


@pytest.fixture
def table(client, dataset) -> str:
    response = client.post(
        f"{DATASETS}/{dataset}/tables",
        json={
            "tableReference": {"tableId": "orders"},
            "schema": {
                "fields": [
                    {"name": "id", "type": "INTEGER"},
                    {"name": "item", "type": "STRING"},
                    {"name": "price", "type": "FLOAT"},
                ]
            },
        },
    )
    assert response.status_code == 200
    return "orders"


class TestDatasets:
    def test_create_uses_the_s3ns_region(self, client, dataset):
        body = client.get(f"{DATASETS}/{dataset}").json()
        assert body["location"] == "U-FRANCE-EAST1"
        assert body["id"] == f"{PROJECT}:sales"

    def test_multi_region_dataset_is_rejected(self, client):
        response = client.post(
            DATASETS, json={"datasetReference": {"datasetId": "eu"}, "location": "EU"}
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "single-region"

    def test_dataset_id_is_required(self, client):
        assert client.post(DATASETS, json={}).status_code == 400

    def test_duplicate_conflicts(self, client, dataset):
        response = client.post(DATASETS, json={"datasetReference": {"datasetId": dataset}})
        assert response.status_code == 409

    def test_list(self, client, dataset):
        del dataset
        body = client.get(DATASETS).json()
        assert [item["datasetReference"]["datasetId"] for item in body["datasets"]] == ["sales"]

    def test_patch(self, client, dataset):
        body = client.patch(f"{DATASETS}/{dataset}", json={"description": "orders data"}).json()
        assert body["description"] == "orders data"

    def test_delete_refuses_a_populated_dataset_without_delete_contents(self, client, table):
        del table
        response = client.delete(f"{DATASETS}/sales")
        assert response.status_code == 400
        assert "deleteContents" in response.json()["error"]["message"]

    def test_delete_with_contents(self, client, table):
        del table
        assert client.delete(f"{DATASETS}/sales?deleteContents=true").status_code == 204
        assert client.get(f"{DATASETS}/sales").status_code == 404


class TestTables:
    def test_create_and_get(self, client, table):
        body = client.get(f"{DATASETS}/sales/tables/{table}").json()
        assert body["tableReference"]["tableId"] == "orders"
        assert body["numRows"] == "0"

    def test_create_in_an_unknown_dataset(self, client):
        response = client.post(
            f"{DATASETS}/absent/tables", json={"tableReference": {"tableId": "t"}}
        )
        assert response.status_code == 404

    def test_list(self, client, table):
        body = client.get(f"{DATASETS}/sales/tables").json()
        assert body["totalItems"] == 1
        assert body["tables"][0]["tableReference"]["tableId"] == table

    def test_delete(self, client, table):
        assert client.delete(f"{DATASETS}/sales/tables/{table}").status_code == 204
        assert client.get(f"{DATASETS}/sales/tables/{table}").status_code == 404


class TestQueries:
    def test_insert_all_then_query_returns_real_rows(self, client, table):
        del table
        inserted = client.post(
            f"{DATASETS}/sales/tables/orders/insertAll",
            json={
                "rows": [
                    {"json": {"id": 1, "item": "chair", "price": 49.5}},
                    {"json": {"id": 2, "item": "desk", "price": 199.0}},
                ]
            },
        )
        assert inserted.status_code == 200
        assert client.get(f"{DATASETS}/sales/tables/orders").json()["numRows"] == "2"

        response = client.post(
            f"/bigquery/v2/projects/{PROJECT}/queries",
            json={"query": f"SELECT item FROM `{PROJECT}.sales.orders` ORDER BY id"},
        )
        body = response.json()
        assert body["jobComplete"] is True
        assert body["totalRows"] == "2"
        assert [row["f"][0]["v"] for row in body["rows"]] == ["chair", "desk"]

    def test_aggregation_runs_in_duckdb(self, client, table):
        del table
        client.post(
            f"{DATASETS}/sales/tables/orders/insertAll",
            json={
                "rows": [
                    {"json": {"id": 1, "item": "a", "price": 10.0}},
                    {"json": {"id": 2, "item": "b", "price": 32.5}},
                ]
            },
        )
        body = client.post(
            f"/bigquery/v2/projects/{PROJECT}/queries",
            json={"query": f"SELECT SUM(price) AS total FROM `{PROJECT}.sales.orders`"},
        ).json()
        assert body["rows"][0]["f"][0]["v"] == "42.5"

    def test_query_is_required(self, client):
        assert client.post(f"/bigquery/v2/projects/{PROJECT}/queries", json={}).status_code == 400

    def test_invalid_sql_is_reported_as_invalid_argument(self, client, table):
        del table
        response = client.post(
            f"/bigquery/v2/projects/{PROJECT}/queries", json={"query": "SELECT FROM WHERE"}
        )
        assert response.status_code == 400
        assert response.json()["error"]["status"] == "INVALID_ARGUMENT"

    def test_get_query_results_replays_the_job(self, client, table):
        del table
        job = client.post(
            f"/bigquery/v2/projects/{PROJECT}/queries",
            json={"query": f"SELECT 1 FROM `{PROJECT}.sales.orders`", "jobId": "job-1"},
        ).json()
        assert job["jobReference"]["jobId"] == "job-1"
        replayed = client.get(f"/bigquery/v2/projects/{PROJECT}/queries/job-1").json()
        assert replayed["kind"] == "bigquery#getQueryResultsResponse"

    def test_insert_job_creates_a_completed_query_job(self, client, table):
        del table
        body = client.post(
            f"/bigquery/v2/projects/{PROJECT}/jobs",
            json={
                "jobReference": {"jobId": "job-2"},
                "configuration": {"query": {"query": f"SELECT 1 FROM `{PROJECT}.sales.orders`"}},
            },
        ).json()
        assert body["status"]["state"] == "DONE"
        assert (
            client.get(f"/bigquery/v2/projects/{PROJECT}/jobs/job-2").json()["id"].endswith("job-2")
        )

    def test_non_query_jobs_are_refused(self, client):
        response = client.post(
            f"/bigquery/v2/projects/{PROJECT}/jobs", json={"configuration": {"load": {}}}
        )
        assert response.status_code == 400

    def test_unknown_job(self, client):
        assert client.get(f"/bigquery/v2/projects/{PROJECT}/jobs/absent").status_code == 404


class TestQueryTranslation:
    @pytest.mark.parametrize(
        ("query", "expected"),
        [
            (
                "SELECT * FROM `s3ns:demo-project.sales.orders`",
                'SELECT * FROM "demo-project__sales"."orders"',
            ),
            (
                "SELECT * FROM `other-proj.sales.orders`",
                'SELECT * FROM "other-proj__sales"."orders"',
            ),
            ("SELECT * FROM `sales.orders`", 'SELECT * FROM "demo-project__sales"."orders"'),
            ("SELECT * FROM `orders`", 'SELECT * FROM "orders"'),
            ("SELECT * FROM sales.orders", "SELECT * FROM sales.orders"),
        ],
    )
    def test_table_references_are_rewritten_for_duckdb(self, query, expected):
        assert translate_query(query, PROJECT) == expected

    def test_identifier_quotes_cannot_break_out(self):
        """Defence in depth behind the id validation: embedded quotes are doubled."""
        rewritten = translate_query('SELECT * FROM `s3ns:demo-project.a".b`', PROJECT)
        assert rewritten == 'SELECT * FROM "demo-project__a"""."b"'


class TestSqlInjection:
    """Dataset and table ids reach DuckDB DDL, so they are validated, not just quoted."""

    @pytest.mark.parametrize(
        "dataset_id",
        [
            "ok\"; COPY (SELECT 42) TO '/tmp/minis3ns-pwned.csv'; --",
            "has-a-dash",
            "has space",
            'quote"inside',
        ],
    )
    def test_hostile_dataset_ids_are_rejected(self, client, dataset_id):
        response = client.post(DATASETS, json={"datasetReference": {"datasetId": dataset_id}})
        assert response.status_code == 400
        assert response.json()["error"]["status"] == "INVALID_ARGUMENT"

    def test_hostile_table_ids_are_rejected(self, client, dataset):
        response = client.post(
            f"{DATASETS}/{dataset}/tables",
            json={"tableReference": {"tableId": 'x"; DROP SCHEMA sales; --'}},
        )
        assert response.status_code == 400

    def test_queries_cannot_reach_the_filesystem(self, client, table):
        """DuckDB runs with external access disabled, so SQL cannot read or write files."""
        del table
        for query in (
            "SELECT content FROM read_text('/etc/hosts')",
            "COPY (SELECT 1) TO '/tmp/minis3ns-should-not-exist.csv'",
            "INSTALL httpfs",
        ):
            response = client.post(
                f"/bigquery/v2/projects/{PROJECT}/queries", json={"query": query}
            )
            assert response.status_code == 400, query
        assert not Path("/tmp/minis3ns-should-not-exist.csv").exists()

    def test_result_size_is_capped(self, client, table):
        del table
        body = client.post(
            f"/bigquery/v2/projects/{PROJECT}/queries",
            json={"query": "SELECT range AS r FROM range(500000)", "maxResults": 5},
        ).json()
        assert len(body["rows"]) == 5


class TestProjectIsolation:
    def test_two_projects_may_own_the_same_dataset_and_table(self, client):
        """Schemas are namespaced per project; collapsing them let one project clobber another."""
        other = "s3ns:other-project"
        for project in (PROJECT, other):
            base = f"/bigquery/v2/projects/{project}/datasets"
            client.post(base, json={"datasetReference": {"datasetId": "sales"}})
            client.post(
                f"{base}/sales/tables",
                json={
                    "tableReference": {"tableId": "orders"},
                    "schema": {"fields": [{"name": "owner", "type": "STRING"}]},
                },
            )
            client.post(
                f"{base}/sales/tables/orders/insertAll",
                json={"rows": [{"json": {"owner": project}}]},
            )

        for project in (PROJECT, other):
            body = client.post(
                f"/bigquery/v2/projects/{project}/queries",
                json={"query": f"SELECT owner FROM `{project}.sales.orders`"},
            ).json()
            assert [row["f"][0]["v"] for row in body["rows"]] == [project]

    def test_dropping_one_project_dataset_leaves_the_other_queryable(self, client):
        other = "s3ns:other-project"
        for project in (PROJECT, other):
            base = f"/bigquery/v2/projects/{project}/datasets"
            client.post(base, json={"datasetReference": {"datasetId": "sales"}})
            client.post(
                f"{base}/sales/tables",
                json={
                    "tableReference": {"tableId": "orders"},
                    "schema": {"fields": [{"name": "owner", "type": "STRING"}]},
                },
            )

        client.delete(f"/bigquery/v2/projects/{PROJECT}/datasets/sales?deleteContents=true")
        response = client.post(
            f"/bigquery/v2/projects/{other}/queries",
            json={"query": f"SELECT owner FROM `{other}.sales.orders`"},
        )
        assert response.status_code == 200

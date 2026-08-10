# BigQuery

> **Endpoint** `bigquery.s3nsapis.fr` · **Version** `v2` · **Local root** `/bigquery/v2/`
> **Terraform** `big_query_custom_endpoint` · **gcloud** `api_endpoint_overrides/bigquery`

## What it is

BigQuery is the serverless data warehouse: datasets hold tables, and queries run against them
without any cluster to manage.

## On Cloud de Confiance

- **Single region.** No cross-region replication, no failover, no multi-region datasets.
- **Unavailable APIs and features:** Dataform, the Migration API, Analytics Hub (BigQuery
  sharing), the Data Transfer API, and BigQuery Omni — so no AWS or Azure connections.
- **Analysis features removed:** saved queries, notebooks, scheduled queries, Gemini in
  BigQuery, and public datasets.
- **BigQuery ML supports internal models only.**
- **Security features removed:** data masking and column-level access control are unavailable;
  customer-managed encryption keys require manual provisioning; Cloud Asset Inventory
  integration is unsupported.
- Committed use discounts are unavailable.

Source: <https://documentation.s3ns.fr/bigquery/docs/tpc-differences>

## In minis3ns

Datasets, tables, `insertAll` and jobs — and **queries actually run**, on DuckDB. That is the
distinguishing feature of this service in the emulator: `SELECT` returns real rows computed
from the rows you inserted, rather than a canned response, so a test can assert on results and
catch a wrong `GROUP BY`.

Each dataset maps to a DuckDB schema named `<project>__<dataset>`, with the `s3ns:` prefix
stripped from the project; collapsing them would let one project overwrite another's tables.

DuckDB is not BigQuery: dialect differences will show up in complex SQL, and BigQuery-specific
constructs are not supported. Treat it as "the query ran and the arithmetic is right", not
"this SQL is portable".

**The SQL is sandboxed**, because it would be dangerous even locally. DuckDB runs with
`enable_external_access=False`, so a query cannot `read_text('/etc/passwd')`, `COPY … TO` a
file, or `INSTALL httpfs` and make outbound requests. Dataset and table ids are validated and
identifier-quoted so they cannot break out of the generated DDL, and results are capped at
100 000 rows with `maxResults` honoured.

Reservations and slot management live in [BigQuery Reservation](bigqueryreservation.md);
Iceberg metadata in [Lakehouse](biglake.md).

## Terraform

```hcl
resource "google_bigquery_dataset" "warehouse" {
  dataset_id = "docs_warehouse"
  location   = "u-france-east1"
}

resource "google_bigquery_table" "events" {
  dataset_id          = google_bigquery_dataset.warehouse.dataset_id
  table_id            = "events"
  deletion_protection = false

  schema = jsonencode([
    { name = "id", type = "STRING", mode = "REQUIRED" },
    { name = "created_at", type = "TIMESTAMP", mode = "NULLABLE" },
  ])
}
```

Dataset ids allow letters, digits and underscores only — `docs-warehouse` with a hyphen is
rejected, which is also true of real BigQuery and catches people out.

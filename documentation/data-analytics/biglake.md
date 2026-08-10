# Lakehouse for Apache Iceberg

> **Endpoint** `biglake.s3nsapis.fr` · **Version** `v1` · **Local root** `/biglake/v1/`
> **Terraform** `biglake_custom_endpoint` · **gcloud** `api_endpoint_overrides/biglake`

## What it is

S3NS lists this product as **Lakehouse**; the API, the client libraries, the IAM permissions
and the Terraform resources all still say **BigLake**, because Google renamed the product in
April 2026 without renaming the interfaces. Expect both names in the same sentence.

It is a **metastore**, not a query engine: a catalog holds databases, a database holds tables,
and a table records where the Iceberg or Hive metadata lives in Cloud Storage. BigQuery reads
it to query open-format data in place, without loading it.

## On Cloud de Confiance

- **Single region.** Cross-cloud Lakehouse — querying data sitting in AWS or Azure — is not
  available, and could not be: Cloud de Confiance is a standalone region with no connection to
  Google Cloud's network. That is the whole sovereignty proposition, so do not expect this to
  arrive later.
- Everything BigQuery's differences page rules out applies to what you can do with these tables
  once BigQuery reads them — see [BigQuery](bigquery.md).

Source: <https://documentation.s3ns.fr/bigquery/docs/tpc-differences>

## In minis3ns

Catalogs are create, read, list and delete; databases and tables add patch, and tables add
`rename`. Deleting a catalog removes its databases and tables; deleting a database removes
its tables.

**Metadata only.** A table here records a `locationUri` and Hive options; the emulator does not
read Iceberg metadata, does not validate that the location exists in Cloud Storage, and
BigQuery in minis3ns does not query these tables — the DuckDB engine backing
[BigQuery](bigquery.md) is separate. What you can validate is that your catalog structure and
Terraform are right.

## Terraform

```hcl
resource "google_biglake_catalog" "lake" {
  name     = "docs_lake"
  location = "u-france-east1"
}

resource "google_biglake_database" "raw" {
  name     = "docs_raw"
  catalog  = google_biglake_catalog.lake.id
  type     = "HIVE"

  hive_options {
    location_uri = "gs://docs-assets-bucket/raw"
  }
}
```

`location_uri` points at a bucket — on real S3NS it must exist and be readable by the caller;
minis3ns does not check, so create it with `google_storage_bucket` if you want the dependency
to be real.

# Managed Service for Apache Airflow

> **Endpoint** `composer.s3nsapis.fr` · **Version** `v1` · **Local root** `/composer/v1/`
> **Terraform** `composer_custom_endpoint` · **gcloud** `api_endpoint_overrides/composer`

## What it is

Managed Apache Airflow (formerly Cloud Composer). An environment runs the Airflow scheduler,
web server, triggerers, DAG processors and workers on a managed cluster, with a bucket that
holds the DAGs.

## On Cloud de Confiance

- **Gen 3 only.** Images must start with `composer-3-`; Gen 1 and Gen 2 cannot be created
  (`composer-version`).
- **The Large size only** (`ENVIRONMENT_SIZE_LARGE`, `composer-size`).
- **High resilience only**, and it cannot be changed later (`HIGH_RESILIENCE`,
  `composer-resilience`). High resilience needs two schedulers, at least two DAG processors
  and at least two workers.
- Only the Custom preset exists. Custom maintenance windows do not apply to the Cloud SQL
  instance behind Airflow, and there are no operators for Google Docs, Sheets or Ads, AWS,
  Azure or Snowflake.

Source: <https://documentation.s3ns.fr/composer/docs/tpc-differences>

## In minis3ns

Implemented: environments (create, get, list, patch with a nested `updateMask`, delete) and
polling of their operations. Mutations return an operation that is already `done`, with
`SUCCEEDED` metadata. An environment is born `RUNNING` and reports an `airflowUri`, a
`dagGcsPrefix` and a `gkeCluster`. An unset size or resilience mode reads back as the only
value S3NS allows, and the three rules run on create and on patch.

**No Airflow runs.** The URIs answer nothing, and no cluster or bucket is created. The
high-resilience workload minimums are not checked.

## Terraform

### Validate against minis3ns

```hcl
resource "google_composer_environment" "airflow" {
  name   = "docs-airflow"
  region = "u-france-east1"

  config {
    environment_size = "ENVIRONMENT_SIZE_LARGE"
    resilience_mode  = "HIGH_RESILIENCE"

    software_config {
      image_version = "composer-3-airflow-2.11.1-build.22"
    }
  }
}
```

### Provision on S3NS

The same resource, plus the network, subnetwork and service account your environment uses.

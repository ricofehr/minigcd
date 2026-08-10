# Cloud Logging

> **Endpoint** `logging.s3nsapis.fr` · **Version** `v2` · **Local root** `/logging/v2/`
> **Terraform** `logging_custom_endpoint` · **gcloud** `api_endpoint_overrides/logging`
> **Also covers** Cloud Audit Logs

## What it is

Cloud Logging ingests, stores and queries log entries. **Cloud Audit Logs** is not a separate
service: audit records are log entries written to reserved log names, so they are read, routed
and exported through this same API.

## On Cloud de Confiance

- **Single region.** Logs are stored in `u-france-east1`, which is much of the point on a
  sovereign cloud — the audit trail does not leave the jurisdiction.
- Sink destinations are limited to what Cloud de Confiance offers: Cloud Storage buckets,
  BigQuery datasets and Pub/Sub topics in your tenancy. There is no export to a Google Cloud
  project.
- Cloud Audit Logs is where you will look to demonstrate who accessed what, alongside
  [Access Transparency](../access-and-resource-management/accessapproval.md) for operator
  access.

Source: <https://documentation.s3ns.fr/logging/docs/tpc-differences>

## In minis3ns

Implemented: `entries.write` and `entries.list`, log name listing and deletion, and sink
create, read, list and delete — there is no sink update, so changing a `filter` in Terraform
means destroying and recreating the sink.

Entries are stored and returned with their labels, severity, resource and payload, so a test
can assert that the right thing was logged with the right severity — which is the useful thing
to check locally.

**Sinks route nothing.** A sink is stored and returned but the emulator does not copy matching
entries to its destination, so an entry written here will not appear in the Cloud Storage
bucket or BigQuery dataset the sink names. The `filter` is stored and never evaluated —
on the sink, and on `entries.list` too, which returns every entry for the resource
regardless of what you filter on.

There is no log-based metric support and no log bucket / view configuration.

## Terraform

```hcl
resource "google_logging_project_sink" "to_bucket" {
  name        = "docs-sink"
  project     = "s3ns:docs-demo-project"
  destination = "storage.s3nsapis.fr/${google_storage_bucket.assets.name}"
  filter      = "severity >= WARNING"

  unique_writer_identity = true
}
```

Note the destination uses `storage.s3nsapis.fr`, not `storage.googleapis.com`. This block
depends on the `google_storage_bucket` in [Cloud Storage](../storage/storage.md).

To write an entry and read it back:

```bash
curl -s -X POST localhost:4599/logging/v2/entries:write \
  -H 'Content-Type: application/json' \
  -d '{"entries":[{"logName":"projects/s3ns:docs-demo-project/logs/docs",
       "resource":{"type":"global"},"severity":"WARNING",
       "textPayload":"attention"}]}'
```

# Storage Transfer Service

> **Endpoint** `storagetransfer.s3nsapis.fr` · **Version** `v1` · **Local root** `/storagetransfer/v1/`
> **Terraform** `storage_transfer_custom_endpoint` · **gcloud** `api_endpoint_overrides/storagetransfer`

## What it is

Managed, scheduled data movement into Cloud Storage. A transfer job names a source, a sink
bucket and a schedule. Agent pools group the agents you run next to a file server or an
S3-compatible store, for sources the service cannot reach on its own.

## On Cloud de Confiance

- **Sources** are Cloud Storage, POSIX file systems through agents, and S3-compatible storage
  through agents. Azure Blob Storage, URL lists and agentless Amazon S3 are refused
  (`transfer-source`). Reach Amazon S3 as an S3-compatible source through an agent pool.
- **Event-driven transfers** are not available; schedule the job instead
  (`transfer-event-driven`).
- Agents use different endpoints and may not support every flag.

Source: <https://documentation.s3ns.fr/storage-transfer/docs/tpc-differences>

## In minis3ns

Implemented: transfer jobs (create, get with `?projectId=`, list with a `projectId` filter, patch with
`updateTransferJobFieldMask`, delete), and agent pools under `projects/<p>/agentPools`
(create, get, list, patch, delete). Both rules run on create and on patch. A job's
`projectId` must carry the `s3ns:` prefix (`project-prefix`).

Deleting a job sets its status to `DELETED`, as patching the status does. The job then no
longer lists, but `GET` still returns it with that status, which is what the Terraform
provider reads before forgetting it.

**No transfer ever runs**: no operation is started and no object is copied, and agent pools
stay in state `CREATED` with no agents.

## Terraform

### Validate against minis3ns

```hcl
resource "google_storage_transfer_agent_pool" "onprem" {
  name         = "docs-onprem"
  display_name = "On-premises file servers"
  bandwidth_limit {
    limit_mbps = "500"
  }
}

resource "google_storage_transfer_job" "nightly" {
  description = "Copy new objects every night"
  transfer_spec {
    gcs_data_source {
      bucket_name = "docs-source"
    }
    gcs_data_sink {
      bucket_name = "docs-sink"
    }
  }
  schedule {
    schedule_start_date {
      year  = 2026
      month = 12
      day   = 1
    }
  }
}
```

### Provision on S3NS

The same resources. Grant the Storage Transfer service agent access to both buckets first.

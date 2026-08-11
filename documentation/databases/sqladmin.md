# Cloud SQL

> **Endpoint** `sqladmin.s3nsapis.fr` · **Version** `v1beta4` · **Local root** `/sqladmin/v1beta4/`
> **Terraform** `sql_custom_endpoint` · **gcloud** `api_endpoint_overrides/sqladmin`

## What it is

Managed relational databases. The Admin API creates and configures instances, databases, users
and backups; applications then connect to the instance over the normal MySQL or PostgreSQL
protocol.

## On Cloud de Confiance

The restrictions here are unusually sharp, and all of them only surface at `terraform apply`
against the real thing:

- **No Cloud SQL for SQL Server** (`sql-engine`). MySQL and PostgreSQL only.
- **Enterprise Plus edition only** (`sql-edition`). The Enterprise edition, which is the
  default in most Google Cloud examples, does not exist.
- **Only the performance-optimized C3 tiers** (`sql-tier`):
  `db-perf-optimized-C-4`, `-8`, `-22`, `-44`, `-88`, `-176`. Every `db-n1-*`, `db-custom-*`
  and shared-core tier is refused — the same C3-only story as
  [Compute Engine](../compute/compute.md).
- **Hyperdisk Balanced and Hyperdisk Balanced High Availability only** (`sql-storage`). No
  `PD_SSD`, no `PD_HDD`.
- **No data cache** (`sql-data-cache`).
- **IAM database authentication is limited to service accounts** (`sql-iam-auth`) — no
  `CLOUD_IAM_USER` and no `CLOUD_IAM_GROUP`, which follows from there being no Cloud Identity.
- **Single region:** multi-region features and cross-region failover are unavailable, though
  multi-zone (`REGIONAL`) resiliency within `u-france-east1` is supported.
- **Networking** (`sql-networking`)**:** Private Service Connect is available; *private
  services access* is not, and neither is PSC with service automation. This is the restriction
  most likely to catch you out, because the private-IP configuration every Google Cloud
  tutorial writes — `ip_configuration.private_network` pointing at a VPC — is accepted by the
  API surface right up to the peering that does not exist here.
- **Unavailable tooling:** Database Migration Service, serverless export, Query Insights,
  maintenance notifications. Cloud SQL Studio is available but without Gemini Code Assist.
- Managed Service for Microsoft Active Directory is unavailable.

Source: <https://documentation.s3ns.fr/sql/docs/tpc-differences>

## In minis3ns

Implemented: instances (create, get, list, patch, delete, restart), databases, users, backup
runs, operations, and the `tiers` and `flags` catalogues.

**Read replicas** are emulated too: an instance created with `masterInstanceName` comes back
as a `READ_REPLICA_INSTANCE` and appears in the primary's `replicaNames`, and deleting it
removes it from that list again. The reference is echoed exactly as it arrived — both
`instance` and `project:instance` name the same primary, and normalising one into the other
would make Terraform replace the replica on every plan.

An instance comes back with a real connection name
(`docs-demo-project:u-france-east1:docs-db`), a `RUNNABLE` state and a server CA certificate —
enough for Terraform, `gcloud sql`, and any tooling that reads those fields. It gets an
allocated IP only where a real one would: a public address when `ipv4Enabled` is true, and
none at all on a Private Service Connect instance, which publishes a
`pscServiceAttachmentLink` instead. Read `ipAddresses[0]` unconditionally and a PSC instance
will hand you an index error, exactly as it would on Cloud de Confiance.

**Control plane only — no database listens behind an instance.** There is no MySQL or
PostgreSQL process, so you cannot connect, run a migration or execute a query. That is the same
trade-off Compute Engine makes at "the VM does not boot", and the practical answer is one
`docker run postgres` alongside: minis3ns validates that your *infrastructure* is correct for
S3NS, and a local container gives you a database.

Deletion protection is honoured through `settings.deletionProtectionEnabled`, the field the
API carries. Terraform's top-level `deletion_protection` argument is enforced by the provider
and never reaches the API, so it behaves the same here as anywhere.

## Terraform

```hcl
resource "google_sql_database_instance" "main" {
  name                = "docs-db"
  region              = "u-france-east1"
  database_version    = "POSTGRES_16"
  deletion_protection = false

  settings {
    tier              = "db-perf-optimized-C-4"
    edition           = "ENTERPRISE_PLUS"
    availability_type = "REGIONAL"
    disk_type         = "HYPERDISK_BALANCED"

    ip_configuration {
      # Private Service Connect, not `private_network`: private services access does not
      # exist in Cloud de Confiance, and asking for it fails with `sql-networking`.
      ipv4_enabled = false

      psc_config {
        psc_enabled               = true
        allowed_consumer_projects = ["s3ns:docs-demo-project"]
      }
    }
  }
}

resource "google_sql_database" "app" {
  name     = "docs_app"
  instance = google_sql_database_instance.main.name
}
```

`database_version = "SQLSERVER_2019_STANDARD"` fails with `sql-engine`,
`tier = "db-n1-standard-1"` with `sql-tier` — and the tier error lists the six legal values, so
the fix is in the message.

> **The block above publishes the instance; it does not connect anything to it.** A Private
> Service Connect instance is reachable once a *consumer* endpoint exists — an internal
> address and a forwarding rule in the client's VPC, targeting the instance's
> `psc_service_attachment_link`. Until then `psc_enabled = true` means the instance is
> offering a service attachment that nothing has attached to. minis3ns will not tell you: it
> has no data plane, so an instance with no consumer endpoint looks exactly like one with a
> working endpoint. This is the half of the migration away from `private_network` that is easy
> to leave out, because everything applies cleanly without it.

> **Endpoint shape.** The provider bundles two Cloud SQL clients that disagree about what
> `sql_custom_endpoint` contains — one appends `sql/v1beta4/` itself, the other appends only
> `projects/...` — so `minis3ns tf-provider` emits it without a version
> (`http://localhost:4599/sqladmin/`) and the emulator normalises both shapes. You do not need
> to care unless you write the override by hand, which is where the baffling 404 comes from.

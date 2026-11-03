# Filestore

> **Endpoint** `file.s3nsapis.fr` · **Version** `v1` · **Local root** `/file/v1/`
> **Terraform** `filestore_custom_endpoint` · **gcloud** `api_endpoint_overrides/file`

## What it is

Managed NFS file servers. An instance has a tier, one or more file shares with a capacity, and
the VPC networks it is reachable from. Compute Engine VMs and GKE pods mount it over NFS.

## On Cloud de Confiance

- **The regional tier only.** Basic SSD, basic HDD, zonal and enterprise tiers are refused
  (`filestore-tier`). Instances are therefore regional: a zone as location fails with
  `single-region`, like any region other than `u-france-east1`.
- **1 TiB to 9.75 TiB** per share, which is 1024 to 9984 GiB (`filestore-capacity`).
- **Direct peering only.** Private services access and Private Service Connect are refused
  (`filestore-networking`).
- NFSv4.1 is available. Managed Microsoft AD integration is not, and the GKE CSI driver is
  the only integration.

Source: <https://documentation.s3ns.fr/filestore/docs/tpc-differences>

## In minis3ns

Implemented: instances (create, get, list, patch with `updateMask`, delete) and polling of
their operations. Mutations return an operation that is already `done`. An instance is born
`READY`, and each network reads back with `connectMode: DIRECT_PEERING`, a reserved range and
an IP address filled in. The tier, capacity and networking rules run on create and on patch.

**No NFS server exists behind it**: nothing can mount the address. Backups, snapshots and
replicas are not implemented, and `directoryServices` is not checked.

## Terraform

### Validate against minis3ns

```hcl
resource "google_filestore_instance" "files" {
  name     = "docs-files"
  location = "u-france-east1"
  tier     = "REGIONAL"

  file_shares {
    name        = "share1"
    capacity_gb = 1024
  }

  networks {
    network = "docs-vpc"
    modes   = ["MODE_IPV4"]
  }

  deletion_protection_enabled = false
}
```

### Provision on S3NS

The same resource, with the network you created. S3NS creates no `default` network.

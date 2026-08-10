# Cloud DNS

> **Endpoint** `dns.s3nsapis.fr` · **Version** `v1` · **Local root** `/dns/v1/`
> **Terraform** `dns_custom_endpoint` · **gcloud** `api_endpoint_overrides/dns`

## What it is

Managed DNS. A managed zone owns a domain; record sets inside it map names to addresses. Server
policies control how a VPC resolves names, and response policies override answers for specific
names.

## On Cloud de Confiance

- **Private zones only** (`dns-visibility`). Public DNS zones are not available, so
  Cloud DNS here is for resolving names *inside* your VPCs — it cannot serve your domain to the
  internet. Anything in a Google Cloud configuration with `visibility = "public"` has to be
  rethought, and public authoritative DNS has to live elsewhere.
- **No reverse DNS lookup** of public IPv4 or IPv6 addresses.
- **No multi-region capabilities** — one region with multiple zones.
- Available: forwarding zones, peering zones, managed reverse lookup zones, Service Directory
  zones, all server policy configurations and all response policy configurations.

Source: <https://documentation.s3ns.fr/dns/docs/tpc-differences>

## In minis3ns

Implemented: managed zones, record sets, the transactional `changes` API, server policies, and
response policies with their rules.

Records can be written **two ways**, and both are implemented because clients are split between
them: `changes.create` — the original transactional API, which the Terraform provider and
`gcloud dns record-sets transaction` use — and the newer per-record `resourceRecordSets` CRUD.
Both land on the same store, so a record created one way is visible to the other.

A new zone gets its apex `SOA` and `NS` records automatically, as real Cloud DNS does, and a
zone still holding other records cannot be deleted.

**Nothing resolves.** No DNS server runs; a record is metadata. If you need name resolution
locally, that is `/etc/hosts` or a container's DNS.

> ### `google_dns_record_set` cannot reach the emulator
>
> This is a limitation of the Terraform provider, not of minis3ns. The provider builds its DNS
> client with
> `strings.ReplaceAll(RemoveBasePathVersion(base), "/dns/", "")`
> ([`google/services/dns/client.go`](https://github.com/hashicorp/terraform-provider-google/blob/main/google/services/dns/client.go)),
> which assumes the production URL shape and turns `http://localhost:4599/dns/v1/` into the
> unparseable `http://localhost:4599v1/` — a provider panic. No endpoint value can satisfy both
> that client and the generated one used for zones.
>
> `google_dns_managed_zone` uses the generated client and works normally. For record sets,
> validate with `gcloud`, a client library or the API directly, then apply your real Terraform
> against S3NS unchanged.

## Terraform

```hcl
resource "google_dns_managed_zone" "internal" {
  name        = "docs-internal"
  dns_name    = "internal.docs.example.fr."
  description = "Private zone; Cloud de Confiance has no public DNS"
  visibility  = "private"

  private_visibility_config {
    networks {
      network_url = google_compute_network.vpc.id
    }
  }
}
```

`visibility = "public"` fails with `dns-visibility`. This block depends on the
`google_compute_network` in [Compute Engine](../compute/compute.md).

### Validate against minis3ns (record sets)

Use the changes API directly — the same call the provider would make:

```bash
Z=localhost:4599/dns/v1/projects/s3ns:docs-demo-project/managedZones/docs-internal
curl -s -X POST "$Z/changes" -H 'Content-Type: application/json' \
  -d '{"additions":[{"name":"app.internal.docs.example.fr.","type":"A",
       "ttl":300,"rrdatas":["10.40.0.10"]}]}'
```

### Provision on S3NS (record sets)

```hcl
resource "google_dns_record_set" "app" {
  name         = "app.${google_dns_managed_zone.internal.dns_name}"
  managed_zone = google_dns_managed_zone.internal.name
  type         = "A"
  ttl          = 300
  rrdatas      = ["10.40.0.10"]
}
```

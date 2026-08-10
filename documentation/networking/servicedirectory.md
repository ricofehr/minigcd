# Service Directory

> **Endpoint** `servicedirectory.s3nsapis.fr` · **Version** `v1` · **Local root** `/servicedirectory/v1/`
> **Terraform** *(no GA custom endpoint argument)* · **gcloud** `api_endpoint_overrides/servicedirectory`

## What it is

A managed service registry. A namespace holds services; a service holds endpoints, each an
address and port with annotations. Clients resolve a service name to its current endpoints
instead of hardcoding addresses, and Cloud DNS can expose a namespace as a private zone.

## On Cloud de Confiance

- Namespaces are **regional**, so everything lives in `u-france-east1` (`single-region`).
- It integrates with [Cloud DNS](dns.md) through Service Directory zones, which are available —
  private zones only, like every other zone here.
- Registrations are visible only inside your tenancy.

Source: <https://documentation.s3ns.fr/service-directory/docs/tpc-differences>

## In minis3ns

Implemented: namespaces, services and endpoints as full CRUD, IAM on namespaces and services,
and `services.resolve`.

`resolve` is the method with behaviour rather than storage — it returns the service with its
endpoints inlined, honouring `maxEndpoints`, because that is what a client actually calls at
runtime. It resolves against the live endpoint list rather than a stored copy, so an endpoint
registered a moment ago is returned.

Endpoint ports are validated (1–65535), and deleting a namespace removes its services and
endpoints.

**Nothing consumes the registry.** No DNS zone is populated from a namespace, and no traffic is
routed by it — resolution returns what you registered.

## Terraform

Service Directory has **no resources in the GA `google` provider** — they exist only in
`google-beta` — and the GA provider has no `service_directory_custom_endpoint` argument for
`minis3ns tf-provider` to emit, so there is no supported way to point them at the emulator.
There is therefore no Terraform block that both validates here and provisions on S3NS.

### Validate against minis3ns

```bash
B=localhost:4599/servicedirectory/v1/projects/s3ns:docs-demo-project/locations/u-france-east1

curl -s -X POST "$B/namespaces?namespaceId=docs-prod" -d '{}'
curl -s -X POST "$B/namespaces/docs-prod/services?serviceId=api" -d '{}'
curl -s -X POST "$B/namespaces/docs-prod/services/api/endpoints?endpointId=e1" \
  -H 'Content-Type: application/json' \
  -d '{"address":"10.40.0.10","port":8080}'

curl -s -X POST "$B/namespaces/docs-prod/services/api:resolve" -d '{}'
```

### Provision on S3NS (google-beta)

```hcl
resource "google_service_directory_namespace" "prod" {
  provider     = google-beta
  namespace_id = "docs-prod"
  location     = "u-france-east1"
}

resource "google_service_directory_service" "api" {
  provider   = google-beta
  service_id = "api"
  namespace  = google_service_directory_namespace.prod.id
}

resource "google_service_directory_endpoint" "e1" {
  provider    = google-beta
  endpoint_id = "e1"
  service     = google_service_directory_service.api.id
  address     = "10.40.0.10"
  port        = 8080
}
```

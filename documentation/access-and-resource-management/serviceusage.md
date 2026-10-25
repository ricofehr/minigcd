# Service Usage

> **Endpoint** `serviceusage.s3nsapis.fr` · **Version** `v1` · **Local root** `/serviceusage/v1/`
> **Terraform** `service_usage_custom_endpoint` · **gcloud** `api_endpoint_overrides/serviceusage`

## What it is

Service Usage turns APIs on and off for a project. Nothing else works until it has been used:
a call to a disabled API is refused, which is the single most common first-run failure in
infrastructure-as-code.

## On Cloud de Confiance

- **The catalog is roughly 45 products, not ~200.** Enabling a service that Cloud de Confiance
  does not offer fails outright rather than succeeding quietly. Enforced by the `catalog`
  parity rule. Products S3NS offers but minis3ns does not emulate yet, such as Secret Manager
  or Cloud Run, can still be enabled; their own calls answer 501.
- Service names carry the S3NS domain: `storage.s3nsapis.fr`, not `storage.googleapis.com`. A
  Terraform configuration copied from Google Cloud will name the wrong service and be refused.

Source: <https://documentation.s3ns.fr/service-usage/docs/tpc-differences>

## In minis3ns

Enable, disable, get, list and `batchEnable`, plus the `state:DISABLED` list filter.

More importantly, **this service owns the gate other services check**. When a request names a
project in its path or as `?project=`, the gateway asks Service Usage whether that API is
enabled and raises the `service-usage` parity rule if not:

```console
$ curl -X POST localhost:4599/cloudresourcemanager/v3/projects -d '{"projectId":"s3ns:explicit-demo"}'
$ curl -X POST 'localhost:4599/cloudkms/v1/projects/s3ns:explicit-demo/locations/u-france-east1/keyRings?keyRingId=r'
{"error":{"code":400,"status":"FAILED_PRECONDITION",
  "message":"Service 'cloudkms.s3nsapis.fr' is not enabled for this project. Run 'gcloud services enable cloudkms.s3nsapis.fr' first."}}
```

Four services are exempt, because gating them would deadlock a fresh project: Service Usage
itself, Resource Manager, STS and SA Credentials.

The gate reads the project from a `{project}` path segment or a `?project=` query parameter,
so a route that captures the project inside a wildcard — the `{name=**}` forms used by KMS,
Artifact Registry, Service Directory, Org Policy, Lakehouse, BigQuery Reservation, Access
Transparency and Cloud Storage's object paths — is not gated. Enablement is still enforced on
those services' collection routes; treat the gate as a strong hint, not a complete barrier.

The gate only applies to projects **you created explicitly**. Projects the emulator
auto-creates because a request named one get every emulated API enabled — see
[Resource Manager](cloudresourcemanager.md) for why.

## Terraform

```hcl
resource "google_project_service" "kms" {
  project                    = "s3ns:docs-demo-project"
  service                    = "cloudkms.s3nsapis.fr"
  disable_dependent_services = false
  disable_on_destroy         = false
}
```

Note the `s3nsapis.fr` service name. `cloudkms.googleapis.com` is refused with the `catalog`
rule, which is exactly the mistake this emulator exists to surface early.

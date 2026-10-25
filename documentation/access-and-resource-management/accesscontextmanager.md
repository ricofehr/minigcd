# Access Context Manager

> **Endpoint** `accesscontextmanager.s3nsapis.fr` · **Version** `v1` · **Local root** `/accesscontextmanager/v1/`
> **Terraform** `access_context_manager_custom_endpoint` · **gcloud** `api_endpoint_overrides/accesscontextmanager`
> **Also covers** VPC Service Controls

## What it is

Access Context Manager is the API behind **VPC Service Controls**. An access policy holds
access levels (conditions a caller must satisfy — IP range, device posture) and service
perimeters (a boundary around a set of projects and APIs, so data cannot leave it). It is the
main control for data exfiltration risk, which makes it central on a sovereign cloud.

## On Cloud de Confiance

Cloud de Confiance narrows this API more than almost any other, and each narrowing changes how
a perimeter has to be written:

- **No standalone access levels** — an access level must belong to an access policy
  (`vpc-sc-access-level`).
- **No custom access levels** — the CEL-based `custom` form is unavailable; use a basic access
  level with conditions (`vpc-sc-access-level`).
- **No perimeter bridges** — use ingress and egress rules to allow traffic between perimeters
  (`vpc-sc-bridge`).
- **Ingress and egress rules cannot name** a service method, a service account, an identity
  group, a third-party identity, or a VPC network (`vpc-sc-rule`). A rule that works on Google
  Cloud frequently does one of these.
- **Only twenty services can be restricted** by a perimeter (`vpc-sc-service`). The list
  covers the obvious ones — Cloud Storage, BigQuery, Cloud KMS, Compute Engine, GKE, Cloud SQL,
  Pub/Sub — plus Access Approval and Essential Contacts. Service Usage is **not** on it any
  more: a perimeter listing `serviceusage.s3nsapis.fr` is refused.
- The violation analyzer, used to diagnose why a call was denied, is unavailable.

Source: <https://documentation.s3ns.fr/vpc-service-controls/docs/tpc-differences>

## In minis3ns

Access policies, access levels and service perimeters are full CRUD. Mutations return a
long-running operation that is already `done`, matching the real API's shape.

Custom access levels, perimeter bridges, unsupported restricted services, and rules naming a
service method, service account, identity group or VPC network are all refused at write time,
with the rule named in the error. Two gaps: third-party identities in a rule are not detected,
and the standalone-access-level check cannot fire, because every route reaches an access level
through its policy.

**Perimeters do not enforce anything.** A perimeter is stored, validated and returned, but the
emulator does not consult it when serving other APIs — a request to a bucket inside a
restricted perimeter succeeds regardless of where it came from. What you can test here is that
your perimeter configuration is *valid on S3NS*, which is where the surprises are.

## Terraform

```hcl
resource "google_access_context_manager_access_policy" "corp" {
  parent = "organizations/123456789"
  title  = "docs corp policy"
}

resource "google_access_context_manager_access_level" "trusted" {
  parent = "accessPolicies/${google_access_context_manager_access_policy.corp.name}"
  name   = "accessPolicies/${google_access_context_manager_access_policy.corp.name}/accessLevels/trusted_network"
  title  = "trusted_network"

  basic {
    conditions {
      ip_subnetworks = ["10.30.0.0/16"]
    }
  }
}
```

A `custom { ... }` access level in place of `basic` is refused with `vpc-sc-access-level`, and
a perimeter with `perimeter_type = "PERIMETER_TYPE_BRIDGE"` with `vpc-sc-bridge` — both locally,
before an apply against real S3NS would have failed.

# Access Transparency

> **Endpoint** `accessapproval.s3nsapis.fr` · **Version** `v1` · **Local root** `/accessapproval/v1/`
> **Terraform** `access_approval_custom_endpoint` · **gcloud** `api_endpoint_overrides/accessapproval`

## What it is

Access Transparency records when an operator needs to touch customer data, and Access Approval
lets you require your explicit consent before they can. Settings say which services are
enrolled, where notifications go, and which KMS key must sign an approval; approval requests
are the individual asks.

## What it is for, here

On a general-purpose cloud this is a compliance feature most tenants never configure. On a
sovereign cloud it is close to the point of the product: the guarantee that operator access is
visible and consented is a large part of what SecNumCloud qualification is asserting. Expect to
configure it, and expect an auditor to ask about it.

## On Cloud de Confiance

- Operators are S3NS staff, and the transparency log covers their access rather than Google's.
- Approvals can be bound to a customer-managed KMS key, so an approval is only valid if signed
  with a key you control — see [Cloud KMS](../security/cloudkms.md).
- Single region, so there is no cross-region approval routing.

Source: <https://documentation.s3ns.fr/docs/overview/tpc-key-differences>

## In minis3ns

Settings are get, update and delete on `projects/*`, `folders/*` and `organizations/*`.
Approval requests support list — with a `PENDING` / `APPROVED` / `DISMISSED` filter — get, and
the `approve`, `dismiss` and `invalidate` transitions, with the illegal ones refused: an
approved request cannot be dismissed, a dismissed one cannot be approved, and only an approved
one can be invalidated.

**Nothing generates approval requests**, because that would need a real operator asking for
access. The emulator adds a non-API `POST .../approvalRequests` so the lifecycle is reachable
in a test; it does not exist on real S3NS. What you can validate locally is that your settings
are correct and that your tooling walks the request lifecycle properly.

## Terraform

```hcl
resource "google_project_access_approval_settings" "main" {
  project_id          = "s3ns:docs-demo-project"
  notification_emails = ["security@example.fr"]

  enrolled_services {
    cloud_product = "all"
  }
}
```

`enrolled_services` accepts `"all"` or a specific product. To require your own key on
approvals, set `active_key_version` to a `google_kms_crypto_key_version` id.

# Cloud Quotas

> **Endpoint** `cloudquotas.s3nsapis.fr` · **Version** `v1` · **Local root** `/cloudquotas/v1/`
> **Terraform** `cloud_quotas_custom_endpoint` · **gcloud** `api_endpoint_overrides/cloudquotas`

## What it is

A quota preference records the value you want for one quota of one service, for example the
number of CPUs per region. The platform grants it, partly or fully, and reports the granted
value back on the preference.

## On Cloud de Confiance

- **An increase needs a support ticket.** Cloud de Confiance support has to be contacted with
  the project, service, quota, dimensions, value, justification and an email address. No API
  field expresses that, so no rule checks it.
- The `region` and `zone` dimensions can only name `u-france-east1` and its zones
  (`single-region`).

Source: <https://documentation.s3ns.fr/docs/quotas/tpc-differences>

## In minis3ns

Implemented: quota preferences under `projects/<p>/locations/global`, and the folder and
organization equivalents (create, get, list, patch with `updateMask`). The real API has no
delete, and neither does the emulator: Terraform forgets a preference on destroy.

**Every preference is granted as asked**: `quotaConfig.grantedValue` equals `preferredValue`
and `reconciling` is `false`. A test that passes here may still wait on a ticket on S3NS.
`quotaInfos` is not implemented.

## Terraform

### Validate against minis3ns

```hcl
resource "google_cloud_quotas_quota_preference" "cpus" {
  parent        = "projects/s3ns:docs-demo-project"
  name          = "docs-cpus"
  service       = "compute.googleapis.com"
  quota_id      = "CPUS-per-project-region"
  dimensions    = { region = "u-france-east1" }
  justification = "Cap the sandbox"
  contact_email = "ops@example.fr"

  quota_config {
    preferred_value = 64
  }
}
```

### Provision on S3NS

The same resource. Expect the preference to stay reconciling until support grants an
increase.

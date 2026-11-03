# Secret Manager

> **Endpoint** `secretmanager.s3nsapis.fr` · **Version** `v1` · **Local root** `/secretmanager/v1/`
> **Terraform** `secret_manager_custom_endpoint`, `secret_manager_regional_custom_endpoint` · **gcloud** `api_endpoint_overrides/secretmanager`

## What it is

A store for API keys, passwords and certificates. A secret is a named container with
replication, rotation and IAM settings. Each value you store is an immutable, numbered
version, and an application reads one with `versions/<n>:access` or `versions/latest:access`.

## On Cloud de Confiance

- **Global secrets replicate automatically only.** User-managed replication is refused
  (`secret-replication`). To pin a secret to the region, create a **regional secret** under
  `projects/<p>/locations/u-france-east1/secrets`.
- **No regional endpoints.** Regional secrets are served by `secretmanager.s3nsapis.fr`
  itself, not by `secretmanager.<region>.rep...`. Terraform needs
  `secret_manager_regional_custom_endpoint = "https://secretmanager.s3nsapis.fr/v1/"`.
- Only `v1` exists, and neither Parameter Manager nor the GKE Secret Manager add-on is
  available.

Source: <https://documentation.s3ns.fr/secret-manager/docs/tpc-differences>

## In minis3ns

Implemented: global and regional secrets (create, get, list, patch with `updateMask`,
delete, IAM), and versions (add, get, list, `:access`, `:enable`, `:disable`, `:destroy`).
`latest` is the most recently created version: if you disable it, accessing `latest` fails
rather than falling back to the previous one, as on the real API. A regional secret's
location fails with `single-region` unless it is `u-france-east1`, and a zone is refused too.

Versions keep their payload, so `:access` returns what was stored. Accessing a disabled or
destroyed version fails with `FAILED_PRECONDITION`, and destroying a version drops its
payload. A `ttl` becomes an `expireTime`, but **nothing expires**: the secret stays until
you delete it. Rotation never fires and topics receive no messages.

## Terraform

`minis3ns tf-provider` points both Secret Manager arguments at the emulator.

### Validate against minis3ns

```hcl
resource "google_secret_manager_secret" "api_key" {
  secret_id = "docs-api-key"
  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_version" "api_key" {
  secret      = google_secret_manager_secret.api_key.id
  secret_data = "change-me"
}

resource "google_secret_manager_regional_secret" "token" {
  secret_id = "docs-token"
  location  = "u-france-east1"
}
```

### Provision on S3NS

The same resources, with the regional argument in the provider block:

```hcl
provider "google" {
  universe_domain                         = "s3nsapis.fr"
  secret_manager_regional_custom_endpoint = "https://secretmanager.s3nsapis.fr/v1/"
}
```

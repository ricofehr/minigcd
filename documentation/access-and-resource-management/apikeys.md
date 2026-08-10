# API Keys

> **Endpoint** `apikeys.s3nsapis.fr` · **Version** `v2` · **Local root** `/apikeys/v2/`
> **Terraform** `apikeys_custom_endpoint` · **gcloud** `api_endpoint_overrides/apikeys`

## What it is

API Keys issues opaque string credentials that identify a calling *project* rather than a
principal. They are used by clients that cannot hold a service account key — mobile apps,
browser front-ends — and are usually paired with restrictions that narrow where and for what
the key may be used.

## On Cloud de Confiance

- Keys are project-scoped within your tenancy and, like every other resource, live in the
  single region.
- An API key identifies a project for quota and attribution; it is **not** an authentication
  mechanism. That is true on Google Cloud too, but it matters more here, where every real
  identity must come through federation — a key can never stand in for one.

Source: <https://documentation.s3ns.fr/docs/overview/tpc-key-differences>

## In minis3ns

Full v2 CRUD — create, get, list, patch, delete — plus `getKeyString`, which is a separate call
on the real API because the key material is not returned by the normal read.

Keys are created under `projects/{project}/locations/global/keys/{key}`, and creation returns a
long-running operation that is already `done`, matching the real wire format so the Terraform
provider does not sit polling.

The generated `keyString` is a `MINIS3NS-` prefixed value. **It is not a credential** — the
emulator accepts any key, or none, on every subsequent request. `restrictions` are stored and
echoed back verbatim but never enforced, so a key restricted to one API will still work against
all of them.

## Terraform

```hcl
resource "google_apikeys_key" "browser" {
  name         = "docs-browser-key"
  display_name = "Docs browser key"
  project      = "s3ns:docs-demo-project"

  restrictions {
    api_targets {
      service = "storage.s3nsapis.fr"
    }
  }
}
```

The `api_targets.service` value uses the S3NS domain, like everything Service Usage names.

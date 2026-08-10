# Identity and Access Management

> **Endpoint** `iam.s3nsapis.fr` · **Version** `v1` · **Local root** `/iam/v1/`
> **Terraform** `iam_custom_endpoint` · **gcloud** `api_endpoint_overrides/iam`

## What it is

IAM manages the principals that are not humans — service accounts and their keys — and the
custom roles that grant permissions. Human identities do not live here on Cloud de Confiance;
they arrive through federation.

## On Cloud de Confiance

- **Service account emails use the S3NS domain.** `NAME@PROJECT.iam.gserviceaccount.com` on
  Google Cloud becomes `NAME@PROJECT.s3ns.iam.gserviceaccount.com`, with the project id
  stripped of its `s3ns:` prefix. Code that parses or constructs these strings breaks on the
  difference.
- **No Cloud Identity and no Google Workspace.** Users and groups come from an external
  identity provider through Workforce Identity Federation; workloads authenticate through
  Workload Identity Federation. A `user:` or `group:` member in a policy refers to a federated
  principal, not a Google account.
- **Single region**, so there is no regional replication of policies to reason about.

Source: <https://documentation.s3ns.fr/iam/docs/tpc-differences>

## In minis3ns

Service accounts get full lifecycle — create, get, list, patch, delete, `enable`, `disable` —
along with key creation, listing and deletion. A created key returns real, structurally valid
JSON credentials carrying `"universe_domain": "s3nsapis.fr"`, which is what makes the Google
client libraries accept them; `minis3ns seed` uses the same path to hand you a working
credentials file in one call.

Custom roles exist at project and organization scope. IAM policies for other services are held
by those services through a shared mixin, so `setIamPolicy` on a bucket, a key ring or a
repository all behave the same way.

**The emulator never verifies a token and never checks authorization.** Keys are unverifiable,
`testIamPermissions` answers yes to every permission asked, and a policy is stored and returned
but never consulted. This is what keeps Terraform plans clean; it also means minis3ns cannot
tell you that a binding is missing.

## Terraform

> ### Terraform cannot reach the emulator for this API — and does not fail safe
>
> This is a limitation of the Terraform provider, not of minis3ns, but it is the one to know
> about because of how it fails. `google_service_account` and `google_project_iam_custom_role`
> are handwritten resources built on the provider's shared IAM client, which rebuilds its base
> path from the universe domain and discards `iam_custom_endpoint`. Requests then go to the
> **real** `iam.s3nsapis.fr`, which resolves publicly:
>
> ```console
> $ TF_LOG=DEBUG tofu apply | grep '^Host:'
> Host: iam.s3nsapis.fr
> ```
>
> The emulator never sees them. So an IAM resource in a configuration you believe is pointed at
> localhost quietly leaves your machine. Nothing sensitive goes with it — the generated
> provider sets `access_token = "minis3ns-local"`, so the call is rejected — but do not assume
> an endpoint override contains all of your traffic.
>
> IAM *bindings* on other services (`google_storage_bucket_iam_member`,
> `google_kms_crypto_key_iam_member`, and the rest) are generated resources that call those
> services' own endpoints, so they work normally.

### Validate against minis3ns

Drive the API directly — this is what `minis3ns seed` does:

```bash
B=localhost:4599/iam/v1/projects/s3ns:docs-demo-project

curl -s -X POST "$B/serviceAccounts" -H 'Content-Type: application/json' \
  -d '{"accountId":"docs-app","serviceAccount":{"displayName":"Application service account"}}'

curl -s -X POST "$B/roles" -H 'Content-Type: application/json' \
  -d '{"roleId":"docsObjectReader",
       "role":{"title":"Docs object reader",
               "includedPermissions":["storage.objects.get","storage.objects.list"]}}'
```

The `email` in the first response is
`docs-app@docs-demo-project.s3ns.iam.gserviceaccount.com` — the S3NS domain, so anything
downstream that interpolates it is validated too.

### Provision on S3NS

```hcl
resource "google_service_account" "app" {
  account_id   = "docs-app"
  display_name = "Application service account"
}

resource "google_project_iam_custom_role" "reader" {
  role_id     = "docsObjectReader"
  title       = "Docs object reader"
  permissions = ["storage.objects.get", "storage.objects.list"]
}
```

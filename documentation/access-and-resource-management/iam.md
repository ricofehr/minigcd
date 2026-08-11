# Identity and Access Management

> **Endpoint** `iam.s3nsapis.fr` · **Version** `v1` · **Local root** `/iam/v1/`
> **Terraform** `iam_custom_endpoint` · **gcloud** `api_endpoint_overrides/iam`

## What it is

IAM manages the principals that are not humans — service accounts and their keys — the custom
roles that grant permissions, and the **identity federation pools and providers** that let
human and external-workload identities in at all. Human identities do not live here on Cloud
de Confiance; they arrive through federation, and this is where that federation is configured.
The token exchange itself is [STS](sts.md).

## On Cloud de Confiance

- **Service account emails use the S3NS domain.** `NAME@PROJECT.iam.gserviceaccount.com` on
  Google Cloud becomes `NAME@PROJECT.s3ns.iam.gserviceaccount.com`, with the project id
  stripped of its `s3ns:` prefix. Code that parses or constructs these strings breaks on the
  difference.
- **No Cloud Identity and no Google Workspace.** Users and groups come from an external
  identity provider through Workforce Identity Federation; workloads authenticate through
  Workload Identity Federation. A `user:` or `group:` member in a policy refers to a federated
  principal, not a Google account.
- **A workforce pool provider must map `google.posix_username`** (`federation-posix-username`).
  The mapping is optional on Google Cloud; here a federated user cannot SSH to a VM without
  it, and nothing tells you until someone tries.
- **Federation is yours to build.** S3NS hands over an empty organization and a temporary
  bootstrap ID holding Organization Administrator and nothing else; you grant it
  `IAM Workforce Pool Admin`, create the pool, add your IdP and configure the mapping. See
  [STS](sts.md) for the sequence.
- **Single region**, so there is no regional replication of policies to reason about.

Source: <https://documentation.s3ns.fr/iam/docs/tpc-differences>

## In minis3ns

Service accounts get full lifecycle — create, get, list, patch, delete, `enable`, `disable` —
along with key creation, listing and deletion. A created key returns a credentials file
carrying `"universe_domain": "s3nsapis.fr"` — the field the Google SDKs compare against the
client's configured universe — and `minis3ns seed` hands you one in a single call.

The **private key in it is a placeholder, not a PEM**, so
`service_account.Credentials.from_service_account_info()` rejects it. Use
`AnonymousCredentials` with `_universe_domain` set, as the root README shows; the file is
for tooling that only reads the project, email and universe fields.

Custom roles exist at project scope (`projects/*/roles`); the organization-scoped form is
not implemented. IAM policies for other services are held
by those services through a shared mixin, so `setIamPolicy` on a bucket, a key ring or a
repository all behave the same way.

**Federation** is full CRUD on all four families — workforce pools and their providers at
`locations/global/workforcePools`, workload identity pools and their providers at
`projects/{p}/locations/global/workloadIdentityPools` — with the soft delete and `undelete`
the real API has on both pools and providers. `google.subject` is required (as it is on
Google Cloud), and a workforce provider without `google.posix_username` is refused. An OIDC
`clientSecret` is reduced to a thumbprint rather than echoed.

Ids follow the real API's rules rather than the looser generic one, because the difference
only surfaces at apply time against S3NS: a workforce pool id is 6–63 characters, a workload
pool or provider id 4–32, lowercase letters, digits and inner hyphens only, and the `gcp-`
prefix is reserved. [STS](sts.md) resolves an
exchange audience against these pools, so a typo'd audience fails locally.

Not implemented: provider keys, pool subjects, namespaces and managed identities,
`setAttestationRules`, SCIM tenants, and the OIDC web-SSO login flow — the last needs a real
identity provider and a browser.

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
> **real** `iam.s3nsapis.fr`, which resolves publicly — `TF_LOG=DEBUG` shows
> `Host: iam.s3nsapis.fr` on the request. The emulator never sees it.
>
> So an IAM resource in a configuration you believe is pointed at localhost leaves your machine.
> What goes with it depends on how you built the provider block:
>
> - **With `minis3ns tf-provider`**, `access_token = "minis3ns-local"` is set, so the call is
>   rejected at the far end. The request body still goes out — service account id, display name,
>   project id, the custom role's permission list — along with your source IP.
> - **With your own `provider "google"` block and no `access_token`**, the provider falls back to
>   application-default credentials. A **real bearer token** is then sent to a real sovereign-cloud
>   endpoint.
>
> To contain it, pin the name locally before you apply:
>
> ```bash
> minis3ns dns | sudo tee -a /etc/hosts    # maps *.s3nsapis.fr to 127.0.0.1
> ```
>
> IAM *bindings* on other services (`google_storage_bucket_iam_member`,
> `google_kms_crypto_key_iam_member`, and the rest) are generated resources that call those
> services' own endpoints, so they work normally. So do the federation resources below —
> but through different arguments.

> **One API, three endpoint arguments.** `google_iam_workforce_pool` and its provider read
> `iam_workforce_pool_custom_endpoint`; `google_iam_workload_identity_pool` and its provider
> read `iam_beta_custom_endpoint`. **Neither responds to `iam_custom_endpoint`** — set only
> that one and both go to the real `iam.s3nsapis.fr` instead. `minis3ns tf-provider` emits
> all three, pointing at the same `/iam/v1/` root.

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

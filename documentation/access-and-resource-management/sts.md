# Security Token Service

> **Endpoint** `sts.s3nsapis.fr` · **Version** `v1` · **Local root** `/sts/v1/`
> **Terraform** *(pools and providers live on [IAM](iam.md))* · **gcloud** *(not overridable)*
> **Also covers** Workforce Identity Federation, Workload Identity Federation

## What it is

The Security Token Service exchanges an external credential — an OIDC token from your identity
provider, a SAML assertion, a token from another cloud — for a short-lived S3NS token. It is
the front door for every human and every workload on Cloud de Confiance.

The *configuration* behind it — pools and providers — lives on the IAM API. This page covers
the exchange; [IAM](iam.md) covers the resources.

## On Cloud de Confiance

This is one of the largest differences from Google Cloud, and it is structural rather than a
missing feature:

- **Only identities from external identity providers are accepted.** There is no Cloud
  Identity, no Google Workspace, no `@gmail.com` principal. Every human signs in through
  **Workforce Identity Federation**; every workload outside the platform authenticates through
  **Workload Identity Federation**.
- The "just use my Google account" path in most Google Cloud tutorials has no equivalent, and
  an application assuming application-default credentials from a logged-in user has to be
  reworked before it runs here.
- Tokens are issued for the `s3nsapis.fr` universe and are not interchangeable with Google
  Cloud tokens.

### Who builds it

Worth being explicit, because it is not what a Google Cloud habit expects. **S3NS hands over
two things and no more:** an empty organization resource, and a temporary *bootstrap ID* from
a Cloud de Confiance IdP holding Organization Administrator and nothing else.

Everything after that is yours:

1. grant the bootstrap ID the `IAM Workforce Pool Admin` role — it does not have it
2. create the workforce identity pool, at the **organization** level
3. add your IdP as a provider
4. configure the attribute mapping, **including `google.posix_username`**
5. generate a login config against
   `locations/global/workforcePools/POOL_ID/providers/PROVIDER_ID`

So federation is customer-authored configuration that can be wrong — which is why minis3ns
models it.

Sources: <https://documentation.s3ns.fr/docs/get-started-tpc/set-up-identity-provider>,
<https://documentation.s3ns.fr/docs/overview/tpc-key-differences>

## In minis3ns

Three endpoints:

- `POST /v1/token` — the RFC 8693 token exchange, for both the workforce and workload flow.
- `POST /v1/introspect` — token introspection.
- `POST /token` — the OAuth2 client-credentials form some SDKs use. A different handler from
  the exchange above, not an alias for it.

**The audience is resolved; the subject token is not.** If the audience names a pool —

```
locations/global/workforcePools/POOL/providers/PROVIDER
//iam.s3nsapis.fr/locations/global/workforcePools/POOL/providers/PROVIDER
//iam.s3nsapis.fr/projects/P/locations/global/workloadIdentityPools/POOL/providers/PROVIDER
```

— the pool and provider must exist and be neither deleted nor disabled, or the exchange is
refused. That catches a typo in the string `gcloud iam workforce-pools create-login-config`
bakes into every login config, and the project **number** form every workload credential file
carries is resolved too. An audience that names no pool is accepted unchanged, so a
placeholder still works: the emulator gets strict only once you have told it which pool you
mean.

**Everything else about the credential is unchecked.** The subject token's issuer, signature,
audience and expiry are not validated — it is not even read — and the returned token is
`minis3ns.sts.<base64 of unsigned claims>`, not a signed JWT. Nothing on the request side ever
reads a token either: you can drop the `Authorization` header entirely and every call still
succeeds. What this proves is that your client completes the exchange and carries the result
into a subsequent call, and that your audience resolves — not that your federation is secure.

Not implemented: the OIDC web-SSO login flow, provider keys and pool subjects. Those need a
real identity provider and a browser.

In transparent mode `sts.s3nsapis.fr` serves both paths. `minis3ns dns` also writes an
`oauth2.s3nsapis.fr` line into `/etc/hosts` — useful for pinning the name away from the real
host, but the gateway does not route on it, so point clients at `sts.s3nsapis.fr`.

STS is exempt from the Service Usage gate: a project that could not exchange a token could
never enable anything.

## Terraform

The pools and providers are IAM resources, and they reach the emulator through **their own**
endpoint arguments — see [IAM](iam.md). `minis3ns tf-provider` emits all of them.

```hcl
resource "google_iam_workforce_pool" "corp" {
  workforce_pool_id = "docs-corp"
  parent            = "organizations/123456789"
  location          = "global"
  display_name      = "Corporate identities"
}

resource "google_iam_workforce_pool_provider" "okta" {
  workforce_pool_id = google_iam_workforce_pool.corp.workforce_pool_id
  location          = google_iam_workforce_pool.corp.location
  provider_id       = "docs-okta"

  attribute_mapping = {
    "google.subject"        = "assertion.sub"
    "google.posix_username" = "assertion.sub.split('@')[0]"
  }

  oidc {
    issuer_uri = "https://example.okta.com"
    client_id  = "minis3ns"

    client_secret {
      value {
        plain_text = "not-a-real-secret"
      }
    }
  }
}
```

The client secret is accepted and reduced to a thumbprint, as the real API does — it is
never returned by a read or a list, and never written to a persisted snapshot.

Drop `google.posix_username` and the apply fails locally with `federation-posix-username` —
the mapping is optional on Google Cloud and required here, and without it a federated user
cannot SSH to a VM.

For workloads outside the platform — a CI pipeline, a VM in another cloud — use a workload
identity pool instead; it does not need the posix mapping, because those identities never SSH:

```hcl
resource "google_iam_workload_identity_pool" "ci" {
  workload_identity_pool_id = "docs-ci"
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.ci.workload_identity_pool_id
  workload_identity_pool_provider_id = "docs-github"

  attribute_mapping = {
    "google.subject" = "assertion.sub"
  }

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}
```

To exercise the exchange after applying:

```bash
curl -s -X POST localhost:4599/sts/v1/token \
  -H 'Content-Type: application/json' \
  -d '{
        "grantType": "urn:ietf:params:oauth:grant-type:token-exchange",
        "audience": "//iam.s3nsapis.fr/locations/global/workforcePools/docs-corp/providers/docs-okta",
        "scope": "https://www.googleapis.com/auth/cloud-platform",
        "requestedTokenType": "urn:ietf:params:oauth:token-type:access_token",
        "subjectTokenType": "urn:ietf:params:oauth:token-type:jwt",
        "subjectToken": "external-idp-token"
      }'
```

`subjectToken` is a placeholder — **never paste a real IdP assertion here.** minis3ns
discards it unread, but a snapshot or a local proxy log would keep it.

Misspell the pool or provider in that audience and the exchange is refused, which is the
failure you would otherwise meet on the real platform. So is an audience naming a pool or
provider that is deleted or disabled — the login config that outlived its pool.

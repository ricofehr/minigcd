# Service Account Credentials

> **Endpoint** `iamcredentials.s3nsapis.fr` · **Version** `v1` · **Local root** `/iamcredentials/v1/`
> **Terraform** *(no custom endpoint argument)* · **gcloud** `api_endpoint_overrides/iamcredentials`

## What it is

The Service Account Credentials API mints short-lived credentials for a service account
without handing out a long-lived key: an OAuth 2 access token, or a signed OIDC ID token. It
is the mechanism behind service account impersonation, and behind every client library that
authenticates from a key file.

## On Cloud de Confiance

- Tokens are scoped to the S3NS universe. A client that has not been told
  `universe_domain = "s3nsapis.fr"` will refuse to use them before it even makes a call — the
  Google SDKs compare `credentials.universe_domain` against the client's configured universe
  and abort on mismatch.
- Only federated identities can be impersonated, since there is no Cloud Identity directory
  behind the principals.

Source: <https://documentation.s3ns.fr/iam/docs/tpc-differences>

## In minis3ns

Two methods are implemented, both on the `projects/-/serviceAccounts/{email}` form the client
libraries use:

- `generateAccessToken` — returns a bearer token and an expiry.
- `generateIdToken` — returns a token for a requested audience. It is the same opaque value
  as `generateAccessToken`, not a signed JWT: there are no `aud` or `exp` claims to inspect.

**The tokens are structurally valid and cryptographically meaningless.** They parse, they carry
the right claims and expiries, and the emulator accepts any credential on any subsequent call
without verifying it. Nothing here proves an impersonation chain would be permitted on real
S3NS — it proves your client is wired correctly and can complete the flow.

This service is exempt from the Service Usage gate, along with Resource Manager, STS and
Service Usage itself: gating the API that mints credentials would deadlock a fresh project.

## Terraform

There is no Terraform resource for this API — it mints credentials at request time rather than
managing anything, so there is nothing to declare. The provider consumes it through the
`google_service_account_access_token` *data source*, and `gcloud` through `--impersonate-service-account`.

### Validate against minis3ns

The service account has to exist first — see [IAM](iam.md):

```bash
curl -s -X POST "localhost:4599/iam/v1/projects/s3ns:docs-demo-project/serviceAccounts" \
  -H 'Content-Type: application/json' -d '{"accountId":"docs-app"}'

SA=docs-app@docs-demo-project.s3ns.iam.gserviceaccount.com
curl -s -X POST \
  "localhost:4599/iamcredentials/v1/projects/-/serviceAccounts/$SA:generateAccessToken" \
  -H 'Content-Type: application/json' \
  -d '{"scope":["https://www.googleapis.com/auth/cloud-platform"],"lifetime":"3600s"}'
```

### Provision on S3NS

Nothing to provision. Grant the caller `roles/iam.serviceAccountTokenCreator` on the target
service account with `google_service_account_iam_member`, and the API is reachable.

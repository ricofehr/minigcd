# Security Token Service

> **Endpoint** `sts.s3nsapis.fr` · **Version** `v1` · **Local root** `/sts/v1/`
> **Terraform** *(no custom endpoint argument)* · **gcloud** *(not overridable)*
> **Also covers** Workforce Identity Federation, Workload Identity Federation

## What it is

The Security Token Service exchanges an external credential — an OIDC token from your identity
provider, a SAML assertion, a token from another cloud — for a short-lived S3NS token. It is
the front door for every human and every workload on Cloud de Confiance.

## On Cloud de Confiance

This is one of the largest differences from Google Cloud, and it is structural rather than a
missing feature:

- **Only identities from external identity providers are accepted.** There is no Cloud
  Identity, no Google Workspace, no `@gmail.com` principal. Every human signs in through
  **Workforce Identity Federation**; every workload outside the platform authenticates through
  **Workload Identity Federation**.
- That means the "just use my Google account" path used in most Google Cloud tutorials has no
  equivalent, and an application that assumes application-default credentials from a logged-in
  user has to be reworked before it runs here.
- Tokens are issued for the `s3nsapis.fr` universe and are not interchangeable with Google
  Cloud tokens.

Source: <https://documentation.s3ns.fr/docs/overview/tpc-key-differences>

## In minis3ns

Three endpoints:

- `POST /v1/token` — the RFC 8693 token exchange. Accepts a `subject_token` of any type and
  returns an access token, so both the workforce and the workload flow complete.
- `POST /v1/introspect` — token introspection.
- `POST /token` — the OAuth2 client-credentials form some SDKs use to fetch a bearer
  token. A different handler from the exchange above, not an alias for it.

**Every credential is accepted.** The emulator does not validate the subject token's issuer,
signature, audience or expiry, and it does not check that a workforce pool or provider exists.
What this proves is that your client can complete the exchange and carry the result into a
subsequent API call — not that your federation configuration is correct.

In transparent mode `sts.s3nsapis.fr` serves both paths, so service-account-key and
federation flows complete without any client change. `minis3ns dns` also writes an
`oauth2.s3nsapis.fr` line into `/etc/hosts` — useful for pinning the name away from the
real host, but the gateway does not route on it, so a client that posts to
`oauth2.s3nsapis.fr/token` gets a 404. Point it at `sts.s3nsapis.fr` instead.

STS is exempt from the Service Usage gate: a project that could not exchange a token could
never enable anything.

## Terraform

Pool and provider resources (`google_iam_workforce_pool`,
`google_iam_workload_identity_pool`) live on the **IAM** API, and minis3ns does not implement
those routes — it emulates the token exchange itself, not the federation configuration. So
there is no Terraform block to validate here.

### Validate against minis3ns

```bash
curl -s -X POST localhost:4599/sts/v1/token \
  -H 'Content-Type: application/json' \
  -d '{
        "grantType": "urn:ietf:params:oauth:grant-type:token-exchange",
        "audience": "//iam.s3nsapis.fr/locations/global/workforcePools/docs/providers/oidc",
        "scope": "https://www.googleapis.com/auth/cloud-platform",
        "requestedTokenType": "urn:ietf:params:oauth:token-type:access_token",
        "subjectTokenType": "urn:ietf:params:oauth:token-type:jwt",
        "subjectToken": "external-idp-token"
      }'
```

### Provision on S3NS

Create the pool and provider with `google_iam_workforce_pool` and
`google_iam_workforce_pool_provider` against real S3NS. The same exchange then works
against the real `sts.s3nsapis.fr`, with a genuine token from your identity provider in
`subjectToken` — do not send a real token to the emulator, which discards it unread.

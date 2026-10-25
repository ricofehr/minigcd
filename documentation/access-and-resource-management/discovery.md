# API Discovery Service

> **Endpoint** `discovery.s3nsapis.fr` · **Version** `v1` · **Local root** `/discovery/v1/`
> **Terraform** *(no custom endpoint argument)* · **gcloud** *(not overridable)*

## What it is

The Discovery Service publishes machine-readable descriptions of the other APIs: a directory of
what exists, and a document per API giving its root URL, base path and methods. Generated
client libraries and some CLI tooling read it to find out where to send requests.

## On Cloud de Confiance

- The directory lists the Cloud de Confiance catalog — roughly 45 products — not Google
  Cloud's ~200. minis3ns lists only the APIs it emulates.
- Every document points at `*.s3nsapis.fr`, so a client that bootstraps from discovery lands on
  the S3NS universe rather than `googleapis.com`.

Source: <https://documentation.s3ns.fr/docs/discovery>

## In minis3ns

Two read-only endpoints:

- `GET /discovery/v1/apis` — the directory, optionally filtered by `?name=`.
- `GET /discovery/v1/apis/{api}/{version}/rest` — the document for one API.

Both are **generated rather than stored**: the directory comes from
`minis3ns/domain/catalog.py`, and a document's method list comes from the live route table, so
a discovery document cannot claim a method the emulator does not serve.

The documents are thinner than Google's — per-method parameters and resource schemas are not
described, because the emulator has no schema registry to describe them from; the common query
parameters (`alt`, `prettyPrint`, `quotaUser`) are. They carry what a client uses to *reach*
an API (`rootUrl`, `basePath`, `servicePath`, `universeDomain`) and an honest list of methods.

One detail worth knowing: `basePath` reflects **how you are attached**. In endpoint-override
mode it is the synthetic root (`/pubsub/v1/`), because the native root only works when the
`Host` header identifies the service; in transparent mode it is the native one.

## Terraform

There is no Terraform resource — the service is read-only and manages nothing.

### Validate against minis3ns

```bash
# every emulated API, and where to reach it
curl -s localhost:4599/discovery/v1/apis | jq '.items[] | {name, discoveryRestUrl}'

# one API's document
curl -s localhost:4599/discovery/v1/apis/cloudkms/v1/rest | jq '{baseUrl, universeDomain}'
```

### Provision on S3NS

Nothing to provision — the service is always on.

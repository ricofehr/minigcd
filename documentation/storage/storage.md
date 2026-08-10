# Cloud Storage

> **Endpoint** `storage.s3nsapis.fr` · **Version** `v1` · **Local root** `/storage/v1/`
> **Terraform** `storage_custom_endpoint` · **gcloud** `api_endpoint_overrides/storage`

## What it is

Object storage: buckets holding objects, with metadata, IAM, and a range of upload protocols.
Usually the first service an application touches and the one most likely to be exercised
heavily in tests.

## On Cloud de Confiance

- **`u-france-east1` is the only location** (`single-region`). The multi-region and
  dual-region locations that Google Cloud offers — `EU`, `US`, `ASIA`, `NAM4`, `EUR4` — do not
  exist, and a bucket asking for one is refused. This is the single most common first failure
  when moving a configuration across, because `location = "EU"` looks obviously correct for a
  European deployment.
- There is no inter-region redundancy to configure, so the durability story is zonal within one
  region.

Source: <https://documentation.s3ns.fr/storage/docs/tpc-differences>

## In minis3ns

Buckets and objects with real payload storage — this is one of the services where the data
plane is genuine, not stubbed. Implemented: bucket CRUD and IAM, object upload via simple
media, multipart and **chunked resumable** upload, download, copy, delete, and listing with
`prefix` and `delimiter` so "directory" listings behave.

Objects are held in an object store that is in-memory by default and on the filesystem when
`MINIS3NS_PERSIST` is set; `POST /_minis3ns/reset` clears both the metadata and the payloads,
so a test that resets really does start clean.

The `mediaLink` returned on an object points back at the emulator rather than at
`storage.s3nsapis.fr`, because `google-cloud-storage` follows that link literally when
downloading — in endpoint-override mode it has to resolve locally.

Not implemented: `compose`, object lifecycle management, retention policies, versioning,
notifications and signed URLs.

## Terraform

```hcl
resource "google_storage_bucket" "assets" {
  name          = "docs-assets-bucket"
  location      = "u-france-east1"
  force_destroy = true

  uniform_bucket_level_access = true
}

resource "google_storage_bucket_object" "readme" {
  name    = "readme.txt"
  bucket  = google_storage_bucket.assets.name
  content = "bonjour le cloud de confiance"
}
```

`location = "EU"` here fails locally with `single-region`, naming `u-france-east1` as the
replacement — before a deploy would have failed against real S3NS.

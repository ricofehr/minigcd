# Artifact Registry

> **Endpoint** `artifactregistry.s3nsapis.fr` · **Version** `v1` · **Local root** `/artifactregistry/v1/`
> **Terraform** `artifact_registry_custom_endpoint` · **gcloud** `api_endpoint_overrides/artifactregistry`

## What it is

Artifact Registry stores build outputs — container images, OS packages, language packages —
in repositories with IAM, so a GKE cluster or a VM can pull what your pipeline pushed.

## On Cloud de Confiance

- **Three formats only** (`artifact-format`): **Docker**, **Apt** and **Yum**. Maven, npm,
  Python, Go, KFP and generic repositories do not exist — which matters if your pipeline
  publishes language packages, because there is no managed place to put them.
- **Standard repositories only** (`artifact-mode`). Remote repositories (pull-through caches of
  an upstream registry) and virtual repositories (a single endpoint fronting several) are both
  unavailable. If your build depends on a remote repository to reach Docker Hub or PyPI, that
  pattern has to be replaced.
- **No cleanup policies** (`artifact-cleanup`) — retention has to be managed externally.
- **No vulnerability scanning**: Artifact Analysis is unavailable.
- **No GPG keys** for Apt and Yum repositories.
- **The registry domain is `s3nsregistry.fr`, not `pkg.dev`.** An image is
  `u-france-east1-docker.s3nsregistry.fr/PROJECT/REPO/IMAGE`. Every Dockerfile, deployment
  manifest and CI config that hardcodes a registry host needs changing.
- **Client tooling is limited** to the Docker CLI, `crictl`, the Apt client and the Yum client.

Source: <https://documentation.s3ns.fr/artifact-registry/docs/tpc-differences>

## In minis3ns

Implemented: repository CRUD with IAM, and packages, versions, tags and `dockerImages`
underneath. `files` is routed but always empty — files appear on a real registry as a side
effect of a push, which the emulator does not implement.

The `registryUri` returned on a repository is the real S3NS form, so anything that
interpolates it into an image reference is validated.

**Control plane only — `docker push` does not work.** The Docker Registry v2 blob protocol
(uploads, manifests, layer content) is not implemented, so there is nothing to push to and
nothing to pull. Packages and versions exist as records you can create through the emulator's
own routes so that listing, tagging and deletion are testable; on real Artifact Registry they
appear as a side effect of a push.

If you need a working registry locally, run `registry:2` in Docker alongside; minis3ns tells
you that your repository configuration, IAM bindings and image URIs are correct for S3NS.

The three format and mode restrictions are enforced whether the client sends the enum by name
(`"NPM"`) or by number (`3`), because the generated client libraries send numbers.

## Terraform

```hcl
resource "google_artifact_registry_repository" "images" {
  repository_id = "docs-images"
  location      = "u-france-east1"
  format        = "DOCKER"
  description   = "Application images"
}
```

Add `docker_config { immutable_tags = true }` if you want tags to be immutable — declaring the
block with `false` is a no-op the provider does not send, and it will read back as drift.

`format = "NPM"` fails with `artifact-format`, and
`mode = "REMOTE_REPOSITORY"` with `artifact-mode` — both before an apply against real S3NS
would have.

The resulting repository is reachable at
`u-france-east1-docker.s3nsregistry.fr/docs-demo-project/docs-images`.

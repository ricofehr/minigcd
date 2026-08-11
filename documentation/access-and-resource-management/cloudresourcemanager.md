# Resource Manager

> **Endpoint** `cloudresourcemanager.s3nsapis.fr` · **Versions** `v3`, `v1` · **Local root** `/cloudresourcemanager/v3/`
> **Terraform** `resource_manager_custom_endpoint` · **gcloud** `api_endpoint_overrides/cloudresourcemanager`

## What it is

Resource Manager owns the container hierarchy — organizations, folders and projects — and the
IAM policy attached to each. Almost every other API needs a project to exist before it will
answer, so this is the first service a new environment touches.

## On Cloud de Confiance

- **Every project id carries the `s3ns:` prefix.** `demo-project` on Google Cloud is
  `s3ns:demo-project` here, and the prefix is part of the id, not a display convention: it
  appears in resource names, in `connectionName` strings and in the console. Enforced by the
  `project-prefix` parity rule.
- **Organizations are not linked to Google Workspace or Cloud Identity.** The platform
  operator hands you an empty organization resource when your tenancy is created; you cannot
  create one, and there is no directory behind it. Identity comes from Workforce and Workload
  Identity Federation instead — see [Security Token Service](sts.md).
- **Single region.** There is no multi-region or cross-region failover for anything the
  hierarchy contains.
- Preview features are not available.

Source: <https://documentation.s3ns.fr/resource-manager/docs/tpc-differences>

## In minis3ns

Projects and folders are full CRUD at `v3`, with `getIamPolicy` / `setIamPolicy` /
`testIamPermissions` on projects.

Two behaviours worth knowing, because they are deliberate and they differ:

- **A project you create explicitly gets only the default APIs enabled** —
  Resource Manager, Service Usage, IAM, SA Credentials and STS. Everything else answers
  `service-usage` until you enable it. That reproduces the missing `gcloud services enable`
  where it actually bites, in infrastructure-as-code.
- **A project the emulator auto-creates**, because some request named one that did not exist,
  gets *every* API enabled. You never asked for that project, so being made to bootstrap it
  would be friction with no fidelity gain.

There is no organization resource and no folder hierarchy traversal: a folder is a flat record.
`testIamPermissions` answers yes to everything, since the emulator never checks authorization.

The `v1` project lifecycle is implemented as well as `v3` — create, read, update, delete, the
operation poll and the three IAM policy methods — because older tooling still calls it, and
because `google_project_iam_member` and its siblings are handwritten resources that speak only
`v1`. The policy is stored per project rather than per version, so a binding set through one
is visible through the other.

## Terraform

> ### `google_project` does not complete against the emulator
>
> The create and the read both succeed, but the provider then stalls inside its own
> project-creation state machine — it expects billing, quota and organization services that
> Cloud de Confiance does not expose and minis3ns does not emulate. The apply hangs rather than
> failing.
>
> In practice this matters less than it sounds: on Cloud de Confiance projects are normally
> created by the platform operator or by `gcloud`, not by Terraform, because the organization
> is provisioned for you. Create the project first, then let Terraform manage what is inside
> it.

### Validate against minis3ns

```bash
curl -s -X POST localhost:4599/cloudresourcemanager/v3/projects \
  -H 'Content-Type: application/json' \
  -d '{"projectId":"s3ns:docs-demo-project","displayName":"docs demo"}'
```

Everything *inside* a project does work through Terraform, including the enablement that an
explicitly created project needs:

```hcl
resource "google_project_service" "storage" {
  project                    = "s3ns:docs-demo-project"
  service                    = "storage.s3nsapis.fr"
  disable_dependent_services = false
  disable_on_destroy         = false
}
```

That block is the half people forget: an explicitly created project starts with almost nothing
enabled, exactly as on real S3NS.

### Provision on S3NS

```hcl
resource "google_project" "app" {
  project_id      = "s3ns:docs-demo-project"
  name            = "docs demo"
  folder_id       = "folders/123456789"
  deletion_policy = "DELETE"
}
```

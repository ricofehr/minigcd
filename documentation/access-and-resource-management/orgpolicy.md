# Organization Policy Service

> **Endpoint** `orgpolicy.s3nsapis.fr` · **Version** `v2` · **Local root** `/orgpolicy/v2/`
> **Terraform** `org_policy_custom_endpoint` · **gcloud** `api_endpoint_overrides/orgpolicy`

## What it is

Organization Policy applies constraints to a project, folder or organization — "VMs may not
have external IPs", "resources may only be created in these locations". Policies are inherited
down the hierarchy, and the effective policy at any node is the result of merging the chain.

## On Cloud de Confiance

- The constraint catalog is smaller, because a constraint about a product Cloud de Confiance
  does not offer has nothing to constrain.
- Location constraints such as `constraints/gcp.resourceLocations` have exactly one legal
  value, `u-france-east1`, so they are a formality rather than a control — the platform already
  guarantees it.
- Preview constraints are not available.

Source: <https://documentation.s3ns.fr/resource-manager/docs/tpc-differences>

## In minis3ns

Policies are full CRUD on all three parent types (`projects/*`, `folders/*`,
`organizations/*`), keyed by constraint name, plus custom constraints on organizations.

`getEffectivePolicy` is the part with real behaviour rather than storage: it walks up the
hierarchy nearest-ancestor first, merging rules, and stops when it meets `reset: true` or
`inheritFromParent: false`. Getting that wrong is why an inherited policy appears to do
nothing, so it is worth being able to test.

The built-in constraint list is short and deliberately S3NS-shaped —
`gcp.resourceLocations`, `compute.vmExternalIpAccess`, `compute.requireShieldedVm`,
`iam.disableServiceAccountKeyCreation`, `storage.uniformBucketLevelAccess`.

**Policies are stored, not enforced.** Setting `compute.requireShieldedVm` does not make the
emulator reject an unshielded VM. The S3NS restrictions that *are* enforced live in the parity
rules, not here. The emulator also models no folder tree, so a project resolves against itself
and the organization it names, which is enough to show inheritance working without inventing a
hierarchy you never created.

## Terraform

```hcl
resource "google_org_policy_policy" "shielded_vm" {
  name   = "projects/s3ns:docs-demo-project/policies/compute.requireShieldedVm"
  parent = "projects/s3ns:docs-demo-project"

  spec {
    rules {
      enforce = "TRUE"
    }
  }
}
```

The policy `name` must start with its `parent`; a mismatch is rejected with a message saying
so, rather than creating an orphan.

# Google Kubernetes Engine

> **Endpoint** `container.s3nsapis.fr` · **Version** `v1` · **Local root** `/container/v1/`
> **Terraform** `container_custom_endpoint` · **gcloud** `api_endpoint_overrides/container`

## What it is

GKE runs managed Kubernetes clusters. On Cloud de Confiance it runs them in exactly one mode,
which removes most of the API surface people are used to.

## On Cloud de Confiance

- **Autopilot only** (`cluster-mode`). GKE Standard clusters do not exist, so there are no
  node pools to create, size or upgrade — the control plane owns the nodes. A configuration
  without `enable_autopilot` is refused.
- **VPC-native clusters only** (`vpc-native`). Route-based clusters are unavailable, so
  `ip_allocation_policy` with `use_ip_aliases = false` is refused.
- **Release channels: Stable and Regular** (`release-channel`). There is no Rapid channel and
  no unchannelled cluster.
- **No default network**, inherited from Compute Engine: the cluster's VPC has to exist first
  (`default-network`).
- Pod density is capped at 32 pods per node.
- The workload identity pool uses the S3NS domain — `PROJECT.s3ns.svc.id.goog`, not
  `svc.id.goog`. Anything that constructs that string needs changing.

Source: <https://documentation.s3ns.fr/kubernetes-engine/docs/tpc-differences>

## In minis3ns

Cluster lifecycle — create, get, list, update, `setResourceLabels`, delete — plus operations
and `serverConfig`, which advertises only the Stable and Regular channels.

A created cluster is deliberately *fat*: it returns the full set of config blocks a real
Autopilot cluster always has (`networkConfig`, `addonsConfig`, `autoscaling` with
`autoprovisioningNodePoolDefaults`, `loggingConfig`, `monitoringConfig`, and a dozen more).
That is not padding — the Terraform provider's cluster read dereferences those blocks without
nil checks, and a thin response **panicked the provider process** twice during development.

Private clusters, control-plane authorized networks and CMEK on etcd are echoed rather than
defaulted, because each one otherwise reads back as a change the plan can never apply — an
unset `masterIpv4CidrBlock` forces replacement every time. Both spellings are honoured and
both answer the same thing: the current API keeps control-plane reachability and the
authorized ranges under `controlPlaneEndpointsConfig.ipEndpointsConfig`, which is where the
Terraform provider sends and reads them, while `privateClusterConfig.enablePrivateEndpoint`
and `masterAuthorizedNetworksConfig` are the older names for the same settings.

The `cluster-mode` check reads `autopilot.enabled` only, so `initialNodeCount` and
`nodePools` in the request body are accepted and ignored rather than refused. Real S3NS
rejects them; do not rely on the emulator to catch that one.

**Control plane only — there is no Kubernetes API behind a cluster.** It gets an endpoint, a
CA certificate and a `RUNNING` status, but `kubectl` will not talk to it. If you need a real
cluster locally, run kind or k3d alongside; what minis3ns gives you is that your Terraform,
your IAM wiring and your cluster configuration are valid for S3NS.

## Terraform

> **Endpoint shape.** `container_custom_endpoint` is the one generated *without* a version segment —
> `http://localhost:4599/container/` — because the provider appends `v1/` itself.
> Including it produces a doubled path and a 404. `minis3ns tf-provider` gets this right;
> hand-written overrides usually do not.

```hcl
resource "google_container_cluster" "autopilot" {
  name             = "docs-cluster"
  location         = "u-france-east1"
  enable_autopilot = true

  release_channel {
    channel = "REGULAR"
  }

  network    = google_compute_network.vpc.name
  subnetwork = google_compute_subnetwork.subnet.name

  ip_allocation_policy {}

  deletion_protection = false
}
```

Autopilot clusters are **regional**: `location` must be `u-france-east1`, not a zone. Dropping
`enable_autopilot` produces a Standard cluster and is refused with `cluster-mode`; setting
`channel = "RAPID"` is refused with `release-channel`.

This block depends on the `google_compute_network` / `google_compute_subnetwork` in
[Compute Engine](compute.md).

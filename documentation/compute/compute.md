# Compute Engine

> **Endpoint** `compute.s3nsapis.fr` · **Version** `v1` · **Local root** `/compute/v1/`
> **Terraform** `compute_custom_endpoint` · **gcloud** `api_endpoint_overrides/compute`
> **Also covers** Hyperdisk · Cloud GPUs · Shielded VM · Container-Optimized OS · Virtual Private Cloud ·
> Cloud Load Balancing · Google Cloud Armor · Cloud Next Generation Firewall · Cloud NAT ·
> Cloud Router · Cloud VPN · Cloud Interconnect · Network Service Tiers · Private Service Connect

## What it is

Compute Engine is the largest API in the catalog by far, and fourteen catalogued Cloud de
Confiance products are resources inside it rather than services of their own. Hyperdisk is a
disk type, Cloud Armor is `securityPolicies`, Cloud NAT is a block inside a `routers` resource,
and the whole of VPC networking — networks, subnetworks, firewalls, routes, load balancers — is
`compute/v1`. If you are looking for one of those products, this is its page.

## On Cloud de Confiance

The Compute restrictions are the ones most likely to fire, because a configuration copied from
a Google Cloud tutorial almost never names hardware that exists here.

**Hardware**

- **Machine types: C4, C3, M3, one Edge A3 and four A3 High** (`machine-type`). No E2, N2,
  N4 — if you want something small, S3NS recommends C3 or C4. No bare metal and no local-SSD
  (`-lssd`) shapes. Arm machine types do not exist at all (`architecture`).
- **Disks: Hyperdisk Balanced only** (`disk-type`). No `pd-standard`, `pd-balanced` or
  `pd-ssd` — every `pd-*` type is refused.
- **GPUs: NVIDIA H100 only, and only on `a3-edgegpu-8g-nolssd` and
  `a3-highgpu-{1,2,4,8}g-nolssd`** (`accelerator`). No TPUs.
- **Spot VMs yes, preemptible VMs no** (`cost-optimization`). Spot is available on every
  series; a Spot instance defaults to `onHostMaintenance: TERMINATE` and no automatic restart,
  and asking it to migrate or restart is invalid, as on Google Cloud. `preemptible: true` on
  its own, the legacy form, is refused; alongside `provisioningModel: SPOT` it is accepted.
- **No Confidential VMs** (`confidential`). Shielded VM is available and is the supported
  hardening option.

**Networking**

- **No default network is created.** A fresh project on Google Cloud gets one; here every VPC
  must be created explicitly, and referring to a network that does not exist is refused
  (`default-network`).
- **Regional load balancers only** (`load-balancer-scope`). Global backend services, URL maps,
  target proxies and forwarding rules do not exist. This is the restriction that breaks most
  copied load-balancing configurations.
- **Premium network tier only** (`network-tier`). There is no Standard Tier. The emulator
  checks this on forwarding rules; a reserved address asking for `STANDARD` is accepted
  locally and would be refused by real S3NS.
- **No backend buckets and no Cloud CDN** (`backend-type`); no serverless NEGs.
- **No Google-managed certificates and no Certificate Manager** (`certificate-manager`) —
  upload a self-managed certificate.
- **Cloud Armor Standard only** (`armor-tier`): no Adaptive Protection, bot management,
  threat intelligence, address groups or reCAPTCHA, and only regional external Application
  Load Balancer policies — no edge or network-edge policies.
- **Cloud NGFW Essentials and Standard only** (`ngfw-tier`): no TLS inspection, intrusion
  prevention, URL filtering, firewall endpoints or security profile groups.
- **Dedicated and Partner Interconnect only** (`interconnect-type`) — no Cross-Cloud
  Interconnect, whether asked for by type or by a `remoteLocation`. Partner Interconnect is a
  `PARTNER` *attachment*; an interconnect of type `PARTNER` belongs to the provider and is
  refused.
- Global resources still exist as a concept, but a "global" resource is scoped to
  `u-france-east1`.

Sources: <https://documentation.s3ns.fr/compute/docs/tpc-differences>,
<https://documentation.s3ns.fr/load-balancing/docs/tpc-differences>,
<https://documentation.s3ns.fr/armor/docs/tpc-differences>,
<https://documentation.s3ns.fr/firewall/docs/tpc-differences>

## In minis3ns

Implemented: instances (with `start`/`stop`/`reset`, `setMachineType`, `setMetadata`,
`setLabels`, `attachDisk`/`detachDisk`, `aggregatedList`), disks with resize and snapshots,
images including `getFromFamily`, the machine/disk/accelerator type catalogues, networks,
subnetworks, firewalls, routes, addresses (with `setLabels`), instance templates, unmanaged
instance groups (with `addInstances`/`removeInstances`/`setNamedPorts`), managed instance
groups, and zonal, regional and global operations.

A managed group materialises the instance group it owns, under the same name, because that is
the link a load-balancer backend points at. Instance templates answer to their numeric id as
well as their name — the Terraform provider reads back the id the insert returned, never the
name it sent. A subnetwork keeps its `logConfig` (VPC flow logs) and, for a proxy-only subnet,
its `role`. A boot disk reports the image its family resolved to, not the family path.

Public images are published under the project names S3NS documents —
`s3ns-system:debian-cloud`, `s3ns-system:ubuntu-os-cloud`, `s3ns-system:rocky-linux-cloud` and
`s3ns-system:cos-cloud` — and the bare Google Cloud names (`debian-cloud`, …) still resolve.
Whichever form a request uses is the one the image, and a disk built from it, reports back, so
a Terraform configuration converges with either.

Networking additions: regional `healthChecks`, `backendServices`, `urlMaps`, target HTTP/HTTPS/
TCP proxies, `forwardingRules`, `sslCertificates`, `targetPools` and `securityPolicies` with
their rules; global `networkFirewallPolicies` with rules and associations; `routers` carrying
Cloud NAT, `vpnGateways`, `externalVpnGateways`, `vpnTunnels`, `interconnects` and
`interconnectAttachments`.

**Control plane only — nothing boots.** A VM moves through the real status values
(`RUNNING` → `TERMINATED` → `RUNNING`), gets an address allocated from its subnet, an ephemeral
external IP when an access config asks for one, and a boot disk materialised as a genuine
`disks` resource so `disks.list` agrees with the instance. But there is no hypervisor, no
startup script runs, and no packet ever moves: a VPN tunnel reports `ESTABLISHED` and a NAT
reports allocated addresses without carrying traffic.

The **global** load balancer routes are registered and *refuse* with `load-balancer-scope`,
rather than returning 404 — a copied configuration reaches for them first, and an error naming
the restriction is worth more than a missing route.

Private material is never echoed back: an SSL certificate's `privateKey` and a VPN tunnel's
`sharedSecret` are accepted and dropped, as the real APIs do.

## Terraform

```hcl
resource "google_compute_network" "vpc" {
  name                    = "docs-vpc"
  auto_create_subnetworks = false
}

resource "google_compute_subnetwork" "subnet" {
  name          = "docs-subnet"
  network       = google_compute_network.vpc.name
  ip_cidr_range = "10.40.0.0/24"
  region        = "u-france-east1"
}

resource "google_compute_instance" "vm" {
  name         = "docs-vm"
  machine_type = "c3-standard-4"
  zone         = "u-france-east1-a"

  boot_disk {
    initialize_params {
      size = 50
      type = "hyperdisk-balanced"
    }
  }

  network_interface {
    network    = google_compute_network.vpc.name
    subnetwork = google_compute_subnetwork.subnet.name
  }

  shielded_instance_config {
    enable_secure_boot          = true
    enable_integrity_monitoring = true
  }
}

resource "google_compute_router" "router" {
  name    = "docs-router"
  region  = "u-france-east1"
  network = google_compute_network.vpc.name

  bgp {
    asn = 64514
  }
}

resource "google_compute_router_nat" "nat" {
  name                               = "docs-nat"
  router                             = google_compute_router.router.name
  region                             = "u-france-east1"
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "ALL_SUBNETWORKS_ALL_IP_RANGES"
}
```

Change `machine_type` to `e2-medium` or `type` to `pd-balanced` and the apply fails locally
with `machine-type` / `disk-type` — the whole point of validating here first.

For a regional load balancer with Cloud Armor in front, see the fixture in
[`tests/tofu/main.tf`](../../tests/tofu/main.tf), which is applied in CI and asserted
drift-free.

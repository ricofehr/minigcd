# The container tier.
#
# Autopilot is the only mode Cloud de Confiance offers — GKE Standard clusters do not exist —
# and clusters are VPC-native only, with Stable and Regular as the two release channels
# (Rapid is not offered). That removes most of the choices a GKE module usually agonises over,
# and Autopilot also brings Shielded Nodes, Workload Identity and node auto-upgrade on by
# default rather than as opt-ins.

resource "google_container_cluster" "main" {
  name     = "${var.name_prefix}-gke"
  location = var.region

  enable_autopilot = true

  network    = var.network_name
  subnetwork = var.subnetwork_id

  release_channel {
    channel = var.release_channel
  }

  # Empty means GKE picks the secondary ranges. Naming the block at all is what makes the
  # cluster VPC-native, which is the only kind available here.
  ip_allocation_policy {}

  private_cluster_config {
    # No public address anywhere: not on the nodes, and not on the control plane either. The
    # only authorized network below is an RFC 1918 range that could never arrive on a public
    # endpoint, so leaving one enabled would widen the attack surface and buy nothing.
    # Reaching this cluster means being inside the VPC — a bastion, a VPN or Cloud Interconnect.
    enable_private_nodes    = true
    enable_private_endpoint = true
    master_ipv4_cidr_block  = var.master_cidr
  }

  master_authorized_networks_config {
    dynamic "cidr_blocks" {
      for_each = var.master_authorized_networks
      content {
        cidr_block   = cidr_blocks.value.cidr_block
        display_name = cidr_blocks.value.display_name
      }
    }
  }

  database_encryption {
    state    = "ENCRYPTED"
    key_name = var.crypto_key_id
  }

  # The example has to be able to tear itself down. Turn this on for anything real.
  deletion_protection = false

  resource_labels = var.labels
}

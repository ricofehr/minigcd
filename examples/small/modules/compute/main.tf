# The application tier: one VM, and the unmanaged instance group that exposes it.
#
# Every hardware choice here is forced by Cloud de Confiance rather than preferred: C4, C3, M3
# and A3 are the only machine series, Hyperdisk Balanced is the only disk type, and
# preemptible VMs do not exist (Spot does, but the default STANDARD model is kept here).

# Resolve the family to the image it currently points at, and deploy that. Naming the family
# inline would let the same configuration produce a different machine on each apply; this way
# the version in use is a value you can read, diff and roll back.
data "google_compute_image" "boot" {
  family  = var.boot_image_family
  project = var.boot_image_project
}

resource "google_compute_instance" "app" {
  name         = "${var.name_prefix}-app"
  machine_type = var.machine_type
  zone         = var.zone
  tags         = [var.app_tag]

  boot_disk {
    initialize_params {
      image = "projects/${var.boot_image_project}/global/images/${data.google_compute_image.boot.name}"
      size  = var.boot_disk_gb
      type  = "hyperdisk-balanced"
    }
  }

  network_interface {
    network    = var.network_name
    subnetwork = var.subnetwork_id
    # No access_config block, so the instance gets no external IP. It reaches the outside
    # through Cloud NAT and the s3nsapis.fr endpoints through Private Google Access.
  }

  # Confidential VM does not exist in Cloud de Confiance; Shielded VM is the hardening option,
  # and all three of its protections are off by default.
  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }

  service_account {
    email = var.service_account_email
    # cloud-platform delegates the decision to IAM: the roles on the service account are the
    # real boundary, and scopes stop being a second, coarser one that has to be kept in sync.
    scopes = ["https://www.googleapis.com/auth/cloud-platform"]
  }

  metadata = {
    enable-oslogin = "TRUE"
    # Project-wide SSH keys would bypass OS Login's IAM checks.
    block-project-ssh-keys = "TRUE"
    serial-port-enable     = "FALSE"
  }

  can_ip_forward = false

  labels = var.labels
}

resource "google_compute_instance_group" "app" {
  name        = "${var.name_prefix}-app-group"
  zone        = var.zone
  network     = var.network_name
  description = "Unmanaged group holding the single application instance."

  instances = [google_compute_instance.app.self_link]

  named_port {
    name = "http"
    port = var.app_port
  }
}

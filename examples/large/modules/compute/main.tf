# The application tier: a three-instance scale set.
#
# An instance template plus a managed instance group, rather than the single instance the
# small form factor uses. The template carries the same hardening — Shielded VM, no external
# IP, OS Login, a dedicated service account — and that is not cosmetic: minis3ns applies the
# S3NS machine, disk and provisioning rules to a template exactly as it does to an
# instances.insert, so a template naming a machine type Cloud de Confiance does not sell fails
# here rather than at rollout.
#
# There is no autoscaler. Cloud de Confiance offers no cost-saving provisioning model, and the
# emulator has no autoscalers collection, so the group runs at a fixed size.

data "google_compute_image" "boot" {
  family  = var.boot_image_family
  project = var.boot_image_project
}

resource "google_compute_instance_template" "app" {
  name_prefix  = "${var.name_prefix}-app-"
  machine_type = var.machine_type
  tags         = [var.app_tag]
  labels       = var.labels

  disk {
    source_image = "projects/${var.boot_image_project}/global/images/${data.google_compute_image.boot.name}"
    disk_type    = "hyperdisk-balanced"
    disk_size_gb = var.boot_disk_gb
    boot         = true
    auto_delete  = true
  }

  network_interface {
    network    = var.network_name
    subnetwork = var.subnetwork_id
    # No access_config: the instances have no external IP and egress through Cloud NAT.
  }

  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }

  service_account {
    email  = var.service_account_email
    scopes = ["https://www.googleapis.com/auth/cloud-platform"]
  }

  metadata = {
    enable-oslogin         = "TRUE"
    block-project-ssh-keys = "TRUE"
    serial-port-enable     = "FALSE"
  }

  can_ip_forward = false

  # A template is immutable, so a change has to build its replacement before the group that
  # still references the old one is updated.
  lifecycle {
    create_before_destroy = true
  }
}

resource "google_compute_instance_group_manager" "app" {
  name               = "${var.name_prefix}-app-mig"
  base_instance_name = "${var.name_prefix}-app"
  zone               = var.zone
  target_size        = var.instance_count

  version {
    instance_template = google_compute_instance_template.app.id
  }

  named_port {
    name = "http"
    port = var.app_port
  }
}

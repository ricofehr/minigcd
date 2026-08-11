# A regional external Application Load Balancer, exposing HTTP.
#
# Cloud de Confiance has no global load balancer at all — no global backend service, url map,
# target proxy or forwarding rule — so every resource in this chain is the regional one. That
# also means no Cloud CDN and no backend buckets: a backend is an instance group or nothing.

resource "google_compute_address" "lb" {
  name         = "${var.name_prefix}-lb-ip"
  region       = var.region
  address_type = "EXTERNAL"

  # Standard Tier is not offered; Premium is the only network service tier.
  network_tier = "PREMIUM"

  labels = var.labels
}

resource "google_compute_region_health_check" "app" {
  name                = "${var.name_prefix}-hc"
  region              = var.region
  check_interval_sec  = 5
  timeout_sec         = 5
  healthy_threshold   = 2
  unhealthy_threshold = 3

  http_health_check {
    port         = var.app_port
    request_path = var.health_check_path
  }

  log_config {
    enable = true
  }
}

resource "google_compute_region_backend_service" "app" {
  name                  = "${var.name_prefix}-backend"
  region                = var.region
  load_balancing_scheme = "EXTERNAL_MANAGED"
  protocol              = "HTTP"
  port_name             = "http"
  timeout_sec           = 30
  health_checks         = [google_compute_region_health_check.app.id]

  backend {
    group           = var.instance_group_id
    balancing_mode  = "UTILIZATION"
    capacity_scaler = 1.0
  }

  log_config {
    enable      = true
    sample_rate = 1.0
  }
}

resource "google_compute_region_url_map" "app" {
  name            = "${var.name_prefix}-urlmap"
  region          = var.region
  default_service = google_compute_region_backend_service.app.id
}

resource "google_compute_region_target_http_proxy" "app" {
  name    = "${var.name_prefix}-http-proxy"
  region  = var.region
  url_map = google_compute_region_url_map.app.id
}

resource "google_compute_forwarding_rule" "app" {
  name                  = "${var.name_prefix}-forwarding-rule"
  region                = var.region
  load_balancing_scheme = "EXTERNAL_MANAGED"
  port_range            = "80"
  target                = google_compute_region_target_http_proxy.app.id
  ip_address            = google_compute_address.lb.id
  network_tier          = "PREMIUM"

  # A regional Envoy-based load balancer forwards from inside the VPC, so it has to name it.
  network = var.network_id
}

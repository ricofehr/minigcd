# A regional external Application Load Balancer, exposing HTTPS behind Cloud Armor.
#
# Cloud de Confiance has no global load balancer at all, so every resource in this chain is
# the regional one — and Cloud Armor follows: the policy is a regional CLOUD_ARMOR policy, not
# an edge or network-edge one, and Adaptive Protection, bot-management rules and reCAPTCHA
# actions are all Cloud Armor Enterprise features that are simply not sold here. What is left
# is still the useful part: rate limiting and IP-based deny.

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

# --- Cloud Armor -------------------------------------------------------------------------

# Every rule is declared inline. The separate google_compute_region_security_policy_rule
# resource manages the same list from the outside, and using both means each one plans to
# remove what the other added.
resource "google_compute_region_security_policy" "app" {
  name        = "${var.name_prefix}-armor"
  region      = var.region
  type        = "CLOUD_ARMOR"
  description = "Rate limiting and IP deny. Enterprise-tier features are not offered here."

  dynamic "rules" {
    for_each = length(var.denied_source_ranges) > 0 ? [1] : []

    content {
      action      = "deny"
      priority    = 1000
      description = "Explicit deny list, evaluated before anything else."

      match {
        versioned_expr = "SRC_IPS_V1"
        config {
          src_ip_ranges = var.denied_source_ranges
        }
      }
    }
  }

  rules {
    action      = "rate_based_ban"
    priority    = 2000
    description = "Throttle a single client rather than the whole backend."

    match {
      versioned_expr = "SRC_IPS_V1"
      config {
        src_ip_ranges = ["*"]
      }
    }

    rate_limit_options {
      enforce_on_key   = "IP"
      conform_action   = "allow"
      exceed_action    = "deny(429)"
      ban_duration_sec = var.ban_duration_sec

      rate_limit_threshold {
        count        = var.rate_limit_count
        interval_sec = var.rate_limit_interval_sec
      }
    }
  }

  # The API creates this catch-all with every policy, so the configuration has to declare it
  # or every plan proposes removing it — true against real Cloud Armor too.
  rules {
    action      = "allow"
    priority    = 2147483647
    description = "default rule"

    match {
      versioned_expr = "SRC_IPS_V1"
      config {
        src_ip_ranges = ["*"]
      }
    }
  }
}

# --- the serving chain ---------------------------------------------------------------------

resource "google_compute_region_backend_service" "app" {
  name                  = "${var.name_prefix}-backend"
  region                = var.region
  load_balancing_scheme = "EXTERNAL_MANAGED"
  protocol              = "HTTP"
  port_name             = "http"
  timeout_sec           = 30
  health_checks         = [google_compute_region_health_check.app.id]
  security_policy       = google_compute_region_security_policy.app.self_link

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

# Google-managed certificates and Certificate Manager are not available in Cloud de Confiance,
# so the certificate is always self-managed. The environment generates a self-signed one for
# the example; a real deployment uploads the one its CA issued.
resource "google_compute_region_ssl_certificate" "app" {
  name_prefix = "${var.name_prefix}-cert-"
  region      = var.region
  private_key = var.tls_private_key
  certificate = var.tls_certificate

  lifecycle {
    create_before_destroy = true
  }
}

resource "google_compute_region_target_https_proxy" "app" {
  name             = "${var.name_prefix}-https-proxy"
  region           = var.region
  url_map          = google_compute_region_url_map.app.id
  ssl_certificates = [google_compute_region_ssl_certificate.app.id]
}

resource "google_compute_forwarding_rule" "https" {
  name                  = "${var.name_prefix}-https"
  region                = var.region
  load_balancing_scheme = "EXTERNAL_MANAGED"
  port_range            = "443"
  target                = google_compute_region_target_https_proxy.app.id
  ip_address            = google_compute_address.lb.id
  network_tier          = "PREMIUM"
  network               = var.network_id
}

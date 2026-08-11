# The network tier.
#
# Cloud de Confiance creates no default network, so everything here is explicit — which is the
# right default anyway. The posture is deny-by-default in both directions, no external IPs on
# any instance, and egress through Cloud NAT.

resource "google_compute_network" "vpc" {
  name                    = "${var.name_prefix}-vpc"
  auto_create_subnetworks = false

  # One region, so there is nothing for global routing to be global across.
  routing_mode = "REGIONAL"
}

resource "google_compute_subnetwork" "app" {
  name          = "${var.name_prefix}-app"
  network       = google_compute_network.vpc.id
  ip_cidr_range = var.app_cidr
  region        = var.region

  # Reach the s3nsapis.fr endpoints without an external IP.
  private_ip_google_access = true

  log_config {
    aggregation_interval = "INTERVAL_5_SEC"
    flow_sampling        = 1.0
    metadata             = "INCLUDE_ALL_METADATA"
  }
}

# A regional Application Load Balancer runs on Envoy proxies that live in the VPC, and they
# need a subnet of their own. Cloud de Confiance has no global load balancer, so this is not
# optional here the way it is on Google Cloud.
resource "google_compute_subnetwork" "proxy" {
  name          = "${var.name_prefix}-proxy"
  network       = google_compute_network.vpc.id
  ip_cidr_range = var.proxy_cidr
  region        = var.region
  purpose       = "REGIONAL_MANAGED_PROXY"
  role          = "ACTIVE"
}

# --- ingress ---------------------------------------------------------------------------
# Two narrow allows, then a catch-all deny below every one of them.

resource "google_compute_firewall" "health_checks" {
  name        = "${var.name_prefix}-allow-health-checks"
  network     = google_compute_network.vpc.name
  description = "Google's health-check probers. Without this the backend never turns healthy."
  direction   = "INGRESS"
  priority    = 900

  source_ranges = var.health_check_cidrs
  target_tags   = [var.app_tag]

  allow {
    protocol = "tcp"
    ports    = [tostring(var.app_port)]
  }
}

resource "google_compute_firewall" "from_proxies" {
  name        = "${var.name_prefix}-allow-lb-proxies"
  network     = google_compute_network.vpc.name
  description = "The load balancer's Envoy proxies, and nothing else, reach the app port."
  direction   = "INGRESS"
  priority    = 900

  source_ranges = [var.proxy_cidr]
  target_tags   = [var.app_tag]

  allow {
    protocol = "tcp"
    ports    = [tostring(var.app_port)]
  }
}

resource "google_compute_firewall" "gke_control_plane" {
  name        = "${var.name_prefix}-allow-gke-control-plane"
  network     = google_compute_network.vpc.name
  description = "The Autopilot control plane reaching webhooks and metrics on the nodes."
  direction   = "INGRESS"
  priority    = 900

  source_ranges = [var.gke_master_cidr]

  allow {
    protocol = "tcp"
    ports    = ["443", "8443", "9443", "15017"]
  }
}

resource "google_compute_firewall" "deny_ingress" {
  name        = "${var.name_prefix}-deny-ingress"
  network     = google_compute_network.vpc.name
  description = "Everything the rules above did not allow."
  direction   = "INGRESS"
  priority    = 65534

  source_ranges = ["0.0.0.0/0"]

  deny {
    protocol = "all"
  }
}

# --- egress ----------------------------------------------------------------------------
# The default egress rule allows everything; these replace it with an allow-list. No SSH rule
# is needed in either direction — Cloud de Confiance has IAP-free OS Login and this example
# does not open port 22 at all.

resource "google_compute_firewall" "egress_https" {
  name        = "${var.name_prefix}-allow-egress-https"
  network     = google_compute_network.vpc.name
  description = "Outbound TLS: the s3nsapis.fr endpoints and package repositories."
  direction   = "EGRESS"
  priority    = 900

  destination_ranges = ["0.0.0.0/0"]
  target_tags        = [var.app_tag]

  allow {
    protocol = "tcp"
    ports    = ["443"]
  }
}

resource "google_compute_firewall" "egress_database" {
  name        = "${var.name_prefix}-allow-egress-database"
  network     = google_compute_network.vpc.name
  description = "PostgreSQL to the private-IP Cloud SQL instance, inside RFC 1918 only."
  direction   = "EGRESS"
  priority    = 900

  destination_ranges = ["10.0.0.0/8"]
  target_tags        = [var.app_tag]

  allow {
    protocol = "tcp"
    ports    = ["5432"]
  }
}

resource "google_compute_firewall" "egress_gke" {
  name        = "${var.name_prefix}-allow-egress-gke"
  network     = google_compute_network.vpc.name
  description = "The application tier reaching the Autopilot control plane."
  direction   = "EGRESS"
  priority    = 900

  destination_ranges = [var.gke_master_cidr]

  allow {
    protocol = "tcp"
    ports    = ["443"]
  }
}

resource "google_compute_firewall" "deny_egress" {
  name        = "${var.name_prefix}-deny-egress"
  network     = google_compute_network.vpc.name
  description = "Default-deny outbound for the application tier."
  direction   = "EGRESS"
  priority    = 65534

  destination_ranges = ["0.0.0.0/0"]

  # Scoped to the application tier on purpose. An untargeted egress deny also catches the
  # Autopilot nodes, which carry GKE-managed tags this configuration cannot set — they would
  # lose image pulls, control-plane registration and logging, and every pod would sit in
  # ImagePullBackOff. GKE creates its own ingress rules but never egress ones, so locking the
  # cluster's egress down means matching whatever tags GKE assigns, deliberately and
  # separately from this rule.
  target_tags = [var.app_tag]

  deny {
    protocol = "all"
  }
}

# --- egress path -------------------------------------------------------------------------
# Cloud NAT is what lets instances with no external IP still reach the internet.

resource "google_compute_router" "nat" {
  name    = "${var.name_prefix}-router"
  network = google_compute_network.vpc.name
  region  = var.region

  bgp {
    asn = var.router_asn
  }
}

resource "google_compute_router_nat" "nat" {
  name   = "${var.name_prefix}-nat"
  router = google_compute_router.nat.name
  region = var.region

  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "LIST_OF_SUBNETWORKS"

  subnetwork {
    name                    = google_compute_subnetwork.app.id
    source_ip_ranges_to_nat = ["ALL_IP_RANGES"]
  }

  log_config {
    enable = true
    filter = "ERRORS_ONLY"
  }
}

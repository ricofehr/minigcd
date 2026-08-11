# Large form factor: a three-instance scale set behind an HTTPS load balancer with Cloud
# Armor, a Cloud SQL primary with a read replica, a GKE Autopilot cluster, and Pub/Sub
# carrying events from the VM tier to the cluster.
#
#   internet ──▶ regional external ALB (HTTPS, Cloud Armor) ──▶ MIG ×3 ──▶ Cloud SQL primary
#                                                                 │              └─▶ replica
#                                                                 └──▶ Pub/Sub ──▶ GKE Autopilot
#
# Nothing has a public address except the load balancer. Everything at rest that can take a
# customer-managed key gets one.

locals {
  name_prefix = "${var.name_prefix}-${var.environment}"

  labels = {
    environment  = var.environment
    form-factor  = "large"
    managed-by   = "terraform"
    minis3ns-app = "three-tier"
  }

  # Every API this configuration calls. Cloud de Confiance refuses calls to an API that
  # Service Usage has not enabled, so this list is a hard dependency, not documentation.
  services = [
    "compute.s3nsapis.fr",
    "container.s3nsapis.fr",
    "sqladmin.s3nsapis.fr",
    "pubsub.s3nsapis.fr",
    "cloudkms.s3nsapis.fr",
    "artifactregistry.s3nsapis.fr",
    "iam.s3nsapis.fr",
    "logging.s3nsapis.fr",
    "monitoring.s3nsapis.fr",
  ]
}

module "project" {
  source = "../../modules/project"

  project_id = var.project_id
  services   = local.services
}

module "iam" {
  source = "../../modules/iam"

  project_id                     = var.project_id
  app_service_account_email      = var.app_service_account_email
  workload_service_account_email = var.gke_service_account_email

  # The VM tier talks to Cloud SQL and publishes events.
  app_roles = [
    "roles/cloudsql.client",
    "roles/cloudsql.instanceUser",
    "roles/logging.logWriter",
    "roles/monitoring.metricWriter",
  ]

  # The cluster tier consumes events and decrypts what it reads. It has no database access.
  workload_roles = [
    "roles/cloudkms.cryptoKeyDecrypter",
    "roles/logging.logWriter",
    "roles/monitoring.metricWriter",
  ]

  depends_on = [module.project]
}

module "security" {
  source = "../../modules/security"

  name_prefix    = local.name_prefix
  region         = var.region
  project_number = var.project_number
  labels         = local.labels

  reader_service_account_emails = [
    module.iam.app_service_account_email,
    module.iam.workload_service_account_email,
  ]

  depends_on = [module.project]
}

module "network" {
  source = "../../modules/network"

  name_prefix     = local.name_prefix
  region          = var.region
  app_cidr        = var.app_cidr
  proxy_cidr      = var.proxy_cidr
  gke_master_cidr = var.gke_master_cidr
  app_tag         = var.app_tag
  app_port        = var.app_port

  depends_on = [module.project]
}

module "database" {
  source = "../../modules/database"

  name_prefix               = local.name_prefix
  region                    = var.region
  database_version          = var.database_version
  tier                      = var.database_tier
  disk_size_gb              = var.database_disk_gb
  database_name             = var.database_name
  project_id                = var.project_id
  app_service_account_email = module.iam.app_service_account_email

  depends_on = [module.project]
}

module "compute" {
  source = "../../modules/compute"

  name_prefix           = local.name_prefix
  zone                  = var.zone
  instance_count        = var.instance_count
  machine_type          = var.machine_type
  boot_image_family     = var.boot_image_family
  boot_image_project    = var.boot_image_project
  boot_disk_gb          = var.boot_disk_gb
  network_name          = module.network.network_name
  subnetwork_id         = module.network.subnetwork_id
  service_account_email = module.iam.app_service_account_email
  app_tag               = var.app_tag
  app_port              = var.app_port
  labels                = local.labels

  depends_on = [module.project]
}

module "gke" {
  source = "../../modules/gke"

  name_prefix     = local.name_prefix
  region          = var.region
  network_name    = module.network.network_name
  subnetwork_id   = module.network.subnetwork_id
  release_channel = var.gke_release_channel
  master_cidr     = var.gke_master_cidr
  crypto_key_id   = module.security.crypto_key_id
  labels          = local.labels

  master_authorized_networks = [
    {
      cidr_block   = var.app_cidr
      display_name = "application subnet"
    },
  ]

  depends_on = [module.project]
}

module "messaging" {
  source = "../../modules/messaging"

  name_prefix                      = local.name_prefix
  project_number                   = var.project_number
  crypto_key_id                    = module.security.crypto_key_id
  publisher_service_account_email  = module.iam.app_service_account_email
  subscriber_service_account_email = module.iam.workload_service_account_email
  labels                           = local.labels

  depends_on = [module.project]
}

# The load balancer terminates TLS, and Cloud de Confiance has no managed certificates — only
# self-managed ones. A self-signed certificate keeps the example self-contained and offline;
# a real deployment feeds in the certificate its CA issued.
resource "tls_private_key" "lb" {
  algorithm = "RSA"
  rsa_bits  = 2048
}

resource "tls_self_signed_cert" "lb" {
  private_key_pem = tls_private_key.lb.private_key_pem

  subject {
    common_name  = var.tls_common_name
    organization = "minis3ns example"
  }

  validity_period_hours = 8760
  allowed_uses          = ["key_encipherment", "digital_signature", "server_auth"]
}

module "loadbalancer" {
  source = "../../modules/loadbalancer"

  name_prefix          = local.name_prefix
  region               = var.region
  network_id           = module.network.network_id
  instance_group_id    = module.compute.instance_group_id
  app_port             = var.app_port
  denied_source_ranges = var.denied_source_ranges
  tls_private_key      = tls_private_key.lb.private_key_pem
  tls_certificate      = tls_self_signed_cert.lb.cert_pem
  labels               = local.labels

  # The forwarding rule cannot come up before the proxy-only subnet the Envoy proxies run on,
  # and nothing else in this module references it.
  depends_on = [module.project, module.network]
}

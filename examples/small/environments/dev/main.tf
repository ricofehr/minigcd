# Small form factor: one VM behind an HTTP load balancer, one Cloud SQL instance.
#
#   internet ──▶ regional external ALB ──▶ instance group ──▶ C3 VM ──▶ Cloud SQL (private IP)
#
# Nothing in the path has a public address except the load balancer.

locals {
  name_prefix = "${var.name_prefix}-${var.environment}"

  labels = {
    environment  = var.environment
    form-factor  = "small"
    managed-by   = "terraform"
    minis3ns-app = "three-tier"
  }

  # Every API this configuration calls. Cloud de Confiance refuses calls to an API that
  # Service Usage has not enabled, so this list is a hard dependency, not documentation.
  services = [
    "compute.s3nsapis.fr",
    "sqladmin.s3nsapis.fr",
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

  project_id                = var.project_id
  app_service_account_email = var.app_service_account_email

  app_roles = [
    "roles/cloudsql.client",
    "roles/cloudsql.instanceUser",
    "roles/logging.logWriter",
    "roles/monitoring.metricWriter",
  ]

  depends_on = [module.project]
}

module "network" {
  source = "../../modules/network"

  name_prefix = local.name_prefix
  region      = var.region
  app_cidr    = var.app_cidr
  proxy_cidr  = var.proxy_cidr
  app_tag     = var.app_tag
  app_port    = var.app_port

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

module "loadbalancer" {
  source = "../../modules/loadbalancer"

  name_prefix       = local.name_prefix
  region            = var.region
  network_id        = module.network.network_id
  instance_group_id = module.compute.instance_group_id
  app_port          = var.app_port
  labels            = local.labels

  # The forwarding rule cannot come up before the proxy-only subnet the Envoy proxies run on,
  # and nothing else in this module references it.
  depends_on = [module.project, module.network]
}

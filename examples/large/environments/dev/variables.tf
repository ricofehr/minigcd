variable "project_id" {
  description = "Project id, carrying the s3ns: universe prefix. Created by run.sh."
  type        = string
}

variable "app_service_account_email" {
  description = "Application service account, created by run.sh — see modules/iam."
  type        = string
}

variable "project_number" {
  description = "Project number, read by run.sh — see modules/security."
  type        = string
}

variable "gke_service_account_email" {
  description = "GKE workload service account, created by run.sh — see modules/iam."
  type        = string
}

variable "environment" {
  description = "Environment name, used in resource names and labels."
  type        = string
  default     = "dev"
}

variable "name_prefix" {
  description = "Prefix for every resource name."
  type        = string
  default     = "large"
}

variable "region" {
  description = "Cloud de Confiance has exactly one region."
  type        = string
  default     = "u-france-east1"
}

variable "zone" {
  description = "One of u-france-east1-a, -b or -c."
  type        = string
  default     = "u-france-east1-a"
}

variable "app_cidr" {
  description = "Range for the application subnet."
  type        = string
  default     = "10.30.0.0/24"
}

variable "proxy_cidr" {
  description = "Range for the load balancer's proxy-only subnet."
  type        = string
  default     = "10.30.1.0/24"
}

variable "gke_master_cidr" {
  description = "Range for the GKE control plane's private endpoint."
  type        = string
  default     = "10.30.2.0/28"
}

variable "app_tag" {
  description = "Network tag the firewall rules target."
  type        = string
  default     = "large-app"
}

variable "app_port" {
  description = "Port the application listens on."
  type        = number
  default     = 8080
}

variable "instance_count" {
  description = "Size of the scale set."
  type        = number
  default     = 3
}

variable "machine_type" {
  description = "Machine type; C4, C3, M3 and A3 are the whole catalogue."
  type        = string
  default     = "c3-standard-8"
}

variable "boot_image_family" {
  description = "Boot image family for the application instances."
  type        = string
  default     = "debian-12"
}

variable "boot_image_project" {
  description = "Project publishing the boot image family; S3NS documents the s3ns-system: form."
  type        = string
  default     = "s3ns-system:debian-cloud"
}

variable "boot_disk_gb" {
  description = "Boot disk size, on Hyperdisk Balanced."
  type        = number
  default     = 50
}

variable "database_version" {
  description = "MySQL or PostgreSQL; SQL Server is not offered."
  type        = string
  default     = "POSTGRES_16"
}

variable "database_tier" {
  description = "Only the performance-optimized C3 tiers exist."
  type        = string
  default     = "db-perf-optimized-C-8"
}

variable "database_disk_gb" {
  description = "Data disk size, on Hyperdisk Balanced."
  type        = number
  default     = 250
}

variable "database_name" {
  description = "Name of the application database."
  type        = string
  default     = "app"
}

variable "gke_release_channel" {
  description = "STABLE or REGULAR; the Rapid channel is not offered."
  type        = string
  default     = "REGULAR"
}

variable "denied_source_ranges" {
  description = "Source ranges Cloud Armor rejects outright."
  type        = list(string)
  default     = ["192.0.2.0/24"] # TEST-NET-1, a stand-in for a real deny list
}

variable "tls_common_name" {
  description = "Common name on the self-signed certificate the load balancer serves."
  type        = string
  default     = "app.example.fr"
}
